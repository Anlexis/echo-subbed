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
        seg = self.segs[channel]
        if not self.echo_gate:
            return seg.push(frame, prob)
        listener, source = self.echo_gate
        if channel == source:
            if prob >= seg.threshold and self.segs[listener].in_speech:
                self._overlap += 1
            return seg.push(frame, prob)
        if channel != listener:
            return seg.push(frame, prob)
        sentences = seg.push(frame, prob)
        kept = []
        for sentence in sentences:
            frames = len(sentence) / len(frame)
            if self._overlap / frames > self.gate_ratio:
                self.dropped += 1
            else:
                kept.append(sentence)
            self._overlap = 0
        if not seg.in_speech:
            self._overlap = 0
        return kept

    def flush(self) -> list[tuple[str, np.ndarray]]:
        return [(ch, s) for ch, seg in self.segs.items() for s in seg.flush()]
