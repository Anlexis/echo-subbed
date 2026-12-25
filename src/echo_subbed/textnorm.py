"""Text normalisation and scoring helpers (no audio or models needed)."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

from rapidfuzz.distance import Levenshtein

from .languages import spoken

# One token per CJK character (Han, kana), one token per Latin/digit run.
_TOKEN = re.compile(
    r"[a-z0-9\u00c0-\u024f]+(?:'[a-z]+)?"  # a Latin word, accents included
    r"|[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uac00-\ud7a3々〆ー]"  # one CJK or Hangul character
)
_LATIN = re.compile(r"[a-z\u00c0-\u024f]")


@lru_cache(maxsize=None)
def _converter(config: str):
    from opencc import OpenCC

    return OpenCC(config)


def to_traditional(text: str, phrases: bool = False) -> str:
    """Simplified -> Traditional (Taiwan).

    phrases=False (s2tw) changes characters only, so a transcript stays faithful
    to what was said. phrases=True (s2twp) also swaps Mainland wording for Taiwan
    wording (软件 -> 軟體); use it for translations, not transcripts.
    """
    return _converter("s2twp" if phrases else "s2tw").convert(text)


def to_simplified(text: str) -> str:
    return _converter("t2s").convert(text)


def to_script(text: str, lang: str, phrases: bool = False) -> str:
    """Write Chinese in the script of `lang`: Traditional for zh, Simplified for zhs.

    Text in any other language is returned unchanged.
    """
    if lang == "zh":
        return to_traditional(text, phrases)
    if spoken(lang) == "zh":
        return to_simplified(text)
    return text


def tokens(text: str, lang: str) -> list[str]:
    """Scoring tokens: punctuation and spacing dropped, case and width folded.

    Chinese is folded to Simplified first. Simplified -> Traditional is one-to-many
    (干 -> 乾/幹), so scoring in Simplified keeps script conversion mistakes out of
    the recognition error rate.
    """
    text = unicodedata.normalize("NFKC", text).lower()
    if spoken(lang) == "zh":
        text = to_simplified(text)
    return _TOKEN.findall(text)


def edit_counts(ref: str, hyp: str, lang: str) -> tuple[int, int]:
    """(edit distance, reference length) in scoring tokens."""
    r, h = tokens(ref, lang), tokens(hyp, lang)
    return Levenshtein.distance(r, h), len(r)


def error_rate(pairs: list[tuple[str, str]], lang: str) -> float:
    """Mixed error rate over (reference, hypothesis) pairs, micro-averaged.

    Character errors for CJK plus word errors for English terms; equals CER on
    text with no Latin words.
    """
    edits = total = 0
    for ref, hyp in pairs:
        e, n = edit_counts(ref, hyp, lang)
        edits += e
        total += n
    return edits / total if total else 0.0


def latin_terms(text: str, lang: str = "zh") -> list[str]:
    return [t for t in tokens(text, lang) if _LATIN.search(t)]


def term_recall(pairs: list[tuple[str, str]], lang: str = "zh") -> float | None:
    """Share of English words in the references that also appear in the output."""
    hit = total = 0
    for ref, hyp in pairs:
        want = Counter(latin_terms(ref, lang))
        got = Counter(latin_terms(hyp, lang))
        total += sum(want.values())
        hit += sum(min(n, got[t]) for t, n in want.items())
    return hit / total if total else None


def percentile(values: list[float], q: float) -> float:
    """Nearest-rank percentile, q in [0, 100]."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, -(-len(ordered) * q // 100))  # ceil
    return ordered[int(rank) - 1]


_CJK = r"぀-ヿ㐀-䶿一-鿿豈-﫿"
_CJK_GAP = re.compile(rf"(?<=[{_CJK}])\s+|\s+(?=[{_CJK}])")


def despace_cjk(text: str) -> str:
    """'我 們 用 gradient descent' -> '我們用gradient descent'."""
    return _CJK_GAP.sub("", text).strip()


_NUMBER = re.compile(
    r"[0-9０-９]+(?:[,，.．:：/][0-9０-９]+)*(?:\s?(?:[%％]|[萬万億亿兆千百]+))?"
    r"|[零〇一二三四五六七八九十百千萬万億亿兆兩两]{2,}"
)


def number_spans(text: str) -> list[tuple[str, bool]]:
    """Split text into (piece, is_number) so the UI can highlight numbers.

    Digits always count; kanji numerals count in runs of two or more (so 一定
    stays plain while 三百萬 lights up).
    """
    spans, pos = [], 0
    for m in _NUMBER.finditer(text):
        if m.start() > pos:
            spans.append((text[pos : m.start()], False))
        spans.append((m.group(), True))
        pos = m.end()
    if pos < len(text):
        spans.append((text[pos:], False))
    return spans


@lru_cache(maxsize=None)
def _jp_to_trad() -> dict[int, str]:
    """Japanese-only character forms -> Traditional (辺 -> 邊, 斎 -> 齋, 沢 -> 澤).

    Built from OpenCC's Japanese variants table, keeping only characters that
    Traditional Chinese does not use itself (not in Big5), so valid Chinese
    characters such as 欠, 台 and 才 are never touched.
    """
    import opencc

    def big5(ch: str) -> bool:
        try:
            ch.encode("big5")
            return True
        except UnicodeEncodeError:
            return False

    table: dict[int, str] = {}
    path = Path(opencc.__file__).parent / "dictionary" / "JPVariants.txt"
    for line in path.read_text(encoding="utf-8").splitlines():
        trad, _, rest = line.partition("\t")
        jp = rest.split(" ")[0]
        if len(trad) == 1 and len(jp) == 1 and trad != jp and big5(trad) and not big5(jp):
            table.setdefault(ord(jp), trad)
    return table


def jp_to_traditional(text: str) -> str:
    """Rewrite Japanese-form kanji as Traditional Chinese: 渡辺 -> 渡邊."""
    return text.translate(_jp_to_trad())
