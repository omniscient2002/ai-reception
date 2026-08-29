"""Provider verification (real credentials): measure real latency + verify streaming capability.

Reads .env via the app settings (never prints secrets). Measures:
  - aihubmix (OpenAI-compatible) LLM batch latency + whether `stream=true` SSE streams
  - Sarvam STT batch latency
  - Sarvam TTS batch latency

Run: PYTHONPATH=src python scripts/verify_providers.py
"""

from __future__ import annotations

import asyncio
import json
import time

import httpx

from receptionist.config import get_settings


async def _llm_batch(settings) -> dict:
    import receptionist.composition as comp

    provider = comp.build_llm_provider(settings)
    if provider is None:
        return {"error": "no LLM configured"}
    from receptionist.ports.canonical import LLMTurnRequest

    started = time.perf_counter()
    try:
        result = await provider.complete_turn(LLMTurnRequest(
            system_policy="Reply with exactly: ok", caller_turn="ping", tools=[],
        ))
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}
    ms = (time.perf_counter() - started) * 1000.0
    return {
        "latency_ms": round(ms, 1),
        "reply": (result.reply_text or "")[:40],
        "tokens": (result.usage.output_tokens if result.usage else None),
    }


async def _llm_streaming_ttft(settings) -> dict:
    base = (settings.openai_base_url or "").rstrip("/")
    key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else None
    if not base or not key:
        return {"error": "no openai base/key"}
    model = settings.openai_model
    body = {
        "model": model,
        "messages": [{"role": "user", "content": "Say hello in one short sentence."}],
        "stream": True,
    }
    started = time.perf_counter()
    first_ttft = None
    n_deltas = 0
    try:
        async with httpx.AsyncClient(timeout=60.0) as client:
            async with client.stream(
                "POST", f"{base}/chat/completions", json=body,
                headers={"Authorization": f"Bearer {key}"},
            ) as resp:
                status = resp.status_code
                if status != 200:
                    return {"error": f"HTTP {status}: {(await resp.aread())[:200]!r}"}
                async for line in resp.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    data = line[5:].strip()
                    if data == "[DONE]":
                        break
                    try:
                        chunk = json.loads(data)
                    except ValueError:
                        continue
                    delta = (chunk.get("choices") or [{}])[0].get("delta") or {}
                    content = delta.get("content")
                    if first_ttft is None and content:
                        first_ttft = (time.perf_counter() - started) * 1000.0
                    if content:
                        n_deltas += 1
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}
    return {
        "streams": n_deltas > 0,
        "ttft_ms": round(first_ttft, 1) if first_ttft is not None else None,
        "n_deltas": n_deltas,
    }


async def _sarvam_stt(settings) -> dict:
    from receptionist.adapters.stt.sarvam import SarvamSTTAdapter
    from receptionist.adapters.voice.livekit._audio import pcm_to_wav
    from receptionist.ports.canonical import TranscribeConfig

    if not settings.sarvam_api_key:
        return {"error": "no sarvam key"}
    adapter = SarvamSTTAdapter(
        api_key=settings.sarvam_api_key.get_secret_value(), model=settings.sarvam_stt_model,
    )
    wav = pcm_to_wav(b"\x00\x00" * 16000, 16000, 1)  # 1s silence
    started = time.perf_counter()
    try:
        result = await adapter.transcribe(wav, TranscribeConfig(languages=["en-IN"]))
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}
    return {"latency_ms": round((time.perf_counter() - started) * 1000, 1), "text": result.text[:40]}


async def _sarvam_tts(settings) -> dict:
    from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
    from receptionist.ports.canonical import VoiceSpec

    if not settings.sarvam_api_key:
        return {"error": "no sarvam key"}
    adapter = SarvamTTSAdapter(
        api_key=settings.sarvam_api_key.get_secret_value(), model=settings.sarvam_tts_model,
        voice=settings.sarvam_voice,
    )
    started = time.perf_counter()
    try:
        audio = await adapter.synthesize("namaste", VoiceSpec(language="en-IN"))
    except Exception as exc:  # noqa: BLE001
        return {"error": f"{type(exc).__name__}: {exc}"}
    return {"latency_ms": round((time.perf_counter() - started) * 1000, 1), "bytes": len(audio.audio)}


async def main() -> None:
    settings = get_settings()
    results = {
        "llm": settings.llm_provider,
        "llm_model": settings.openai_model if settings.llm_provider == "openai" else settings.gemini_model,
        "stt": settings.stt_provider,
        "tts": settings.tts_provider,
    }
    results["llm_batch"] = await _llm_batch(settings)
    results["llm_stream"] = await _llm_streaming_ttft(settings)
    results["stt_batch"] = await _sarvam_stt(settings)
    results["tts_batch"] = await _sarvam_tts(settings)
    print(json.dumps(results, indent=2, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(main())
