"""The languages the tool can translate between, and what each one is called
by the recogniser, the translator and macOS.

A meeting uses one pair at a time (`--langs zh,ja`). To add a language, add an
entry here: both models must support it (Qwen3-ASR and Hy-MT2 share the ones
below) and macOS must have a voice for it.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Language:
    code: str
    name: str  # in English, for the settings panel
    native: str  # as its speakers write it, for buttons and the transcript
    tag: str  # one or two characters for the badge beside each line
    asr_name: str  # what Qwen3-ASR calls it
    mt_zh: str  # its name inside a Chinese Hy-MT2 prompt
    mt_en: str  # its name inside an English Hy-MT2 prompt
    voice_locale: str  # macOS voice locale
    voice: str  # default macOS voice
    comma: str  # joins two pieces of one sentence
    sample: str  # spoken by the voice preview
    tested: bool = False  # True: measured in this project's bake-off or used in meetings


LANGUAGES: dict[str, Language] = {
    lang.code: lang
    for lang in (
        Language("zh", "Chinese", "中文", "中", "Chinese", "繁体中文", "Traditional Chinese",
                 "zh_TW", "Meijia", "，", "你好，這是語音測試。", tested=True),
        Language("ja", "Japanese", "日本語", "日", "Japanese", "日语", "Japanese",
                 "ja_JP", "Kyoko", "、", "こんにちは。これは音声のテストです。", tested=True),
        Language("en", "English", "English", "EN", "English", "英语", "English",
                 "en_US", "Samantha", ", ", "Hello, this is a voice test."),
        Language("ko", "Korean", "한국어", "한", "Korean", "韩语", "Korean",
                 "ko_KR", "Yuna", ", ", "안녕하세요. 음성 테스트입니다."),
        Language("de", "German", "Deutsch", "DE", "German", "德语", "German",
                 "de_DE", "Anna", ", ", "Hallo, das ist ein Sprachtest."),
        Language("fr", "French", "Français", "FR", "French", "法语", "French",
                 "fr_FR", "Thomas", ", ", "Bonjour, ceci est un test vocal."),
        Language("es", "Spanish", "Español", "ES", "Spanish", "西班牙语", "Spanish",
                 "es_ES", "Mónica", ", ", "Hola, esta es una prueba de voz."),
    )
}
DEFAULT_PAIR = ("zh", "ja")


def parse_pair(text: str) -> tuple[str, str]:
    """'zh,ja' -> ('zh', 'ja'). Raises ValueError with a message for the user."""
    codes = [c.strip().lower() for c in text.replace("-", ",").split(",") if c.strip()]
    if len(codes) != 2 or codes[0] == codes[1]:
        raise ValueError("give two different languages, for example: zh,ja")
    unknown = [c for c in codes if c not in LANGUAGES]
    if unknown:
        raise ValueError(f"unknown language {unknown[0]!r}; choose from: {', '.join(LANGUAGES)}")
    return codes[0], codes[1]


def other(pair: tuple[str, str], lang: str) -> str:
    return pair[1] if lang == pair[0] else pair[0]


def describe(pair: tuple[str, str]) -> list[dict]:
    """For the page: what to show for each language of the pair."""
    return [{"code": c, "name": LANGUAGES[c].name, "native": LANGUAGES[c].native, "tag": LANGUAGES[c].tag}
            for c in pair]
