"""glossary.yaml: the terms and names the tool must get right.

Each entry says how a term is written in each language and, optionally, what it
gets mistaken for ("sounds_like"). That drives three things:
  - recognition is nudged toward the right spelling (hotwords),
  - whatever variant the recogniser writes is corrected to the right spelling,
  - translation is told how to render the term.
The file is re-read when it changes, so edits apply without a restart.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from rapidfuzz.distance import Levenshtein

from .languages import DEFAULT_PAIR, LANGUAGES, spoken
from .textnorm import to_script

KANA_MIN = 5  # shorter katakana words are too easy to confuse
KANA_SIMILARITY = 0.8  # e.g. one or two characters off in a 10-character name
_KATAKANA = re.compile(r"[ァ-ヴー・]+")
_KATAKANA_RUN = re.compile(rf"[ァ-ヴー・]{{{KANA_MIN},}}")


@dataclass(frozen=True)
class Term:
    term: str  # canonical form, usually English; defaults to the zh or ja form
    zh: str  # how it is written in Chinese (defaults to term)
    ja: str  # how it is written in Japanese (defaults to term)
    aliases: tuple[str, ...] = ()  # sounds-like variants, any language
    forms: dict = field(default_factory=dict)  # spellings in other languages: {"ko": "..."}

    def form(self, lang: str) -> str:
        if lang == "zh":
            return self.zh
        if lang == "ja":
            return self.ja
        if lang in self.forms:
            return self.forms[lang]
        if spoken(lang) == "zh":  # Simplified, unless the entry spells it out: the zh form converted
            return to_script(self.zh, lang)
        return self.term

    def all_forms(self) -> set[str]:
        chinese = {self.form(code) for code in LANGUAGES if spoken(code) == "zh"}
        return {self.term, self.zh, self.ja, *self.forms.values(), *chinese}


def _pattern(variant: str) -> str:
    """English must match as a whole word (RL is not in 'world'); CJK anywhere."""
    if variant.isascii():
        return rf"(?<![A-Za-z0-9]){re.escape(variant)}(?![A-Za-z0-9])"
    return re.escape(variant)


@dataclass
class Glossary:
    terms: list[Term] = field(default_factory=list)
    _fixers: dict = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def load(cls, path: str | Path) -> "Glossary":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        terms = []
        for raw in data.get("terms") or []:
            if isinstance(raw, str):
                raw = {"term": raw}
            extra = {code: str(raw[code]).strip() for code in LANGUAGES
                     if code not in ("zh", "ja") and str(raw.get(code) or "").strip()}
            term = str(raw.get("term") or raw.get("zh") or raw.get("ja") or next(iter(extra.values()), "")).strip()
            if not term:
                continue
            sounds = [*(raw.get("sounds_like") or ()), *(raw.get("aliases") or ())]
            terms.append(
                Term(
                    term=term,
                    zh=str(raw.get("zh") or term).strip(),
                    ja=str(raw.get("ja") or term).strip(),
                    aliases=tuple(str(a).strip() for a in sounds if str(a).strip()),
                    forms=extra,
                )
            )
        return cls(terms)

    def hotwords(self, lang: str | None = None, pair: tuple[str, str] = DEFAULT_PAIR) -> list[str]:
        """Correct spellings to bias ASR toward. lang=None covers both languages of the pair.

        Sounds-like variants are left out on purpose: they are the wrong spellings.
        """
        seen: dict[str, None] = {}
        for t in self.terms:
            forms = [t.form(code) for code in pair] if lang is None else [t.form(lang)]
            if t.term.isascii():
                forms.insert(0, t.term)  # English terms are said as-is in either language
            for f in forms:
                seen.setdefault(f)
        return list(seen)

    def correct(self, text: str, lang: str) -> str:
        """Rewrite every known variant of a term as its spelling in `lang`.

        Variants are the sounds-like list plus the other languages' spellings. A
        one-character variant is ignored: it would hit ordinary words.
        """
        if lang not in self._fixers:
            rules: dict[str, str] = {}
            for t in self.terms:  # correct spellings first: they are never rewritten,
                target = t.form(lang)  # and an English one also fixes capitalisation
                if len(target) > 1:
                    rules.setdefault(target, target)
            for t in self.terms:
                target = t.form(lang)
                variants = {*t.all_forms(), *t.aliases}
                if spoken(lang) == "zh":  # also catch a variant written in this language's script
                    variants |= {to_script(v, lang) for v in variants}
                for v in variants:
                    if len(v) > 1:
                        rules.setdefault(v, target)
            ordered = sorted(rules, key=len, reverse=True)  # longest first: 齋藤一郎 before 齋藤
            if ordered:
                regex = re.compile("|".join(f"(?P<g{i}>{_pattern(v)})" for i, v in enumerate(ordered)), re.IGNORECASE)
                self._fixers[lang] = (regex, [rules[v] for v in ordered])
            else:
                self._fixers[lang] = None
        fixer = self._fixers[lang]
        if not fixer:
            return text
        regex, targets = fixer
        text = regex.sub(lambda m: targets[int(m.lastgroup[1:])], text)
        return self._fix_katakana(text) if lang == "ja" else text

    def _fix_katakana(self, text: str) -> str:
        """Near-misses of a listed katakana reading: エージェンティックスパー -> Agentic Star.

        The recogniser spells foreign names in katakana a little differently each
        time, so a long katakana run that is almost a listed reading counts as it.
        """
        if "ja:kana" not in self._fixers:
            self._fixers["ja:kana"] = [
                (v.replace("・", ""), t.form("ja"))
                for t in self.terms for v in (t.form("ja"), *t.aliases)
                if len(v.replace("・", "")) >= KANA_MIN and _KATAKANA.fullmatch(v)
            ]
        readings = self._fixers["ja:kana"]
        if not readings:
            return text

        def fix(m: re.Match) -> str:
            run = m.group().replace("・", "")
            best = max(readings, key=lambda r: Levenshtein.normalized_similarity(run, r[0]))
            return best[1] if Levenshtein.normalized_similarity(run, best[0]) >= KANA_SIMILARITY else m.group()

        return _KATAKANA_RUN.sub(fix, text)

    def matches(self, text: str, src: str, tgt: str) -> list[tuple[str, str]]:
        """(source form, target form) for each glossary term found in text."""
        low = text.lower()
        out: dict[str, str] = {}
        for t in self.terms:
            for form in (t.form(src), t.term, *t.aliases):
                if _contains(low, form.lower()):
                    out.setdefault(form, t.form(tgt))
                    break
        return list(out.items())


def _contains(text: str, form: str) -> bool:
    """Substring match; English terms must be whole words (RL is not in 'world')."""
    if form.isascii():
        return re.search(rf"(?<![a-z0-9]){re.escape(form)}(?![a-z0-9])", text) is not None
    return form in text


class GlossaryFile:
    """A glossary that follows its file: edits apply to the next sentence."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._mtime: float | None = None
        self._glossary = Glossary()
        self.error: str | None = None

    def current(self) -> Glossary:
        try:
            mtime = self.path.stat().st_mtime
        except OSError:
            mtime = None
        if mtime != self._mtime:
            self._mtime = mtime
            try:
                self._glossary = Glossary.load(self.path) if mtime is not None else Glossary()
                self.error = None
            except Exception as exc:  # a half-saved or malformed file: keep the last good one
                self.error = f"{type(exc).__name__}: {exc}"
        return self._glossary
