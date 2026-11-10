"""Score translation models on text, both directions.

Test sets:
  ntrex    zh-TW <-> ja news sentences with reference translations (chrF score)
  meeting  spoken-style sentences from the speech clips' transcripts; no
           references, so it measures speed, glossary use, and fills the
           human rating sheet

Each set runs "plain" and with the glossary. Writes results/mt_summary.md,
results/mt_details.jsonl and results/mt_rating_sheet.csv (20 sentences to rate).

Usage: uv run scripts/bakeoff_mt.py [--models ...] [--n 50]
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import mlx.core as mx
from sacrebleu.metrics import CHRF

from echo_subbed.bakeoff import markdown_table, summarize_mt
from echo_subbed.glossary import Glossary
from echo_subbed.mt import HyMt
from echo_subbed.samples import load_clips, load_jsonl, spread
from echo_subbed.textnorm import despace_cjk

DEFAULT_MODELS = ["aidsoid/Hy-MT2-1.8B-MLX-4bit"]
OTHER = {"zh": "ja", "ja": "zh"}


def build_items(samples: Path, n: int) -> list[dict]:
    items = []
    pairs_file = samples / "public" / "mt-ntrex" / "pairs.jsonl"
    if pairs_file.exists():
        for p in spread(load_jsonl(pairs_file), n):
            for src in ("zh", "ja"):
                items.append({"set": "ntrex", "id": p["id"], "src": src, "tgt": OTHER[src], "text": p[src], "ref": p[OTHER[src]]})
    clips = load_clips(samples)
    for lang in ("zh", "ja"):
        for c in spread([c for c in clips if c.lang == lang], n):
            items.append({"set": "meeting", "id": c.id, "src": lang, "tgt": OTHER[lang], "text": despace_cjk(c.text), "ref": None})
    return items


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
    ap.add_argument("--n", type=int, default=50, help="sentences per set and direction")
    ap.add_argument("--samples", type=Path, default=Path("samples"))
    ap.add_argument("--glossary", type=Path, default=Path("glossary.yaml"))
    ap.add_argument("--out", type=Path, default=Path("results"))
    args = ap.parse_args()

    items = build_items(args.samples, args.n)
    if not items:
        raise SystemExit(f"No test sentences under {args.samples}/. Run scripts/fetch_samples.py first.")
    glossary = Glossary.load(args.glossary) if args.glossary.exists() else Glossary()
    print(f"{len(items)} sentences, {len(glossary.terms)} glossary terms")

    records, notes = [], []
    for model_id in args.models:
        mx.reset_peak_memory()
        mt = HyMt(model_id)
        mt.translate("今天天氣很好。", "zh", "ja")  # warm-up, not timed
        for mode in ("plain", "glossary"):
            for it in items:
                want = [t for _, t in glossary.matches(it["text"], it["src"], it["tgt"])]
                if mode == "glossary" and not want:
                    continue  # the glossary changes nothing for this sentence
                res = mt.translate(it["text"], it["src"], it["tgt"], glossary if mode == "glossary" else None)
                records.append({**it, "model": model_id, "mode": mode, "hyp": res.text, "want": want, "ms": round(res.ms, 1), "tokens": res.tokens})
            print(f"  {model_id}  {mode}: done")
        notes.append(f"- {model_id}: load {mt.load_s:.1f} s, peak memory {mx.get_peak_memory() / 1e9:.2f} GB")
        del mt
        mx.clear_cache()

    chrf = CHRF()
    args.out.mkdir(exist_ok=True)
    with (args.out / "mt_details.jsonl").open("w", encoding="utf-8") as f:
        for r in records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    rows = summarize_mt(records, lambda hyps, refs: chrf.corpus_score(hyps, [refs]).score)
    report = "# MT bake-off\n\n" + markdown_table(rows) + "\n\n" + "\n".join(notes) + "\n"
    (args.out / "mt_summary.md").write_text(report, encoding="utf-8")

    # Rating sheet: 10 meeting-style sentences per direction, glossary on where it applies.
    best = {}
    for r in records:
        if r["set"] == "meeting":
            best[(r["model"], r["id"])] = r  # "glossary" rows come later and win
    with (args.out / "mt_rating_sheet.csv").open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["model", "direction", "source", "translation", "score 1-5 (me)", "score 1-5 (supervisor)", "notes"])
        for model_id in args.models:
            for src in ("zh", "ja"):
                rs = [r for (m, _), r in best.items() if m == model_id and r["src"] == src]
                for r in spread(rs, 10):
                    w.writerow([model_id.split("/")[-1], f'{r["src"]}->{r["tgt"]}', r["text"], r["hyp"], "", "", ""])
    print("\n" + report)


if __name__ == "__main__":
    main()
