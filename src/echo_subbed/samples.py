"""Test clips: public sets with a manifest.jsonl, plus your own recordings.

Own recordings go in samples/own/zh/ or samples/own/ja/ as an audio file with a
same-named .txt transcript (meeting1.wav + meeting1.txt).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

AUDIO_EXT = {".wav", ".flac", ".mp3", ".m4a", ".ogg"}


@dataclass(frozen=True)
class Clip:
    id: str
    audio: Path
    lang: str  # "zh" or "ja"
    text: str  # reference transcript
    source: str


def load_clips(root: str | Path = "samples") -> list[Clip]:
    root = Path(root)
    clips: list[Clip] = []
    for manifest in sorted(root.rglob("manifest.jsonl")):
        for line in manifest.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            clips.append(
                Clip(
                    id=row["id"],
                    audio=manifest.parent / row["audio"],
                    lang=row["lang"],
                    text=row["text"],
                    source=row.get("source", manifest.parent.name),
                )
            )
    for lang in ("zh", "ja"):
        for audio in sorted((root / "own" / lang).glob("*")):
            transcript = audio.with_suffix(".txt")
            if audio.suffix.lower() in AUDIO_EXT and transcript.exists():
                clips.append(
                    Clip(
                        id=f"own-{lang}-{audio.stem}",
                        audio=audio,
                        lang=lang,
                        text=transcript.read_text(encoding="utf-8").strip(),
                        source="own",
                    )
                )
    return clips


def load_jsonl(path: str | Path) -> list[dict]:
    lines = Path(path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def spread(items: list, n: int) -> list:
    """n items evenly spaced across the list (all of them if n >= len)."""
    if n <= 0 or n >= len(items):
        return list(items)
    step = len(items) / n
    return [items[int(i * step)] for i in range(n)]
