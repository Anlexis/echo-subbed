import numpy as np

from echo_subbed.asr import AsrResult
from echo_subbed.mt import MtResult
from echo_subbed.pipeline import Interpreter, is_prompt_echo, is_unsure_blip, join_pieces
from echo_subbed.server import Hub
from echo_subbed.speech import HeldSpeech

AUDIO = np.zeros(16000 * 2, dtype=np.float32)  # 2 s


class ScriptedAsr:
    def __init__(self, *results):
        self.results = list(results)

    def transcribe(self, audio, *, lang=None, pair=None, hotwords=None):
        text, detected = self.results.pop(0)
        return AsrResult(text, lang or detected, ms=400.0)


class EchoMt:
    def translate(self, text, src, tgt, glossary=None):
        return MtResult(f"[{tgt}] {text}", ms=300.0, tokens=5)


def run(interp, *spans, channel="mic"):
    events = []
    for span in spans:
        interp.handle(AUDIO, events.append, channel=channel, span=span)
    return events


def test_join_pieces():
    assert join_pieces("我們下週要開會。", "討論預算。", "zh") == "我們下週要開會，討論預算。"
    assert join_pieces("来週の会議で。", "予算を決めます。", "ja") == "来週の会議で、予算を決めます。"
    assert join_pieces("真的嗎？", "好。", "zh") == "真的嗎？好。"
    assert join_pieces("we use GPU", "and CPU", "zh") == "we use GPU and CPU"


def test_speaker_who_resumes_quickly_extends_the_same_line():
    interp = Interpreter(ScriptedAsr(("我們下週要開會。", "zh"), ("討論預算。", "zh")), EchoMt())
    src1, dst1, src2, dst2 = run(interp, (0.0, 2.0), (3.2, 5.0))  # 1.2 s pause
    assert src1["revised"] is False and src2["revised"] is True
    assert src2["id"] == src1["id"] == dst2["id"]
    assert src2["text"] == "我們下週要開會，討論預算。"
    assert dst2["text"] == "[ja] 我們下週要開會，討論預算。"  # the whole line is re-translated


def test_long_pause_starts_a_new_line():
    interp = Interpreter(ScriptedAsr(("第一句。", "zh"), ("第二句。", "zh")), EchoMt())
    src1, _, src2, _ = run(interp, (0.0, 2.0), (4.5, 6.0))  # 2.5 s pause
    assert src2["id"] == src1["id"] + 1 and src2["revised"] is False and src2["text"] == "第二句。"


def test_other_language_other_channel_or_no_timing_never_join():
    interp = Interpreter(ScriptedAsr(("好的。", "zh"), ("はい。", "ja")), EchoMt())
    src1, _, src2, _ = run(interp, (0.0, 2.0), (2.5, 4.0))
    assert src2["id"] != src1["id"]  # a quick reply in the other language is a new line

    interp = Interpreter(ScriptedAsr(("一。", "zh"), ("二。", "zh")), EchoMt())
    events = []
    interp.handle(AUDIO, events.append, channel="mic", span=(0.0, 2.0))
    interp.handle(AUDIO, events.append, channel="app", span=(2.5, 4.0))
    assert events[2]["id"] != events[0]["id"]

    interp = Interpreter(ScriptedAsr(("一。", "zh"), ("二。", "zh")), EchoMt())
    events = []
    interp.handle(AUDIO, events.append)
    interp.handle(AUDIO, events.append)
    assert events[2]["id"] != events[0]["id"]


def test_joining_can_be_turned_off_and_lines_stop_growing():
    interp = Interpreter(ScriptedAsr(("一。", "zh"), ("二。", "zh")), EchoMt(), merge_gap_s=0)
    src1, _, src2, _ = run(interp, (0.0, 2.0), (2.1, 4.0))
    assert src2["id"] != src1["id"]

    interp = Interpreter(ScriptedAsr(*[(f"{i}。", "zh") for i in range(4)]), EchoMt(), max_merged_s=5.0)
    ids = [e["id"] for e in run(interp, (0, 2), (2, 4), (4, 6), (6, 8)) if e["type"] == "source"]
    assert ids == [1, 1, 2, 2]  # 2 s + 2 s fits in 5 s; a third piece starts a new line


def test_noise_between_pieces_is_ignored():
    interp = Interpreter(ScriptedAsr(("我們下週。", "zh"), ("嗯。", "zh"), ("要開會。", "zh")), EchoMt())
    events = run(interp, (0.0, 2.0), (2.5, 3.0), (3.4, 5.0))
    assert [e["id"] for e in events] == [1, 1, 1, 1]
    assert events[2]["text"] == "我們下週，要開會。"


def test_hub_replaces_a_revised_line_in_its_history():
    hub = Hub()
    hub.remember({"type": "source", "id": 1, "text": "我們下週。"})
    hub.remember({"type": "translation", "id": 1, "text": "来週。"})
    hub.remember({"type": "source", "id": 1, "text": "我們下週，要開會。", "revised": True})
    hub.remember({"type": "translation", "id": 1, "text": "来週、会議をします。", "revised": True})
    (line,) = hub.sentences
    assert line["source"]["text"] == "我們下週，要開會。" and line["translation"]["text"] == "来週、会議をします。"


