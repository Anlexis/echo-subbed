"""Turn per-clip bake-off records into summary tables (no models needed)."""

from __future__ import annotations

from collections import defaultdict

from .textnorm import error_rate, percentile, term_recall


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}"


def summarize_asr(records: list[dict]) -> list[dict]:
    """One row per (model, mode, language).

    Record keys: model, mode, lang (true language), ref, hyp, detected, ms, seconds.
    Records with score=False count for language detection and speed only.
    """
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in records:
        groups[(r["model"], r["mode"], r["lang"])].append(r)
    rows = []
    for (model, mode, lang), rs in groups.items():
        scored = [(r["ref"], r["hyp"]) for r in rs if r.get("score", True)]
        auto = [r for r in rs if r.get("detected_by_model")]
        ms = [r["ms"] for r in rs]
        rows.append(
            {
                "model": model.split("/")[-1],
                "mode": mode,
                "lang": lang,
                "clips": len(rs),
                "error %": _pct(error_rate(scored, lang)) if scored else "-",
                "EN terms kept %": _pct(term_recall(scored, lang)) if scored and lang == "zh" else "-",
                "language right %": _pct(sum(r["detected"] == lang for r in auto) / len(auto)) if auto else "-",
                "ms p50": round(percentile(ms, 50)),
                "ms p95": round(percentile(ms, 95)),
                "x realtime": round(sum(r["seconds"] for r in rs) / (sum(ms) / 1000), 1),
            }
        )
    return rows


def summarize_mt(records: list[dict], chrf) -> list[dict]:
    """One row per (model, mode, dataset, direction).

    Record keys: model, mode, set, src, tgt, hyp, ref (may be None), ms, tokens,
    want (glossary target forms expected in the output, may be empty).
    chrf(hyps, refs) -> float, passed in so tests need no sacrebleu model.
    """
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for r in records:
        groups[(r["model"], r["mode"], r["set"], f'{r["src"]}->{r["tgt"]}')].append(r)
    rows = []
    for (model, mode, name, direction), rs in groups.items():
        with_ref = [r for r in rs if r.get("ref")]
        want = [(w, r["hyp"]) for r in rs for w in r.get("want") or []]
        ms = [r["ms"] for r in rs]
        rows.append(
            {
                "model": model.split("/")[-1],
                "mode": mode,
                "set": name,
                "direction": direction,
                "sentences": len(rs),
                "chrF": f"{chrf([r['hyp'] for r in with_ref], [r['ref'] for r in with_ref]):.1f}" if with_ref else "-",
                "glossary followed %": _pct(sum(w.lower() in h.lower() for w, h in want) / len(want)) if want else "-",
                "ms p50": round(percentile(ms, 50)),
                "ms p95": round(percentile(ms, 95)),
                "tokens/s": round(sum(r["tokens"] for r in rs) / (sum(ms) / 1000)),
            }
        )
    return rows


def markdown_table(rows: list[dict]) -> str:
    if not rows:
        return "(no rows)"
    cols = list(rows[0])
    lines = ["| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    lines += ["| " + " | ".join(str(r[c]) for c in cols) + " |" for r in rows]
    return "\n".join(lines)
