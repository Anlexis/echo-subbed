"""Several audio channels (microphone, meeting app), each cut into sentences.

Pure logic over per-frame speech probabilities, so it is testable without audio.
"""

from __future__ import annotations

import numpy as np

from .segmenter import Segmenter


class Router:
    """One Segmenter per channel, plus an optional echo gate.

    Echo gate (listener, source): without headphones the microphone also hears
    the meeting app through the speakers. A sentence on the listener channel is
    dropped when the source channel was speaking for most of it.
    """

    def __init__(self, channels: list[str], echo_gate: tuple[str, str] | None = None,
                 gate_ratio: float = 0.5, **segmenter_args):
        self.segs = {ch: Segmenter(**segmenter_args) for ch in channels}
        self.echo_gate = echo_gate if echo_gate and set(echo_gate) <= set(channels) else None
        self.gate_ratio = gate_ratio
        self._overlap = 0  # source-channel speech frames during the listener's current sentence
        self.dropped = 0

    @property
    def speaking(self) -> bool:
        return any(s.in_speech for s in self.segs.values())

    def push(self, channel: str, frame: np.ndarray, prob: float) -> list[np.ndarray]:
        """Returns completed sentences; self.spans holds their (start, end) times."""
        seg = self.segs[channel]
        self.spans: list[tuple[float, float]] = []
        gated = self.echo_gate and channel == self.echo_gate[0]
        if self.echo_gate and channel == self.echo_gate[1]:
            if prob >= seg.threshold and self.segs[self.echo_gate[0]].in_speech:
                self._overlap += 1
        sentences = seg.push(frame, prob)
        if not gated:
            self.spans = list(seg.spans)
            return sentences
        kept = []
        for sentence, span in zip(sentences, seg.spans):
            if self._overlap / (len(sentence) / len(frame)) > self.gate_ratio:
                self.dropped += 1
            else:
                kept.append(sentence)
                self.spans.append(span)
            self._overlap = 0
        if not seg.in_speech:
            self._overlap = 0
        return kept

    def flush(self) -> list[tuple[str, np.ndarray, tuple[float, float]]]:
        out = []
        for ch, seg in self.segs.items():
            sentences = seg.flush()
            out += [(ch, s, span) for s, span in zip(sentences, seg.spans)]
        return out
