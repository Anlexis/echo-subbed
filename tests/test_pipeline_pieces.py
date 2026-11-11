import json

import numpy as np

from echo_subbed.asr import lang_code, parse_output, speech_onset
from echo_subbed.bakeoff import markdown_table, summarize_asr, summarize_mt
from echo_subbed.mt import build_prompt
from echo_subbed.samples import load_clips, spread


def test_parse_asr_output():
    assert parse_output("language Chinese<asr_text>你好") == ("zh", "你好")
    assert parse_output("language Japanese<asr_text> こんにちは ") == ("ja", "こんにちは")
    assert parse_output("language Korean<asr_text>x") == ("ko", "x")
    assert parse_output("language Thai<asr_text>x") == ("thai", "x")  # not a language we handle
    assert parse_output("language None<asr_text>") == (None, "")
    assert parse_output("plain text") == (None, "plain text")
    assert lang_code("ENGLISH") == "en"


def test_mt_prompt_plain_and_with_terms():
    plain = build_prompt("你好", "ja")
    assert plain == "将以下文本翻译为日语，注意只需要输出翻译后的结果，不要额外解释：\n\n你好"
    with_terms = build_prompt("こんにちは", "zh", [("GPU", "GPU"), ("学習率", "learning rate")])
    assert with_terms.startswith("参考下面的翻译：\nGPU 翻译成 GPU\n学習率 翻译成 learning rate\n\n将以下文本翻译为繁体中文")
    assert with_terms.endswith("\n\nこんにちは")


def test_load_clips_from_manifest_and_own_recordings(tmp_path):
    public = tmp_path / "public" / "set1"
    public.mkdir(parents=True)
    row = {"id": "a", "audio": "audio/a.wav", "lang": "ja", "text": "テスト", "source": "s"}
    (public / "manifest.jsonl").write_text(json.dumps(row, ensure_ascii=False) + "\n", encoding="utf-8")
    own = tmp_path / "own" / "zh"
    own.mkdir(parents=True)
    (own / "meeting1.wav").write_bytes(b"")
    (own / "meeting1.txt").write_text("大家好\n", encoding="utf-8")
    (own / "no_transcript.wav").write_bytes(b"")
    clips = load_clips(tmp_path)
    assert [(c.id, c.lang, c.text) for c in clips] == [("a", "ja", "テスト"), ("own-zh-meeting1", "zh", "大家好")]
    assert clips[0].audio == public / "audio" / "a.wav"


def test_spread():
    assert spread(list(range(10)), 5) == [0, 2, 4, 6, 8]
    assert spread([1, 2], 5) == [1, 2]
    assert spread([1, 2, 3], 0) == [1, 2, 3]


def _asr(mode, lang, ref, hyp, detected, ms=500, **extra):
    return {"model": "org/m", "mode": mode, "lang": lang, "ref": ref, "hyp": hyp,
            "detected": detected, "detected_by_model": mode.startswith("auto"),
            "ms": ms, "seconds": 2.0, **extra}


def test_summarize_asr():
    rows = summarize_asr([
        _asr("forced", "zh", "我用 GPU", "我用 GPU", "zh"),
        _asr("forced", "zh", "好的", "好", "zh"),
        _asr("auto", "ja", "はい", "はい", "ja"),
        _asr("auto", "ja", "そう", "所", "zh", score=False),
    ])
    forced, auto = rows
    assert forced["model"] == "m" and forced["clips"] == 2
    assert forced["error %"] == "20.0"  # 1 edit / 5 tokens
    assert forced["EN terms kept %"] == "100.0"
    assert forced["language right %"] == "-"  # language was given, not detected
    assert forced["x realtime"] == 4.0
    assert auto["language right %"] == "50.0"
    assert auto["error %"] == "0.0"  # the unscored record is left out
    assert auto["EN terms kept %"] == "-"


def test_summarize_mt_and_table():
    recs = [
        {"model": "org/m", "mode": "glossary", "set": "meeting", "src": "zh", "tgt": "ja",
         "hyp": "勾配降下法を使う", "ref": None, "ms": 400, "tokens": 8, "want": ["勾配降下法", "GPU"]},
        {"model": "org/m", "mode": "glossary", "set": "meeting", "src": "zh", "tgt": "ja",
         "hyp": "はい", "ref": None, "ms": 600, "tokens": 2, "want": []},
    ]
    (row,) = summarize_mt(recs, chrf=lambda hyps, refs: 0.0)
    assert row["chrF"] == "-" and row["glossary followed %"] == "50.0"
    assert row["ms p50"] == 400 and row["tokens/s"] == 10
    table = markdown_table([row])
    assert table.splitlines()[0].startswith("| model | mode | set | direction")
    assert len(table.splitlines()) == 3


def test_speech_onset_skips_leading_silence_and_noise():
    rng = np.random.default_rng(0)
    speech = rng.normal(0, 0.2, 16000).astype(np.float32)
    for noise_level in (0.001, 0.05):  # quiet room, noisy room
        noise = rng.normal(0, noise_level, 8000).astype(np.float32)  # 0.5 s
        assert speech_onset(np.concatenate([noise, speech])) == 8000 - 1600
    assert speech_onset(np.zeros(16000, dtype=np.float32)) == 0
    assert speech_onset(np.zeros(10, dtype=np.float32)) == 0
