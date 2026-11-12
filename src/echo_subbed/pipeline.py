"""One sentence of audio in, subtitle events out: ASR -> translation.

A speaker who pauses mid-thought gets cut by the pause detector. To repair that,
a sentence that starts soon after the previous one on the same channel, in the
same language, is joined to it: the line is re-translated and replaced in place.
"""

from __future__ import annotations

import json
import re
import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np

from .glossary import Glossary, GlossaryFile
from .languages import DEFAULT_PAIR, LANGUAGES, member, other, spoken
from .textnorm import jp_to_traditional, number_spans, to_script, to_simplified, tokens

log = logging.getLogger("echo_subbed")

PAIR = DEFAULT_PAIR  # the default; an Interpreter can be given any pair
MODES = ("auto", *PAIR)  # auto = the model decides per sentence; a code = locked to it
SAMPLE_RATE = 16000
# What the recogniser writes when it hears a cough or room noise.
FILLERS = {"嗯", "啊", "哦", "呃", "唔", "欸", "あ", "え", "ん", "うん", "ええ",
           "uh", "um", "hm", "hmm", "mm", "oh", "ah", "eh", "음", "어", "아"}
# Measured on 80 clips: real speech scored 0.73 or more even when cut to 1 s, while
# noise transcribed as a stray character ("你。", "是。") mostly scored below that.
BLIP_CERTAINTY = 0.72


def is_noise(text: str, lang: str) -> bool:
    toks = tokens(text, lang)
    return not toks or "".join(toks) in FILLERS


def is_prompt_echo(text: str, hotwords: list[str] | None) -> bool:
    """True when the "transcript" is just the terms list read back.

    Given a terms list and a sound that is not speech (room noise, a click,
    silence), the recogniser writes out the list itself. Real speech does not
    come back as nothing but listed terms separated by commas.
    """
    if not hotwords:
        return False
    fold = lambda t: to_simplified(t).lower().strip()
    known = {fold(h) for h in hotwords}
    pieces = [fold(p) for p in re.split(r"[,，、。.!?！？\n]+", text) if p.strip()]
    if not pieces or any(p not in known for p in pieces):
        return False
    return len(pieces) >= 2 or len(known) == 1


def is_unsure_blip(text: str, lang: str, certainty: float | None) -> bool:
    """A one- or two-character "word" the recogniser was not sure of: noise, not a reply."""
    return certainty is not None and certainty < BLIP_CERTAINTY and len(tokens(text, lang)) <= 2


def join_pieces(first: str, second: str, lang: str) -> str:
    """Join two pieces of one utterance.

    The recogniser ends almost every piece with a full stop, even a fragment, so
    the stop between joined pieces becomes a comma. Question and exclamation
    marks are kept.
    """
    first, second = first.rstrip(), second.lstrip()
    if first.endswith(("。", ".")):
        first = first[:-1] + LANGUAGES[lang].comma
    elif first and first[-1].isascii() and second[:1].isascii():
        first += " "
    return first + second


@dataclass
class _Line:
    """The most recent subtitle line on a channel, which a continuation may extend."""
    id: int
    lang: str
    mode: str
    text: str
    audio_s: float
    end_s: float
    pieces: int = 1


