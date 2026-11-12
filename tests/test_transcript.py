import time

from fastapi.testclient import TestClient

from echo_subbed.server import Hub, create_app
from echo_subbed.speech import HeldSpeech
from echo_subbed.transcript import Transcript


def src(i, text, lang="zh", channel="mic"):
    return {"type": "source", "id": i, "lang": lang, "text": text, "channel": channel, "parts": []}


def dst(i, text):
    return {"type": "translation", "id": i, "text": text, "parts": []}


def test_transcript_keeps_the_final_version_of_each_line():
    t = Transcript(clock=lambda: 1_800_000_000.0)
    t.remember(src(1, "我們下週。"))
    t.remember(dst(1, "来週。"))
    t.remember(src(1, "我們下週，要開會。"))  # the speaker carried on
    t.remember(dst(1, "来週、会議をします。"))
    t.remember(src(2, "はい | OK", lang="ja", channel="app"))
    t.remember(dst(9, "orphan"))  # ignored: no such line
    stamp = time.strftime("%H:%M:%S", time.localtime(1_800_000_000.0))
    assert t.rows({"app": "Zoom"}) == [
        [stamp, "mic", "繁體中文", "我們下週，要開會。", "来週、会議をします。"],
        [stamp, "Zoom", "日本語", "はい | OK", ""],
    ]
    md = t.as_markdown({"app": "Zoom"})
    assert md.startswith("# Echo-subbed transcript, ") and "| Time | Source | Language | Original | Translation |" in md
    assert "はい \\| OK" in md  # a pipe must not break the table
    csv_text = t.as_csv()
    assert csv_text.startswith("\ufeffTime,Source,Language,Original,Translation")
    assert "我們下週，要開會。,来週、会議をします。" in csv_text
    t.clear()
    assert t.rows() == []


def test_download_and_clear_endpoints():
    hub = Hub()
    hub.remember(src(1, "你好"))
    hub.remember(dst(1, "こんにちは"))
    with TestClient(create_app(hub)) as client:
        assert client.get("/api/transcript/count").json() == {"lines": 1}
        res = client.get("/api/transcript")
        assert "attachment" in res.headers["content-disposition"] and res.headers["content-disposition"].endswith('.md"')
        assert "你好" in res.text and "こんにちは" in res.text
        assert client.get("/api/transcript?format=csv").headers["content-type"].startswith("text/csv")
        with client.websocket_connect("/ws") as ws:
            for _ in range(3):
                ws.receive_json()  # role, status, history
            assert client.post("/api/transcript/clear").json() == {"ok": True}
            assert ws.receive_json() == {"type": "history", "sentences": []}  # screens are emptied
        assert client.get("/api/transcript/count").json() == {"lines": 0}
    assert len(hub.sentences) == 0
    with TestClient(create_app(hub), client=("192.168.1.9", 1)) as remote:
        assert remote.get("/api/transcript").status_code == 403  # viewers cannot take the transcript


def test_pausing_forgets_speech_that_was_waiting_to_be_spoken():
    said = []
    held = HeldSpeech(lambda text, lang: said.append(text), gap_s=2.0)
    held.update("mic", 1, "一", "ja", end_s=1.0)
    held.clear()
    held.tick("mic", clock_s=9.0, speech_start_s=None)
    held.flush()
    assert said == []
