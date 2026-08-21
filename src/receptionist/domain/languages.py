"""Indian language registry + best-effort detection (doc §20–21).

Single source of truth for the languages a tenant can enable. Detection here is
a cheap, dependency-free fallback: native-script is reliable, romanized
(Hinglish/Tanglish) is a keyword heuristic. Production should prefer the STT
provider's own detected_language (Deepgram/Sarvam both return it) — this module
exposes `detect_language` for pre-STT greeting routing and tests.
"""
from dataclasses import dataclass
from typing import Any

from receptionist.ports.canonical import VoiceSpec


@dataclass(frozen=True)
class Language:
    code: str            # region code, e.g. "hi-IN"
    name: str            # display name, e.g. "Hindi"
    iso639_1: str        # "hi" — used for provider transcriber/voice language tags
    sarvam_tts_code: str  # Sarvam target_language_code
    sarvam_voice: str     # Sarvam Bulbul voice name (verify per-language against Sarvam)
    keywords: tuple[str, ...] = ()  # romanized detection hints


SUPPORTED_LANGUAGES: tuple[Language, ...] = (
    Language("en-IN", "English", "en", "en-IN", "meera", ()),
    Language("hi-IN", "Hindi", "hi", "hi-IN", "meera",
             ("kya", "hai", "nahi", "chahiye", "kaise", "mujhe", "aap", "main", "kal", "theek")),
    Language("mr-IN", "Marathi", "mr", "mr-IN", "meera",
             ("ahe", "nahi", "kasa", "mala", "tar", "aahe")),
    Language("bn-IN", "Bengali", "bn", "bn-IN", "meera",
             ("ki", "kemon", "ami", "na", "achhe")),
    Language("ta-IN", "Tamil", "ta", "ta-IN", "meera",
             ("enna", "epdi", "venum", "illai", "vanakkam", "naan", "ungal", "romba")),
    Language("te-IN", "Telugu", "te", "te-IN", "meera",
             ("emi", "ledu", "kavali", "nenu", "naaku")),
    Language("kn-IN", "Kannada", "kn", "kn-IN", "meera",
             ("illa", "beku", "nanu", "nimma", "hege")),
    Language("ml-IN", "Malayalam", "ml", "ml-IN", "meera",
             ("illa", "venam", "njan", "ningal", "engane")),
    Language("gu-IN", "Gujarati", "gu", "gu-IN", "meera",
             ("che", "nathi", "karo", "maru", "su")),
    Language("pa-IN", "Punjabi", "pa", "pa-IN", "meera",
             ("hain", "nahi", "ki", "main", "tusi")),
    Language("or-IN", "Odia", "or", "or-IN", "meera",
             ("nahi", "mu", "tuma", "kan")),
    Language("ur-IN", "Urdu", "ur", "ur-IN", "meera",
             ("kya", "hai", "nahi", "main", "aap")),
)

# Unicode script block -> default language code. Devanagari is shared by Hindi
# and Marathi; we default to Hindi and let the Marathi keyword lexicon refine
# romanized text. Native-script Marathi still needs STT's language tag to be
# certain — this is a documented limitation.
_SCRIPT_TO_LANG: dict[tuple[int, int], str] = {
    (0x0900, 0x097F): "hi-IN",   # Devanagari
    (0x0980, 0x09FF): "bn-IN",   # Bengali
    (0x0A00, 0x0A7F): "pa-IN",   # Gurmukhi
    (0x0A80, 0x0AFF): "gu-IN",   # Gujarati
    (0x0B00, 0x0B7F): "or-IN",   # Odia
    (0x0B80, 0x0BFF): "ta-IN",   # Tamil
    (0x0C00, 0x0C7F): "te-IN",   # Telugu
    (0x0C80, 0x0CFF): "kn-IN",   # Kannada
    (0x0D00, 0x0D7F): "ml-IN",   # Malayalam
}

_BY_CODE: dict[str, Language] = {lang.code: lang for lang in SUPPORTED_LANGUAGES}


def get_language(code: str) -> Language | None:
    return _BY_CODE.get(code)


def _resolve(code: str) -> Language:
    return _BY_CODE.get(code) or _BY_CODE["en-IN"]


def supported_codes() -> list[str]:
    return list(_BY_CODE.keys())


def _script_language(text: str) -> str | None:
    for ch in text:
        cp = ord(ch)
        for (lo, hi), code in _SCRIPT_TO_LANG.items():
            if lo <= cp <= hi:
                return code
    return None


def detect_language(text: str) -> str:
    if not text or not text.strip():
        return "en-IN"
    scripted = _script_language(text)
    if scripted:
        return scripted
    lower = text.lower()
    for lang in SUPPORTED_LANGUAGES:
        if any(k in lower for k in lang.keywords):
            return lang.code
    return "en-IN"


def voice_spec_for(code: str) -> VoiceSpec:
    lang = _resolve(code)
    return VoiceSpec(language=lang.sarvam_tts_code, gender="female")


def to_provider_language_tag(code: str) -> str:
    """ISO 639-1 tag for provider transcriber/voice config."""
    lang = get_language(code)
    return lang.iso639_1 if lang else "en"


def dict_for(code: str) -> dict[str, Any]:
    lang = _resolve(code)
    return {"code": lang.code, "name": lang.name, "iso639_1": lang.iso639_1}