class Interpreter:
    def __init__(self, asr, mt, glossary: Glossary | GlossaryFile | None = None, mode: str = "auto",
                 timing_log: Path | None = None, merge_gap_s: float = 2.0, max_merged_s: float = 16.0,
                 pair: tuple[str, str] = DEFAULT_PAIR):
        self.asr, self.mt = asr, mt
        self._glossary = glossary or Glossary()
        self.mode = mode
        self.pair = pair  # the two languages of this meeting
        self.timing_log = timing_log
        self.merge_gap_s = merge_gap_s  # resume within this long = same utterance (0 = never join)
        self.max_merged_s = max_merged_s  # a joined line never grows past this much audio
        self._next_id = 1
        self._open: dict[str, _Line] = {}

    def reset(self) -> None:
        """Forget the open lines, so the next sentence starts a new one. Needed
        whenever the channels' clocks restart (pause, a change of languages)."""
        self._open.clear()

    @property
    def glossary(self) -> Glossary:
        """The terms in force now (a GlossaryFile is re-read when it changes)."""
        g = self._glossary
        return g.current() if isinstance(g, GlossaryFile) else g

    def handle(self, audio: np.ndarray, emit: Callable[[dict], None], waited_ms: float = 0.0,
               mode: str | None = None, channel: str = "mic",
               span: tuple[float, float] | None = None) -> None:
        """Recognise and translate one sentence, emitting 'source' then 'translation'.

        waited_ms: how long the sentence sat in the queue after it closed.
        mode: "auto" or one of the pair's languages, for this sentence (defaults to self.mode).
        channel: which audio channel it came from ("mic" or "app").
        span: (speech start, speech end) in seconds on the channel's clock. With
            it, a sentence that follows the previous one closely extends that line
            (same id, "revised": True) instead of starting a new one.
        """
        mode = mode or self.mode  # read once: a key press mid-sentence applies to the next one
        glossary = self.glossary
        pair = self.pair
        if mode != "auto":  # a lock left over from another pair means "detect"
            mode = member(pair, mode) or "auto"
        hotwords = (glossary.hotwords(pair=pair) if mode == "auto" else glossary.hotwords(mode)) or None
        if mode == "auto":
            res = self.asr.transcribe(audio, pair=pair, hotwords=hotwords)
        else:
            res = self.asr.transcribe(audio, lang=mode, hotwords=hotwords)
        lang = member(pair, res.lang) or pair[0]  # the recogniser says "zh" for either Chinese script
        target = other(pair, lang)
        certainty = getattr(res, "certainty", None)
        if is_noise(res.text, lang) or is_prompt_echo(res.text, hotwords) or is_unsure_blip(res.text, lang, certainty):
            log.info("dropped as noise (%s): %r", channel, res.text[:60])
            return
        text = to_script(res.text, lang)  # the recogniser writes Simplified; show the reader's script
        text = glossary.correct(text, lang)  # e.g. whichever さいとう it wrote -> the listed spelling
        seconds = len(audio) / SAMPLE_RATE

        prev = self._open.get(channel)
        joined = bool(
            prev and span and self.merge_gap_s > 0
            and span[0] - prev.end_s <= self.merge_gap_s
            and prev.lang == lang and prev.mode == mode
            and prev.audio_s + seconds <= self.max_merged_s
        )
        if joined:
            line = prev
            line.text = join_pieces(line.text, text, lang)
            line.audio_s += seconds
            line.end_s = span[1]
            line.pieces += 1
        else:
            line = _Line(self._next_id, lang, mode, text, seconds, span[1] if span else 0.0)
            self._next_id += 1
            self._open[channel] = line

        emit({
            "type": "source", "id": line.id, "lang": lang, "text": line.text, "channel": channel,
            "parts": number_spans(line.text), "auto": mode == "auto", "revised": joined,
            "confidence": res.confidence, "asr_ms": round(res.ms),
        })
        out = self.mt.translate(line.text, lang, target, glossary)
        shown = out.text
        if spoken(target) == "zh":
            shown = jp_to_traditional(shown)  # names copied over in Japanese form: 渡辺 -> 渡邊
            if target != "zh":
                shown = to_script(shown, target)
        shown = glossary.correct(shown, target)
        total = waited_ms + res.ms + out.ms
        emit({
            "type": "translation", "id": line.id, "lang": target, "text": shown,
            "parts": number_spans(shown), "revised": joined,
            "mt_ms": round(out.ms), "total_ms": round(total),
        })
        log.info("#%d%s %s %s %.1fs audio | wait %d ms | asr %d ms | mt %d ms | total %d ms",
                 line.id, f" (+{line.pieces - 1})" if joined else "", channel, lang, seconds,
                 waited_ms, res.ms, out.ms, total)
        if self.timing_log:
            row = {"t": round(time.time(), 2), "id": line.id, "channel": channel, "lang": lang, "mode": mode,
                   "joined": joined, "audio_s": round(seconds, 2), "wait_ms": round(waited_ms),
                   "asr_ms": round(res.ms), "mt_ms": round(out.ms), "total_ms": round(total)}
            with self.timing_log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
