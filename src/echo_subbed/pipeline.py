"""One sentence of audio in, subtitle events out: ASR -> translation."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Callable

import numpy as np

from .glossary import Glossary
from .textnorm import number_spans, to_traditional, tokens

log = logging.getLogger("echo_subbed")

PAIR = ("zh", "ja")
OTHER = {"zh": "ja", "ja": "zh"}
MODES = ("auto", *PAIR)  # auto = the model decides per sentence; zh/ja = locked
SAMPLE_RATE = 16000
# What the recogniser writes when it hears a cough or room noise.
FILLERS = {"嗯", "啊", "哦", "呃", "唔", "欸", "あ", "え", "ん", "うん", "ええ"}


def is_noise(text: str, lang: str) -> bool:
    toks = tokens(text, lang)
    return not toks or "".join(toks) in FILLERS


class Interpreter:
    def __init__(self, asr, mt, glossary: Glossary | None = None, mode: str = "auto",
                 timing_log: Path | None = None):
        self.asr, self.mt = asr, mt
        self.glossary = glossary or Glossary()
        self.mode = mode
        self.timing_log = timing_log
        self._next_id = 1

    def handle(self, audio: np.ndarray, emit: Callable[[dict], None], waited_ms: float = 0.0,
               mode: str | None = None, channel: str = "mic") -> None:
        """Recognise and translate one sentence, emitting 'source' then 'translation'.

        waited_ms: how long the sentence sat in the queue after it closed.
        mode: "auto", "zh" or "ja" for this sentence (defaults to self.mode).
        channel: which audio channel it came from ("mic" or "app").
        """
        mode = mode or self.mode  # read once: a key press mid-sentence applies to the next one
        if mode == "auto":
            res = self.asr.transcribe(audio, pair=PAIR, hotwords=self.glossary.hotwords() or None)
        else:
            res = self.asr.transcribe(audio, lang=mode, hotwords=self.glossary.hotwords(mode) or None)
        lang = res.lang if res.lang in PAIR else PAIR[0]
        if is_noise(res.text, lang):
            return
        text = to_traditional(res.text) if lang == "zh" else res.text
        sid, self._next_id = self._next_id, self._next_id + 1
        emit({
            "type": "source", "id": sid, "lang": lang, "text": text, "channel": channel,
            "parts": number_spans(text), "auto": mode == "auto",
            "confidence": res.confidence, "asr_ms": round(res.ms),
        })
        out = self.mt.translate(text, lang, OTHER[lang], self.glossary)
        total = waited_ms + res.ms + out.ms
        emit({
            "type": "translation", "id": sid, "lang": OTHER[lang], "text": out.text,
            "parts": number_spans(out.text), "mt_ms": round(out.ms), "total_ms": round(total),
        })
        seconds = len(audio) / SAMPLE_RATE
        log.info("#%d %s %s %.1fs audio | wait %d ms | asr %d ms | mt %d ms | total %d ms",
                 sid, channel, lang, seconds, waited_ms, res.ms, out.ms, total)
        if self.timing_log:
            row = {"t": round(time.time(), 2), "id": sid, "channel": channel, "lang": lang, "mode": mode,
                   "audio_s": round(seconds, 2), "wait_ms": round(waited_ms),
                   "asr_ms": round(res.ms), "mt_ms": round(out.ms), "total_ms": round(total)}
            with self.timing_log.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
