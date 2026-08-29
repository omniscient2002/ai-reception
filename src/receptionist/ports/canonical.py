from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class CanonicalToolCall:
    call_id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class CanonicalCallEvent:
    provider: str
    provider_call_id: str
    event_type: str
    payload: dict[str, Any]


# --- Provider error taxonomy (doc 07 §16) ---
# Timeout/RateLimited/Unavailable are retryable; Unauthorized/InvalidResponse
# are permanent. RetryableError/PermanentError remain the base classes so
# existing worker retry logic keeps working unchanged.

class ProviderError(Exception):
    retryable: bool = False


class RetryableError(ProviderError):
    retryable = True


class PermanentError(ProviderError):
    retryable = False


class ProviderTimeoutError(RetryableError):
    pass


class RateLimitedError(RetryableError):
    pass


class ProviderUnavailableError(RetryableError):
    pass


class UnauthorizedError(PermanentError):
    pass


class InvalidResponseError(PermanentError):
    pass


# --- LLM (doc §19) ---

@dataclass(frozen=True)
class LLMToolCall:
    name: str
    arguments: str  # JSON string
    id: str = ""


@dataclass(frozen=True)
class LLMUsage:
    input_tokens: int
    output_tokens: int
    latency_ms: int


@dataclass(frozen=True)
class LLMTurnRequest:
    system_policy: str
    caller_turn: str
    tools: list[dict[str, Any]] = field(default_factory=list)
    history: list[dict[str, Any]] = field(default_factory=list)


@dataclass(frozen=True)
class LLMTurnResult:
    reply_text: str | None
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    usage: LLMUsage | None = None


@dataclass(frozen=True)
class LLMStreamEvent:
    """One event from a streaming LLM turn (doc §19). Interim events carry a
    content `delta`; the terminal event carries `tool_calls` and `finished=True`."""
    delta: str = ""
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    usage: LLMUsage | None = None
    finished: bool = False


# A stream of sentence/text chunks for streaming TTS.
TextStream = AsyncIterator[str]


# --- STT (doc §20) ---

@dataclass(frozen=True)
class AudioChunk:
    data: bytes
    sequence: int = 0


@dataclass(frozen=True)
class TranscribeConfig:
    languages: list[str] = field(default_factory=lambda: ["en-IN"])
    model: str | None = None


@dataclass(frozen=True)
class Transcript:
    text: str
    is_final: bool = True
    language: str | None = None


# --- TTS (doc §21) ---

@dataclass(frozen=True)
class VoiceSpec:
    language: str = "en-IN"
    gender: str = "female"
    style: str | None = None
    speed: float = 1.0


@dataclass(frozen=True)
class SynthesizedAudio:
    audio: bytes
    format: str
    sample_rate: int | None = None  # set when the audio is raw PCM (no container)


@dataclass(frozen=True)
class TransportCapabilities:
    """Declared transport capabilities of a provider adapter (streaming / persistence).

    Capability is *declared* by the adapter and treated as absent unless proven; prewarm and
    orchestration derive behavior from it rather than assuming streaming or persistent sessions.
    """

    streaming_stt: bool = False
    streaming_tts: bool = False
    streaming_llm: bool = False
    persistent_llm: bool = False


# --- Telephony (doc §18) ---

@dataclass(frozen=True)
class NumberRef:
    provider: str
    number_e164: str
    provider_ref: str


@dataclass(frozen=True)
class CallLegRef:
    provider: str
    leg_id: str


@dataclass(frozen=True)
class CallRoute:
    url: str
    headers: dict[str, str] = field(default_factory=dict)
    method: str = "POST"


# --- Storage (doc §22 GDPR/DPDP) ---

@dataclass(frozen=True)
class ObjectKey:
    bucket: str
    key: str


# --- Email (doc §23, SES) ---

@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    body_text: str
    body_html: str | None = None
