"""The meeting so far, as a file to download. Kept in memory only."""

from __future__ import annotations

import csv
import io
import time

from .languages import LANGUAGES

LANGUAGE = {code: lang.native for code, lang in LANGUAGES.items()}


class Transcript:
    """One entry per subtitle line; a revised line replaces its earlier text."""

    def __init__(self, clock=time.time):
        self._clock = clock
        self.lines: dict[int, dict] = {}

    def remember(self, event: dict) -> None:
        if event["type"] == "source":
            line = self.lines.setdefault(event["id"], {"time": self._clock(), "translation": ""})
            line.update(channel=event.get("channel", "mic"), lang=event.get("lang", ""), source=event["text"])
        elif event["type"] == "translation" and event["id"] in self.lines:
            self.lines[event["id"]]["translation"] = event["text"]

    def clear(self) -> None:
        self.lines.clear()

    def rows(self, labels: dict[str, str] | None = None) -> list[list[str]]:
        labels = labels or {}
        return [
            [time.strftime("%H:%M:%S", time.localtime(l["time"])), labels.get(l["channel"], l["channel"]),
             LANGUAGE.get(l["lang"], l["lang"]), l["source"], l["translation"]]
            for l in self.lines.values()
        ]

    def as_markdown(self, labels: dict[str, str] | None = None) -> str:
        started = min((l["time"] for l in self.lines.values()), default=self._clock())
        cell = lambda text: str(text).replace("|", "\\|").replace("\n", " ")
        out = [f"# Echo-subbed transcript, {time.strftime('%Y-%m-%d %H:%M', time.localtime(started))}", "",
               "| Time | Source | Language | Original | Translation |", "| --- | --- | --- | --- | --- |"]
        out += ["| " + " | ".join(cell(c) for c in row) + " |" for row in self.rows(labels)]
        return "\n".join(out) + "\n"

    def as_csv(self, labels: dict[str, str] | None = None) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(["Time", "Source", "Language", "Original", "Translation"])
        writer.writerows(self.rows(labels))
        return "\ufeff" + buf.getvalue()  # the BOM makes Excel read it as UTF-8
