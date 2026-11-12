"""The languages the tool can translate between, and what each one is called
by the recogniser, the translator and macOS.

A meeting uses one pair at a time, chosen in the page or with `--langs zh,ja`.
To add a language, add an entry here: both models must support it (Qwen3-ASR
and Hy-MT2 share the ones below) and macOS must have a voice for it.

Chinese has two entries, `zh` (Traditional, Taiwan) and `zhs` (Simplified).
They are one spoken language written two ways: the recogniser hears "Chinese"
for both, and what differs is the script on screen and the voice.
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
    spoken: str = ""  # the spoken language this is a written form of (zhs -> zh); empty = itself
    html: str = ""  # the page's lang attribute, when it is not the code (zh-Hant, zh-Hans)


LANGUAGES: dict[str, Language] = {
    lang.code: lang
    for lang in (
        Language("zh", "Chinese (Traditional)", "繁體中文", "中", "Chinese", "繁体中文", "Traditional Chinese",
                 "zh_TW", "Meijia", "，", "你好，這是語音測試。", tested=True, html="zh-Hant"),
        Language("zhs", "Chinese (Simplified)", "简体中文", "中", "Chinese", "中文", "Simplified Chinese",
                 "zh_CN", "Tingting", "，", "你好，这是语音测试。", spoken="zh", html="zh-Hans"),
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
# The languages the page's picker lists; the user picks any two. Others still work with --langs.
OFFERED = ("ja", "en", "zh", "zhs")
# Combinations someone has actually tried. The picker says so when a choice is not among them.
TRIED_PAIRS = [("zh", "ja"), ("zhs", "ja"), ("en", "ja")]


def spoken(code: str | None) -> str | None:
    """The spoken language behind a code: 'zhs' -> 'zh', 'ja' -> 'ja'."""
    lang = LANGUAGES.get(code)
    return (lang.spoken or lang.code) if lang else code


def member(pair: tuple[str, ...], code: str | None) -> str | None:
    """The language of the pair meant by `code`: the same code, or the pair's
    written form of the same spoken language ('zh' means 'zhs' in a zhs,ja meeting)."""
    if code in pair:
        return code
    if code not in LANGUAGES:
        return None
    return next((c for c in pair if spoken(c) == spoken(code)), None)


def parse_pair(text: str) -> tuple[str, str]:
    """'zh,ja' -> ('zh', 'ja'). Raises ValueError with a message for the user."""
    codes = [c.strip().lower() for c in text.replace("-", ",").split(",") if c.strip()]
    if len(codes) != 2 or codes[0] == codes[1]:
        raise ValueError("give two different languages, for example: zh,ja")
    unknown = [c for c in codes if c not in LANGUAGES]
    if unknown:
        raise ValueError(f"unknown language {unknown[0]!r}; choose from: {', '.join(LANGUAGES)}")
    if spoken(codes[0]) == spoken(codes[1]):
        raise ValueError(f"{LANGUAGES[codes[0]].name} and {LANGUAGES[codes[1]].name} are the same "
                         "spoken language; choose one of them")
    return codes[0], codes[1]


def choose_pair(flag: str | None, saved: object = None) -> tuple[str, str]:
    """The meeting's pair: the --langs flag, else what the page saved, else the default.

    A bad flag raises ValueError for the user to read. A bad saved value is
    ignored: the packaged app has nowhere to show the error.
    """
    if flag:
        return parse_pair(flag)
    if isinstance(saved, str):
        try:
            return parse_pair(saved)
        except ValueError:
            pass
    return DEFAULT_PAIR


def other(pair: tuple[str, str], lang: str) -> str:
    return pair[1] if lang == pair[0] else pair[0]


def describe(pair: tuple[str, str]) -> list[dict]:
    """For the page: what to show for each language of the pair."""
    return [{"code": c, "name": LANGUAGES[c].name, "native": LANGUAGES[c].native, "tag": LANGUAGES[c].tag,
             "html": LANGUAGES[c].html or c}
            for c in pair]


def pair_problem(a: str, b: str) -> str | None:
    """Why these two cannot be a meeting's languages, in words for the user; None if they can."""
    try:
        parse_pair(f"{a},{b}")
    except ValueError as exc:
        return str(exc)
    return None


def describe_picker(current: tuple[str, str]) -> dict:
    """For the language picker: the languages to list, and which combinations have been tried.

    A language chosen with --langs that the page does not normally list is listed too,
    so the picker can always show the pair in use.
    """
    codes = [*OFFERED, *(c for c in current if c not in OFFERED)]
    return {
        "languages": [{"code": c, "native": LANGUAGES[c].native, "name": LANGUAGES[c].name,
                       "spoken": spoken(c)} for c in codes],
        "current": list(current),
        "tried": [list(p) for p in TRIED_PAIRS],
    }
