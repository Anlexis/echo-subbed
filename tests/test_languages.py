import numpy as np
import pytest

from echo_subbed.asr import AsrResult, lang_code
from echo_subbed.languages import LANGUAGES, describe, other, parse_pair
from echo_subbed.mt import MtResult, build_prompt
from echo_subbed.pipeline import Interpreter, is_noise, join_pieces
from echo_subbed.textnorm import tokens

AUDIO = np.zeros(16000, dtype=np.float32)


def test_parse_pair():
    assert parse_pair("zh,ja") == ("zh", "ja") and parse_pair(" EN - ko ") == ("en", "ko")
    for bad in ("zh", "zh,zh", "zh,ja,en", "zh,xx", ""):
        with pytest.raises(ValueError):
            parse_pair(bad)
    assert other(("en", "ja"), "en") == "ja" and other(("en", "ja"), "ja") == "en"
    assert [d["tag"] for d in describe(("zh", "en"))] == ["中", "EN"]


def test_every_language_is_fully_described():
    for code, lang in LANGUAGES.items():
        assert lang.code == code and all([lang.name, lang.native, lang.tag, lang.asr_name, lang.mt_zh,
                                           lang.mt_en, lang.voice_locale, lang.voice, lang.comma, lang.sample])
        assert lang_code(lang.asr_name) == code  # the recogniser's name maps back to our code
    assert len({lang.asr_name for lang in LANGUAGES.values()}) == len(LANGUAGES)


def test_prompt_is_chinese_with_chinese_in_the_pair_and_english_otherwise():
    assert build_prompt("hello", "zh", src="en").startswith("将以下文本翻译为繁体中文")
    assert build_prompt("你好", "en", src="zh").startswith("将以下文本翻译为英语")
    p = build_prompt("hello", "ja", [("GPU", "GPU")], src="en")
    assert p.startswith("Reference the following translations:\nGPU translates to GPU\n\nTranslate the following text into Japanese.")
    assert p.endswith("\n\nhello")
    assert build_prompt("こんにちは", "ko", src="ja").startswith("Translate the following text into Korean.")


def test_text_helpers_cover_spaced_and_hangul_text():
    assert tokens("Café costs 3 dollars", "en") == ["café", "costs", "3", "dollars"]
    assert tokens("안녕 GPU", "ko") == ["안", "녕", "gpu"]
    assert join_pieces("We meet next week.", "to set the budget.", "en") == "We meet next week, to set the budget."
    assert join_pieces("We meet next week", "to set the budget.", "en") == "We meet next week to set the budget."
    assert is_noise("Um.", "en") and is_noise("음.", "ko") and not is_noise("Yes, agreed.", "en")


class Asr:
    def __init__(self, text, lang):
        self.text, self.lang, self.calls = text, lang, []

    def transcribe(self, audio, *, lang=None, pair=None, hotwords=None):
        self.calls.append({"lang": lang, "pair": pair})
        return AsrResult(self.text, lang or self.lang, ms=400.0)


class Mt:
    def __init__(self):
        self.calls = []

    def translate(self, text, src, tgt, glossary=None):
        self.calls.append((src, tgt))
        return MtResult(f"[{tgt}] {text}", ms=300.0, tokens=5)


def test_interpreter_works_for_another_pair():
    asr, mt, events = Asr("Let's start the meeting.", "en"), Mt(), []
    interp = Interpreter(asr, mt, pair=("en", "ja"))
    interp.handle(AUDIO, events.append)
    assert asr.calls == [{"lang": None, "pair": ("en", "ja")}]
    assert mt.calls == [("en", "ja")] and events[0]["lang"] == "en" and events[1]["lang"] == "ja"
    interp.asr = Asr("始めましょう。", "ja")
    interp.handle(AUDIO, events.append)
    assert mt.calls[-1] == ("ja", "en")
    # a language outside the pair falls back to the first one rather than crashing
    interp.asr = Asr("Bonjour.", "fr")
    interp.handle(AUDIO, events.append)
    assert events[-2]["lang"] == "en"