def test_voice_waits_for_the_turn_to_end_and_speaks_the_final_version():
    said = []
    held = HeldSpeech(lambda text, lang: said.append(text), gap_s=2.0)
    held.update("mic", 1, "来週。", "ja", end_s=2.0)
    held.tick("mic", clock_s=3.0, speech_start_s=None)  # only 1 s of quiet so far
    assert said == []
    held.tick("mic", clock_s=3.4, speech_start_s=3.2)  # resumed 1.2 s after: will join
    held.update("mic", 1, "来週、会議をします。", "ja", end_s=5.0)  # the revision replaces it
    held.tick("mic", clock_s=6.0, speech_start_s=None)
    assert said == []
    held.tick("mic", clock_s=7.1, speech_start_s=None)  # quiet for more than 2 s
    assert said == ["来週、会議をします。"]
    held.tick("mic", clock_s=9.0, speech_start_s=None)
    assert said == ["来週、会議をします。"]  # spoken once


def test_voice_speaks_at_once_when_a_new_line_starts_or_speech_resumes_late():
    said = []
    held = HeldSpeech(lambda text, lang: said.append(text), gap_s=2.0)
    held.update("app", 1, "一", "ja", end_s=2.0)
    held.update("app", 2, "二", "ja", end_s=4.0)  # a different line: the first is final
    assert said == ["一"]
    held.tick("app", clock_s=6.5, speech_start_s=6.4)  # next speech began 2.4 s later: cannot join
    assert said == ["一", "二"]
    held.update("mic", 3, "三", "zh", end_s=1.0)
    held.flush()
    assert said == ["一", "二", "三"]


def test_terms_are_corrected_in_the_source_and_the_translation():
    from echo_subbed.glossary import Glossary, Term

    class NameMt:
        def translate(self, text, src, tgt, glossary=None):
            return MtResult("明天，斎藤先生和渡辺先生會來。", ms=300.0, tokens=5)

    g = Glossary([Term("齊藤", "齊藤", "斉藤", ("斎藤", "齋藤"))])
    interp = Interpreter(ScriptedAsr(("明日、斎藤さんと渡辺さんが来ます。", "ja")), NameMt(), g)
    src, dst = run(interp, (0.0, 2.0))
    assert src["text"] == "明日、斉藤さんと渡辺さんが来ます。"  # the listed Saito; Watanabe untouched in Japanese
    assert dst["text"] == "明天，齊藤先生和渡邊先生會來。"  # listed spelling; 渡辺 -> 渡邊 automatically


def test_terms_list_read_back_on_noise_is_recognised_as_an_echo():
    hot = ["Agentic Star", "齊藤", "斉藤", "林志明", "林さん"]
    assert is_prompt_echo("Agentic Star, 齊藤, 斉藤, 林志明, 林さん。", hot)
    assert is_prompt_echo("齐藤，林志明，林さん。", hot)  # partial, and in Simplified
    assert is_prompt_echo("agentic star、齊藤", hot)
    assert not is_prompt_echo("齊藤先生明天會來。", hot)
    assert not is_prompt_echo("Agentic Star 的規格，齊藤", hot)
    assert not is_prompt_echo("Agentic Star。", hot)  # one term alone could be a real answer...
    assert is_prompt_echo("Agentic Star。", ["Agentic Star"])  # ...unless it is the whole list
    assert not is_prompt_echo("Agentic Star, 齊藤", None) and not is_prompt_echo("。", hot)


def test_unsure_blip():
    assert is_unsure_blip("你。", "zh", 0.69) and is_unsure_blip("其實，", "zh", 0.35)
    assert not is_unsure_blip("是。", "zh", 0.93)  # a clear, confident "yes" is kept
    assert not is_unsure_blip("我們下週要開會。", "zh", 0.5)  # long enough to be speech
    assert not is_unsure_blip("你。", "zh", None)


def test_echo_and_blips_never_reach_the_screen():
    from echo_subbed.glossary import Glossary, Term

    class NoisyAsr:
        def __init__(self):
            self.out = [("Agentic Star, 齊藤。", 0.99), ("你。", 0.6), ("好的。", 0.95)]

        def transcribe(self, audio, *, lang=None, pair=None, hotwords=None):
            text, certainty = self.out.pop(0)
            return AsrResult(text, "zh", ms=400.0, certainty=certainty)

    g = Glossary([Term("Agentic Star", "Agentic Star", "Agentic Star"), Term("齊藤", "齊藤", "斉藤")])
    interp = Interpreter(NoisyAsr(), EchoMt(), g)
    events = run(interp, (0, 1), (5, 6), (10, 11))
    assert [e["text"] for e in events if e["type"] == "source"] == ["好的。"]
