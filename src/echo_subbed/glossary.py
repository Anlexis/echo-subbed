"""glossary.yaml: terms kept in English or mapped between the two languages."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass(frozen=True)
class Term:
    term: str  # canonical form, usually English
    zh: str  # how the Taiwan side says/writes it (defaults to term)
    ja: str  # how to render it in Japanese (defaults to term)
    aliases: tuple[str, ...] = ()

    def form(self, lang: str) -> str:
        return self.zh if lang == "zh" else self.ja


@dataclass
class Glossary:
    terms: list[Term] = field(default_factory=list)

    @classmethod
    def load(cls, path: str | Path) -> "Glossary":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        terms = []
        for raw in data.get("terms") or []:
            if isinstance(raw, str):
                raw = {"term": raw}
            term = str(raw["term"]).strip()
            terms.append(
                Term(
                    term=term,
                    zh=str(raw.get("zh") or term).strip(),
                    ja=str(raw.get("ja") or term).strip(),
                    aliases=tuple(str(a).strip() for a in raw.get("aliases") or ()),
                )
            )
        return cls(terms)

    def hotwords(self, lang: str | None = None) -> list[str]:
        """Terms to bias ASR toward. lang=None returns both languages' forms."""
        seen: dict[str, None] = {}
        for t in self.terms:
            forms = [t.term, *t.aliases]
            forms += [t.zh, t.ja] if lang is None else [t.form(lang)]
            for f in forms:
                seen.setdefault(f)
        return list(seen)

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
