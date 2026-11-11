import json

import numpy as np
from fastapi.testclient import TestClient

from echo_subbed.asr import AsrResult
from echo_subbed.glossary import Glossary, Term
from echo_subbed.mt import MtResult
from echo_subbed.pipeline import Interpreter, is_noise
from echo_subbed.server import Hub, create_app
from echo_subbed.textnorm import number_spans

AUDIO = np.zeros(16000, dtype=np.float32)


class FakeAsr:
    def __init__(self, text, lang):
        self.text, self.lang, self.calls = text, lang, []

    def transcribe(self, audio, *, lang=None, pair=None, hotwords=None):
        self.calls.append({"lang": lang, "pair": pair, "hotwords": hotwords})
        return AsrResult(self.text, lang or self.lang, ms=400.0, confidence=None if lang else 0.97)


class FakeMt:
    def __init__(self):
        self.calls = []

    def translate(self, text, src, tgt, glossary=None):
        self.calls.append((text, src, tgt))
        return MtResult(f"[{tgt}] {text}", ms=300.0, tokens=5)


def test_number_spans():
    assert number_spans("預算是 3,500 萬，成長12.5%") == [
        ("預算是 ", False), ("3,500 萬", True), ("，成長", False), ("12.5%", True)]
    assert number_spans("一定要在三百萬以內") == [("一定要在", False), ("三百萬", True), ("以內", False)]
    assert number_spans("沒有數字") == [("沒有數字", False)]
    assert number_spans("") == []


def test_is_noise():
    assert is_noise("嗯。", "zh") and is_noise("", "ja") and is_noise("。", "zh")
    assert not is_noise("嗯，好的。", "zh") and not is_noise("はい", "ja")


def test_auto_mode_detects_between_the_pair_and_translates_to_the_other(tmp_path):
    asr, mt, events = FakeAsr("这个软件要 30 天", "zh"), FakeMt(), []
    log = tmp_path / "timings.jsonl"
    interp = Interpreter(asr, mt, Glossary([Term("GPU", "GPU", "GPU")]), timing_log=log)
    interp.handle(AUDIO, events.append, waited_ms=50)
    assert asr.calls == [{"lang": None, "pair": ("zh", "ja"), "hotwords": ["GPU"]}]
    src, dst = events
    assert src["type"] == "source" and src["lang"] == "zh" and src["auto"] is True
    assert src["text"] == "這個軟件要 30 天"  # shown in Traditional
    assert ("30", True) in src["parts"]
    assert mt.calls == [("這個軟件要 30 天", "zh", "ja")]
    assert dst["type"] == "translation" and dst["id"] == src["id"] and dst["lang"] == "ja"
    assert (src["asr_ms"], dst["mt_ms"], dst["total_ms"]) == (400, 300, 750)
    row = json.loads(log.read_text())
    assert (row["asr_ms"], row["mt_ms"], row["total_ms"], row["lang"]) == (400, 300, 750, "zh")


def test_locked_mode_forces_the_language():
    asr, mt, events = FakeAsr("こんにちは", "zh"), FakeMt(), []
    interp = Interpreter(asr, mt, mode="ja")
    interp.handle(AUDIO, events.append)
    assert asr.calls[0]["lang"] == "ja" and asr.calls[0]["pair"] is None
    assert events[0]["lang"] == "ja" and events[0]["auto"] is False
    assert mt.calls == [("こんにちは", "ja", "zh")]


def test_noise_is_dropped_and_ids_count_up():
    events = []
    interp = Interpreter(FakeAsr("嗯。", "zh"), FakeMt())
    interp.handle(AUDIO, events.append)
    assert events == []
    interp.asr = FakeAsr("好的", "zh")
    interp.handle(AUDIO, events.append)
    interp.handle(AUDIO, events.append)
    assert [e["id"] for e in events] == [1, 1, 2, 2]


class FakeEngine:
    def __init__(self, hub):
        self.hub, self.modes = hub, []

    def start(self):
        pass

    def set_mode(self, mode, channel="mic"):
        self.modes.append(mode)
        self.hub.emit({"type": "status", "mode": mode})


def test_page_and_websocket_mode_switch_and_history():
    hub = Hub()
    engine = FakeEngine(hub)
    hub.remember({"type": "source", "id": 1, "lang": "zh", "text": "你好", "parts": [["你好", False]]})
    hub.remember({"type": "translation", "id": 1, "lang": "ja", "text": "こんにちは", "parts": [["こんにちは", False]]})
    with TestClient(create_app(hub, engine)) as client:
        assert "Echo-subbed" in client.get("/").text
        with client.websocket_connect("/ws") as ws:
            assert ws.receive_json() == {"type": "role", "viewer": False}
            assert ws.receive_json()["mode"] == "auto"
            history = ws.receive_json()
            assert history["sentences"][0]["translation"]["text"] == "こんにちは"
            ws.send_json({"type": "mode", "mode": "ja"})
            assert ws.receive_json() == {"type": "status", "mode": "ja"}
            ws.send_json({"type": "mode", "mode": "klingon"})  # ignored
            ws.send_json({"type": "mode", "mode": "zh"})
            assert ws.receive_json() == {"type": "status", "mode": "zh"}
    assert engine.modes == ["ja", "zh"]
    assert hub.status["mode"] == "zh"
