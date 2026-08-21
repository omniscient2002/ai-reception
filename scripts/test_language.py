"""Local language smoke test (no cloud transport needed).

Runs the owned voice stack end-to-end for any Indian language:
  Sarvam TTS (speak) -> Sarvam STT (hear back) -> optional Gemini reply.

Usage:
  python scripts/test_language.py                 # Telugu default
  python scripts/test_language.py --lang ta-IN    # Tamil
  python scripts/test_language.py --lang hi-IN --out /tmp/hindi.wav   # save audio to listen
  python scripts/test_language.py --text "some custom sentence"
"""
import argparse
import asyncio
import sys

from receptionist.adapters.stt.sarvam import SarvamSTTAdapter
from receptionist.adapters.tts.sarvam import SarvamTTSAdapter
from receptionist.config import get_settings
from receptionist.ports.canonical import TranscribeConfig, VoiceSpec

SAMPLES = {
    "en-IN": "Your appointment is confirmed for tomorrow morning.",
    "hi-IN": "आपका अपॉइंटमेंट कन्फर्म हो गया है।",
    "te-IN": "మీ అపాయింట్మెంట్ కన్ఫర్మ్ అయ్యింది.",
    "ta-IN": "உங்கள் அப்பாயின்ட்மென்ட் உறுதி செய்யப்பட்டது.",
    "kn-IN": "ನಿಮ್ಮ ಅಪಾಯಿಂಟ್ಮೆಂಟ್ ದೃಢೀಕರಿಸಲಾಗಿದೆ.",
    "mr-IN": "तुमची अपॉइंटमेंट कन्फर्म झाली आहे.",
    "bn-IN": "আপনার অ্যাপয়েন্টমেন্ট নিশ্চিত হয়েছে।",
    "ml-IN": "നിങ്ങളുടെ അപ്പോയിന്റ്മെന്റ് സ്ഥിരീകരിച്ചു.",
    "gu-IN": "તમારી એપોઇન્ટમેન્ટ કન્ફર્મ થઈ ગઈ છે.",
    "pa-IN": "ਤੁਹਾਡੀ ਅਪੌਇੰਟਮੈਂਟ ਪੱਕੀ ਹੋ ਗਈ ਹੈ।",
    "or-IN": "ଆପଣଙ୍କ ଆପଏଣ୍ଟମେଣ୍ଟ ନିଶ୍ଚିତ ହୋଇଛି।",
}


async def run(args: argparse.Namespace) -> int:
    settings = get_settings()
    if not settings.sarvam_api_key:
        print("SARVAM_API_KEY not set in .env")
        return 1

    key = settings.sarvam_api_key.get_secret_value()
    text = args.text or SAMPLES.get(args.lang)
    if not text:
        print(f"No sample for {args.lang}; pass --text")
        return 1

    tts = SarvamTTSAdapter(api_key=key)
    stt = SarvamSTTAdapter(api_key=key)

    print(f"[1] TTS  {args.lang}: {text!r}")
    audio = await tts.synthesize(text, VoiceSpec(language=args.lang))
    print(f"    -> {audio.format}, {len(audio.audio)} bytes")
    if args.out:
        from pathlib import Path

        await asyncio.to_thread(Path(args.out).write_bytes, audio.audio)
        print(f"    saved to {args.out}")

    print(f"[2] STT  {args.lang}:")
    back = await stt.transcribe(audio.audio, TranscribeConfig(languages=[args.lang]))
    print(f"    heard back: {back.text!r}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", default="te-IN")
    parser.add_argument("--text", default=None)
    parser.add_argument("--out", default=None, help="save TTS audio to a .wav file")
    return asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    sys.exit(main())
