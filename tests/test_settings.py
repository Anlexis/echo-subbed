import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from echo_subbed import settings as st
from echo_subbed.api import add_settings_routes
from echo_subbed.glossary import Glossary, GlossaryFile
from echo_subbed.speech import Speaker

SAY_VOICES = """\
Eddy (Japanese (Japan)) ja_JP    # こんにちは! 私の名前はEddyです。
Kyoko               ja_JP    # こんにちは! 私の名前はKyokoです。
Meijia              zh_TW    # 你好，我叫美佳。
Samantha            en_US    # Hello! My name is Samantha.
Tingting            zh_CN    # 你好！我叫婷婷。
"""


def test_parse_voices_and_outputs():
    voices = st.parse_voices(SAY_VOICES)
    assert voices["ja"] == ["Eddy (Japanese (Japan))", "Kyoko"] and voices["zh"] == ["Meijia"]
    assert voices["en"] == ["Samantha"] and voices["ko"] == []  # zh_CN is not Taiwan Mandarin
    twice = "Kyoko (Japanese (Japan)) ja_JP    # a\nKyoko (Japanese (Japan)) ja_JP    # b\n"
    assert st.parse_voices(twice)["ja"] == ["Kyoko (Japanese (Japan))"]  # listed once
    assert st.match_voice("Kyoko", ["Eddy (Japanese (Japan))", "Kyoko (Japanese (Japan))"]) == "Kyoko (Japanese (Japan))"
    assert st.match_voice("Kyoko", ["Eddy", "Kyoko"]) == "Kyoko"
    assert st.match_voice("Gone", ["Kyoko"]) == "Gone"
    assert st.parse_outputs("   70 MacBook Air Speakers\n  112 BlackHole 2ch\n") == ["MacBook Air Speakers", "BlackHole 2ch"]


def test_terms_round_trip_through_the_editor_and_the_file(tmp_path):
    path = tmp_path / "glossary.yaml"
    rows = [
        {"term": "Agentic Star", "zh": "", "ja": "", "sounds_like": "エージェンティックスター、 agentic start"},
        {"term": "", "zh": "齊藤", "ja": "斉藤", "sounds_like": ["斎藤", "齋藤", "斎藤"]},
        {"term": "gradient descent", "zh": "", "ja": "勾配降下法", "sounds_like": []},
        {"term": "", "zh": "", "ja": "", "sounds_like": ""},  # blank row is dropped
    ]
    assert st.save_terms(path, rows) == 3
    text = path.read_text(encoding="utf-8")
    assert text.startswith("# Terms and names") and "齊藤" in text  # readable, not escaped
    g = Glossary.load(path)
    assert [(t.term, t.zh, t.ja) for t in g.terms] == [
        ("Agentic Star", "Agentic Star", "Agentic Star"), ("齊藤", "齊藤", "斉藤"),
        ("gradient descent", "gradient descent", "勾配降下法")]
    assert g.terms[0].aliases == ("エージェンティックスター", "agentic start")
    assert g.terms[1].aliases == ("斎藤", "齋藤")  # duplicates removed
    assert st.terms_to_rows(g) == [
        {"term": "Agentic Star", "zh": "", "ja": "", "sounds_like": ["エージェンティックスター", "agentic start"], "other": {}},
        {"term": "", "zh": "齊藤", "ja": "斉藤", "sounds_like": ["斎藤", "齋藤"], "other": {}},
        {"term": "gradient descent", "zh": "", "ja": "勾配降下法", "sounds_like": [], "other": {}},
    ]


def test_terms_in_other_languages_survive_an_edit_in_another_pair(tmp_path):
    path = tmp_path / "glossary.yaml"
    path.write_text("terms:\n  - term: gradient descent\n    ja: 勾配降下法\n    ko: 경사 하강법\n", encoding="utf-8")
    g = Glossary.load(path)
    assert g.terms[0].form("ko") == "경사 하강법" and g.terms[0].form("en") == "gradient descent"
    rows = st.terms_to_rows(g, ("zh", "ja"))  # editing while the meeting is zh/ja
    assert rows == [{"term": "gradient descent", "zh": "", "ja": "勾配降下法", "sounds_like": [], "other": {"ko": "경사 하강법"}}]
    rows[0]["zh"] = "梯度下降"
    st.save_terms(path, rows)
    again = Glossary.load(path).terms[0]
    assert (again.zh, again.ja, again.form("ko")) == ("梯度下降", "勾配降下法", "경사 하강법")
    assert st.terms_to_rows(Glossary.load(path), ("en", "ko"))[0]["ko"] == "경사 하강법"
    assert Glossary.load(path).hotwords(pair=("en", "ko")) == ["gradient descent", "경사 하강법"]


