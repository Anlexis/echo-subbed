"""Score speech recognition models on the clips in samples/.

For every model it measures, per language:
  forced           language given up front (the best case)
  forced+hotwords  same, with glossary terms passed as hotwords
  auto             the model picks the language from everything it knows
  auto-pair        the model picks between Chinese and Japanese only
  auto-pair 2s     auto-pair on just the first 2 seconds of speech (short-utterance
                   stress test for language detection; text is not scored)

Usage: uv run scripts/bakeoff_asr.py [--models ...] [--n 40] [--samples samples]
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import mlx.core as mx

from echo_subbed.asr import SAMPLE_RATE, QwenAsr, load_audio, speech_onset
from echo_subbed.bakeoff import markdown_table, summarize_asr
from echo_subbed.glossary import Glossary
from echo_subbed.samples import load_clips, spread
from echo_subbed.textnorm import to_traditional

DEFAULT_MODELS = ["mlx-community/Qwen3-ASR-1.7B-8bit", "mlx-community/Qwen3-ASR-0.6B-8bit"]
PAIR = ("zh", "ja")
CROP_S = 2.0
CROP_MODE = f"auto-pair {CROP_S:g}s"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    ap.add_argument("--n", type=int, default=40, help="clips per language (0 = all)")
    ap.add_argument("--samples", type=Path, default=Path("samples"))
    ap.add_argument("--glossary", type=Path, default=Path("glossary.yaml"))
    ap.add_argument("--out", type=Path, default=Path("results"))
    args = ap.parse_args()

    clips = load_clips(args.samples)
    clips = [c for lang in PAIR for c in spread([c for c in clips if c.lang == lang], args.n)]
    if not clips:
        raise SystemExit(f"No clips under {args.samples}/. Run scripts/fetch_samples.py first.")
    audio = {c.id: load_audio(c.audio) for c in clips}
    glossary = Glossary.load(args.glossary) if args.glossary.exists() else Glossary()
    print(f"{len(clips)} clips, {len(glossary.terms)} glossary terms")

    records, notes = [], []
    for model_id in args.models:
        mx.reset_peak_memory()
        asr = QwenAsr(model_id)
        asr.transcribe(audio[clips[0].id], lang=clips[0].lang)  # warm-up, not timed
        hot = lambda c: glossary.hotwords(c.lang)
        modes = {
            "forced": lambda c, a: asr.transcribe(a, lang=c.lang),
            "forced+hotwords": lambda c, a: asr.transcribe(a, lang=c.lang, hotwords=hot(c)),
            "auto": lambda c, a: asr.transcribe(a),
            "auto-pair": lambda c, a: asr.transcribe(a, pair=PAIR),
            CROP_MODE: lambda c, a: asr.transcribe(a, pair=PAIR),
        }
        for mode, run in modes.items():
            for clip in clips:
                wav = audio[clip.id]
                if mode == CROP_MODE:  # the first 2 s of speech, as VAD would deliver it
                    start = speech_onset(wav)
                    wav = wav[start : start + int(CROP_S * SAMPLE_RATE)]
                res = run(clip, wav)
                hyp = to_traditional(res.text) if res.lang == "zh" else res.text
                records.append(
                    {
                        "model": model_id,
                        "mode": mode,
                        "id": clip.id,
                        "lang": clip.lang,
                        "ref": clip.text,
                        "hyp": hyp,
                        "detected": res.lang,
                        "detected_by_model": mode.startswith("auto"),
                        "confidence": res.confidence,
                        "score": mode != CROP_MODE,
                        "ms": round(res.ms, 1),
                        "seconds": round(len(wav) / SAMPLE_RATE, 2),
                    }
                )
            print(f"  {model_id}  {mode}: done")
        notes.append(
            f"- {model_id}: load {asr.load_s:.1f} s, peak memory {mx.get_peak_memory() / 1e9:.2f} GB"
        )
        del asr
        mx.clear_cache()

    args.out.mkdir(exist_ok=True)
    with (args.out / "asr_details.jsonl").open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    report = "# ASR bake-off\n\n" + markdown_table(summarize_asr(records)) + "\n\n" + "\n".join(notes) + "\n"
    (args.out / "asr_summary.md").write_text(report, encoding="utf-8")
    print("\n" + report)


if __name__ == "__main__":
    main()
