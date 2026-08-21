from receptionist.domain.languages import (
    detect_language,
    get_language,
    supported_codes,
    to_provider_language_tag,
    voice_spec_for,
)


def test_registry_has_major_indian_languages():
    codes = set(supported_codes())
    for expected in ("en-IN", "hi-IN", "ta-IN", "te-IN", "bn-IN", "mr-IN", "kn-IN", "ml-IN", "gu-IN", "pa-IN", "or-IN", "ur-IN"):
        assert expected in codes


def test_detect_hindi_devanagari():
    assert detect_language("नमस्ते, मुझे कल अपॉइंटमेंट चाहिए") == "hi-IN"


def test_detect_tamil_script():
    assert detect_language("வணக்கம், நாளை அப்பாயின்மென்ட் வேண்டும்") == "ta-IN"


def test_detect_bengali_script():
    assert detect_language("নমস্কার") == "bn-IN"


def test_detect_english_default():
    assert detect_language("Hello, I want an appointment") == "en-IN"


def test_detect_hinglish_romanized():
    assert detect_language("mujhe kal appointment chahiye") == "hi-IN"


def test_detect_empty_defaults_to_english():
    assert detect_language("") == "en-IN"


def test_provider_tag_and_voice_mapping():
    assert to_provider_language_tag("hi-IN") == "hi"
    assert to_provider_language_tag("ta-IN") == "ta"
    assert voice_spec_for("hi-IN").language == "hi-IN"
    assert get_language("hi-IN").name == "Hindi"
    assert get_language("nope") is None