def test_saved_choices(tmp_path):
    path = tmp_path / "settings.json"
    assert st.load_saved(path) == {}
    st.save_choice("asr", "org/model", path)
    st.save_choice("speak", {"ja": "AirPods"}, path)
    assert json.loads(path.read_text()) == {"asr": "org/model", "speak": {"ja": "AirPods"}}
    path.write_text("not json")
    assert st.load_saved(path) == {}


def fake_model(cache, repo, complete=True):
    folder = cache / ("models--" + repo.replace("/", "--"))
    (folder / "snapshots" / "abc").mkdir(parents=True)
    (folder / "blobs").mkdir()
    if complete:
        (folder / "snapshots" / "abc" / "model.safetensors").write_bytes(b"x" * 1_000_001)
        (folder / "blobs" / "stale.incomplete").write_bytes(b"")  # left by an interrupted earlier try
    else:
        (folder / "snapshots" / "abc" / "config.json").write_text("{}")
        (folder / "blobs" / "w.incomplete").write_bytes(b"x" * 500)


def test_download_state_and_listing(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path))
    fake_model(tmp_path, st.DEFAULTS["asr"])
    fake_model(tmp_path, "mlx-community/Hy-MT2-7B-4bit", complete=False)
    assert st.is_downloaded(st.DEFAULTS["asr"])
    assert not st.is_downloaded("mlx-community/Hy-MT2-7B-4bit")  # still partial
    assert not st.is_downloaded("org/never-fetched")

    class Proc:
        def __init__(self, code=None):
            self.returncode, self.stderr, self.terminated = code, None, False

        def poll(self):
            return self.returncode

        def terminate(self):
            self.terminated = True

    started = []

    def runner(cmd, **kw):
        started.append((cmd, kw["env"]))
        return Proc()

    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    d = st.Downloads(runner=runner)
    d.start("mlx-community/Hy-MT2-7B-4bit")
    cmd, env = started[0]
    assert cmd[1:] == ["download", "mlx-community/Hy-MT2-7B-4bit"] and "HF_HUB_OFFLINE" not in env
    assert d.state("mlx-community/Hy-MT2-7B-4bit", size_gb=1e-6) == {"percent": 50}  # 500 of 1000 bytes
    listing = st.model_listing({"asr": st.DEFAULTS["asr"], "mt": "custom/model"}, d)
    asr = {o["id"]: o for o in listing["asr"]["options"]}
    assert asr[st.DEFAULTS["asr"]]["downloaded"] and asr[st.DEFAULTS["asr"]]["download"] is None
    assert listing["mt"]["options"][-1]["id"] == "custom/model"  # a command-line model still shows
    assert listing["disk_free_gb"] > 0
    proc = d._procs["mlx-community/Hy-MT2-7B-4bit"]
    d.cancel("mlx-community/Hy-MT2-7B-4bit")
    assert proc.terminated and d.state("mlx-community/Hy-MT2-7B-4bit", 1) is None
    d._procs["org/bad"] = Proc(code=1)
    assert "error" in d.state("org/bad", 1)
    try:
        d.start("not a repo; rm -rf")
        assert False
    except ValueError:
        pass


class FakeEngine:
    def __init__(self, tmp_path):
        self.speaker = Speaker({"ja": "AirPods"}, run=lambda cmd, check=False: self.said.append(cmd))
        self.glossary_file = GlossaryFile(tmp_path / "glossary.yaml")
        self.models = dict(st.DEFAULTS)
        self.pair = ("zh", "ja")
        self.said, self.requested, self.speech = [], [], []

    def request_model(self, kind, repo):
        self.requested.append((kind, repo))

    def set_speech(self, lang, voice=None, device=None):
        self.speech.append((lang, voice, device))


