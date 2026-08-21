"""Audio helpers for the LiveKit Sarvam plugins (PCM <-> WAV)."""
import io
import wave
from array import array


def pcm_to_wav(pcm: bytes, sample_rate: int, num_channels: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(num_channels)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return buf.getvalue()


def wav_to_pcm(wav_bytes: bytes) -> tuple[bytes, int, int]:
    with wave.open(io.BytesIO(wav_bytes), "rb") as w:
        sample_rate = w.getframerate()
        num_channels = w.getnchannels()
        return w.readframes(w.getnframes()), sample_rate, num_channels


def resample_pcm16(pcm: bytes, src_rate: int, dst_rate: int) -> bytes:
    """Linear-interpolation resampler for mono 16-bit little-endian PCM."""
    if src_rate == dst_rate or not pcm:
        return pcm
    samples = array("h")
    samples.frombytes(pcm)
    n = len(samples)
    out_len = max(1, int(n * dst_rate / src_rate))
    out = array("h")
    for i in range(out_len):
        pos = i * src_rate / dst_rate
        i0 = int(pos)
        i1 = min(i0 + 1, n - 1)
        frac = pos - i0
        out.append(int(samples[i0] + (samples[i1] - samples[i0]) * frac))
    return out.tobytes()
