import numpy as np
import pytest

from echo_subbed.asr import AsrResult, lang_code
from echo_subbed.languages import (DEFAULT_PAIR, LANGUAGES, OFFERED, TRIED_PAIRS, choose_pair, describe,
                                   describe_picker, member, other, pair_problem, parse_pair, spoken)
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
        assert lang_code(lang.asr_name) == spoken(code)  # the recogniser's name maps back to the spoken language
    heard = {spoken(code) for code in LANGUAGES}
    assert len({LANGUAGES[code].asr_name for code in heard}) == len(heard)  # one name per spoken language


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


# ---- Simplified Chinese, and choosing the pair ---------------------------------

def test_simplified_chinese_is_a_written_form_of_the_same_spoken_language():
    assert spoken("zhs") == "zh" and spoken("zh") == "zh" and spoken("ja") == "ja"
    assert member(("zhs", "ja"), "zh") == "zhs" and member(("zh", "ja"), "zh") == "zh"
    assert member(("en", "ja"), "zh") is None and member(("en", "ja"), "klingon") is None
    with pytest.raises(ValueError, match="same spoken language"):
        parse_pair("zh,zhs")
    assert [d["html"] for d in describe(("zhs", "ja"))] == ["zh-Hans", "ja"]
    assert describe(("zh", "en"))[0]["html"] == "zh-Hant"
    assert lang_code("Chinese") == "zh"  # the recogniser cannot tell the scripts apart


def test_the_pair_comes_from_the_flag_then_the_saved_choice_then_the_default():
    assert choose_pair("en,ja", "zhs,ja") == ("en", "ja")
    assert choose_pair(None, "zhs,ja") == ("zhs", "ja")
    assert choose_pair(None, None) == DEFAULT_PAIR
    # a damaged settings file must not stop the app (it has no console to say why)
    assert choose_pair(None, "zh,zhs") == DEFAULT_PAIR and choose_pair(None, ["en"]) == DEFAULT_PAIR
    with pytest.raises(ValueError):
        choose_pair("zh,xx", "en,ja")  # a bad flag is the user's to fix


def test_the_picker_lists_languages_not_pairs():
    picker = describe_picker(("zhs", "ja"))
    assert [l["code"] for l in picker["languages"]] == list(OFFERED)  # any two of these can be chosen
    assert picker["current"] == ["zhs", "ja"] and picker["tried"] == [list(p) for p in TRIED_PAIRS]
    by_code = {l["code"]: l for l in picker["languages"]}
    assert by_code["zhs"]["native"] == "简体中文" and by_code["zhs"]["spoken"] == by_code["zh"]["spoken"] == "zh"
    # a language set with --langs is listed too, so the picker can always show the pair in use
    assert [l["code"] for l in describe_picker(("en", "ko"))["languages"]] == [*OFFERED, "ko"]
    # every two different spoken languages on the list can be a meeting; the rest say why not
    for a in OFFERED:
        for b in OFFERED:
            problem = pair_problem(a, b)
            assert (problem is None) == (spoken(a) != spoken(b)), (a, b)
    assert "same spoken language" in pair_problem("zh", "zhs") and "two different" in pair_problem("ja", "ja")


def test_prompt_for_simplified_chinese_is_chinese_and_names_plain_chinese():
    assert build_prompt("こんにちは", "zhs", src="ja").startswith("将以下文本翻译为中文")
    assert build_prompt("你好", "ja", src="zhs").startswith("将以下文本翻译为日语")


class FixedMt:
    """A translator that answers with a fixed sentence, whatever the input."""

    def __init__(self, text):
        self.text, self.calls = text, []

    def translate(self, text, src, tgt, glossary=None):
        self.calls.append((text, src, tgt))
        return MtResult(self.text, ms=300.0, tokens=5)


def test_simplified_meeting_keeps_simplified_and_traditional_meeting_keeps_traditional():
    # The recogniser writes Simplified and says "zh", whichever script the meeting reads.
    said = "这个软件下个月要升级。"
    events = []
    asr, mt = Asr(said, "zh"), FixedMt("来月アップグレードします。")
    Interpreter(asr, mt, pair=("zhs", "ja")).handle(AUDIO, events.append)
    assert asr.calls == [{"lang": None, "pair": ("zhs", "ja")}]
    assert events[0]["lang"] == "zhs" and events[0]["text"] == said  # stays Simplified
    assert mt.calls == [(said, "zhs", "ja")] and events[1]["lang"] == "ja"

    events = []
    Interpreter(Asr(said, "zh"), FixedMt("x"), pair=("zh", "ja")).handle(AUDIO, events.append)
    assert events[0]["lang"] == "zh" and events[0]["text"] == "這個軟件下個月要升級。"  # as before

    # Into Chinese: a name the translator copied in Japanese form is written in the reader's script.
    for pair, shown in ((("zhs", "ja"), "渡边先生下周来。"), (("zh", "ja"), "渡邊先生下週來。")):
        events = []
        mt = FixedMt("渡辺先生下週來。" if pair[0] == "zh" else "渡辺先生下周来。")
        Interpreter(Asr("渡辺さんは来週来ます。", "ja"), mt, pair=pair).handle(AUDIO, events.append)
        assert events[1]["lang"] == pair[0] and events[1]["text"] == shown


def test_a_lock_left_from_another_pair_means_detect():
    asr, events = Asr("Hello.", "en"), []
    interp = Interpreter(asr, Mt(), pair=("en", "ja"))
    interp.handle(AUDIO, events.append, mode="zh")  # a key press that raced a change of languages
    assert asr.calls == [{"lang": None, "pair": ("en", "ja")}]
    interp = Interpreter(Asr("你好。", "zh"), Mt(), pair=("zhs", "ja"))
    interp.handle(AUDIO, events.append, mode="zh")  # "zh" means the Chinese side of this meeting
    assert interp.asr.calls == [{"lang": "zhs", "pair": None}]


def test_reset_starts_a_new_line_after_the_clocks_restart():
    events = []
    interp = Interpreter(Asr("我們下週開會。", "zh"), Mt())
    interp.handle(AUDIO, events.append, span=(600.0, 602.0))
    interp.reset()  # pause or change of languages: the channel clock starts again at 0
    interp.handle(AUDIO, events.append, span=(1.0, 3.0))
    assert [e["id"] for e in events if e["type"] == "source"] == [1, 2]  # not glued onto line 1
    assert not events[-1]["revised"]