def test_settings_api(tmp_path, monkeypatch):
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))
    fake_model(tmp_path / "hub", "mlx-community/Qwen3-ASR-0.6B-8bit")
    monkeypatch.setattr(st, "installed_voices", lambda: {"ja": ["Kyoko", "Eddy (Japanese (Japan))"], "zh": ["Meijia"], "en": ["Samantha"]})
    monkeypatch.setattr(st, "output_names", lambda: ["MacBook Air Speakers", "AirPods"])
    engine = FakeEngine(tmp_path)
    app = FastAPI()
    add_settings_routes(app, engine, st.Downloads(runner=lambda *a, **k: None))
    client = TestClient(app)

    data = client.get("/api/settings").json()
    assert data["voice"]["languages"]["ja"] == {"name": "Japanese", "voice": "Kyoko", "device": "AirPods",
                                                "voices": ["Kyoko", "Eddy (Japanese (Japan))"]}
    assert data["voice"]["languages"]["zh"]["device"] == "" and data["terms"] == []
    assert data["models"]["asr"]["current"] == st.DEFAULTS["asr"]

    assert client.put("/api/terms", json={"terms": [{"term": "Agentic Star"}]}).json()["count"] == 1
    assert client.get("/api/settings").json()["terms"][0]["term"] == "Agentic Star"
    assert client.put("/api/terms", json={"terms": "nope"}).status_code == 400

    assert client.post("/api/models/use", json={"kind": "asr", "id": "mlx-community/Qwen3-ASR-0.6B-8bit"}).status_code == 200
    assert engine.requested == [("asr", "mlx-community/Qwen3-ASR-0.6B-8bit")]
    assert client.post("/api/models/use", json={"kind": "mt", "id": "mlx-community/Hy-MT2-7B-4bit"}).status_code == 409
    assert client.post("/api/models/use", json={"kind": "tts", "id": "a/b"}).status_code == 400
    assert client.post("/api/models/download", json={"id": "../etc"}).status_code == 400

    assert client.post("/api/voice", json={"lang": "ja", "voice": "Eddy (Japanese (Japan))"}).status_code == 200
    assert client.post("/api/voice", json={"lang": "zh", "device": "AirPods"}).status_code == 200
    assert client.post("/api/voice", json={"lang": "zh", "device": ""}).status_code == 200  # off
    assert engine.speech == [("ja", "Eddy (Japanese (Japan))", None), ("zh", None, "AirPods"), ("zh", None, "")]
    assert client.post("/api/voice", json={"lang": "ja", "voice": "Samantha"}).status_code == 400
    assert client.post("/api/voice", json={"lang": "en", "voice": "Samantha"}).status_code == 400  # not in this meeting's pair
    assert client.post("/api/voice", json={"lang": "ja", "device": "Unplugged"}).status_code == 400
    assert client.post("/api/voice/preview", json={"lang": "ja", "voice": "Samantha"}).status_code == 400


def test_names_keep_every_spelling_when_edited_under_another_pair(tmp_path):
    """Autosave rewrites every entry, so an edit under English-Japanese must not
    lose the Chinese spelling of a name (it used to become the Japanese one)."""
    path = tmp_path / "glossary.yaml"
    path.write_text("terms:\n  - zh: 齊藤\n    ja: 斉藤\n    sounds_like: [斎藤]\n  - term: Agentic Star\n", encoding="utf-8")
    for pair in (("en", "ja"), ("zhs", "ja"), ("zh", "ja")):
        rows = st.terms_to_rows(Glossary.load(path), pair)
        st.save_terms(path, rows)  # what the editor does on any change
        saito, star = Glossary.load(path).terms
        assert (saito.zh, saito.ja, saito.aliases) == ("齊藤", "斉藤", ("斎藤",)), pair
        assert saito.forms == {} and (star.term, star.zh, star.ja) == ("Agentic Star",) * 3, pair
    assert "zhs:" not in path.read_text(encoding="utf-8").split("terms:")[1]  # derived, so not written out


def test_simplified_column_shows_the_derived_spelling_and_keeps_a_different_one(tmp_path):
    path = tmp_path / "glossary.yaml"
    path.write_text("terms:\n  - zh: 齊藤\n    ja: 斉藤\n", encoding="utf-8")
    rows = st.terms_to_rows(Glossary.load(path), ("zhs", "ja"))
    assert rows == [{"term": "", "zhs": "齐藤", "ja": "斉藤", "sounds_like": [], "other": {"zh": "齊藤"}}]
    rows[0]["zhs"] = "斋藤"  # the user wants another character here
    st.save_terms(path, rows)
    saito = Glossary.load(path).terms[0]
    assert (saito.zh, saito.form("zhs"), saito.ja) == ("齊藤", "斋藤", "斉藤")
    assert "zhs: 斋藤" in path.read_text(encoding="utf-8")


def test_languages_api_and_engine_switch(tmp_path, monkeypatch):
    from echo_subbed.pipeline import Interpreter
    from echo_subbed.server import Config, Engine, Hub
    from test_languages import AUDIO, Asr, Mt

    saved = {"speak": {"ja": "AirPods", "zh": "BlackHole 2ch", "en": "MacBook Air Speakers"}}
    monkeypatch.setattr(st, "load_saved", lambda *a, **k: dict(saved))
    monkeypatch.setattr(st, "save_choice", lambda key, value, *a, **k: saved.__setitem__(key, value))
    monkeypatch.setattr(st, "installed_voices", lambda: {code: [] for code in st.VOICE_LOCALES})
    monkeypatch.setattr(st, "output_names", lambda: [])
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hub"))

    hub, events = Hub(), []
    hub.emit = events.append
    engine = Engine(hub, Config(glossary=tmp_path / "glossary.yaml", timing_log=None, app="zoom",
                                speak={"ja": "AirPods", "zh": "BlackHole 2ch"}))
    engine.modes["mic"] = "zh"  # locked to the Chinese speaker
    interpreter = Interpreter(Asr("你好。", "zh"), Mt(), pair=engine.pair)
    interpreter.handle(AUDIO, lambda e: None, span=(1.0, 2.0))

    app = FastAPI()
    add_settings_routes(app, engine, st.Downloads(runner=lambda *a, **k: None))
    client = TestClient(app)
    assert client.get("/api/settings").json()["picker"]["current"] == ["zh", "ja"]
    assert client.post("/api/languages", json={"pair": ["zh", "zhs"]}).status_code == 400
    assert client.post("/api/languages", json={"pair": ["xx", "ja"]}).status_code == 400
    assert client.post("/api/languages", json={}).status_code == 400
    assert not engine._wanted  # nothing was asked of the engine

    # Nothing to do: no change, no reset.
    assert engine._apply_requests(interpreter) is False

    assert client.post("/api/languages", json={"pair": ["en", "ja"]}).status_code == 200
    assert engine.pair == ("zh", "ja")  # not yet: the engine thread applies it between sentences
    assert engine._apply_requests(interpreter) is True
    assert engine.pair == interpreter.pair == ("en", "ja")
    assert engine.modes == {"mic": "auto", "app": "en"}  # the zh lock is gone; the app speaks the first language
    assert engine.speaker.devices == {"ja": "AirPods", "en": "MacBook Air Speakers"}  # Chinese output dropped
    assert saved["langs"] == "en,ja"
    assert [e["state"] for e in events] == ["loading", "listening"]
    assert [l["code"] for l in events[-1]["pair"]] == ["en", "ja"] and events[-1]["langs"]["zhs"]["html"] == "zh-Hans"
    assert interpreter.asr.calls[-1] == {"lang": "en", "pair": None}  # warmed up in the new pair

    # Traditional -> Simplified keeps a lock on "the Chinese side", and works while paused.
    engine.request_pair(("zh", "ja")); engine._apply_requests(interpreter)
    engine.modes["mic"] = "zh"
    engine.paused = True
    engine.request_pair(("zhs", "ja"))
    assert engine._apply_requests(interpreter) is True
    assert engine.modes == {"mic": "zhs", "app": "zhs"} and events[-1]["state"] == "paused"
    assert engine.speaker.devices == {"ja": "AirPods"}  # no Simplified output was ever chosen
    assert client.get("/api/settings").json()["picker"]["current"] == ["zhs", "ja"]
    # any two listed languages can be chosen, in the order given: here English first, Chinese second
    assert client.post("/api/languages", json={"pair": ["en", "zh"]}).status_code == 200
    engine.paused = False
    engine._apply_requests(interpreter)
    assert engine.pair == ("en", "zh") and saved["langs"] == "en,zh"
    assert engine.modes == {"mic": "zh", "app": "zh"}  # locks on the Chinese side follow it into the new pair
