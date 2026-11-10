"""Cut a stream of audio frames into sentences using per-frame speech probability.

Pure state machine: no model, no audio hardware. A sentence closes after a short
pause; a long run without a pause is cut at its quietest recent point.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

import numpy as np

FRAME = 512  # samples per VAD frame at 16 kHz (32 ms)
SAMPLE_RATE = 16000


@dataclass
class Segmenter:
    threshold: float = 0.5  # speech probability that counts as speech
    end_silence_s: float = 0.5  # pause that closes a sentence
    max_s: float = 8.0  # force a cut when a sentence runs this long
    pre_roll_s: float = 0.3  # audio kept from before speech was detected
    min_speech_s: float = 0.25  # shorter bursts are dropped as noise
    keep_tail_s: float = 0.15  # trailing silence left on a closed sentence
    cut_window_s: float = 2.0  # how far back a forced cut may look for a quiet spot
    frame_s: float = FRAME / SAMPLE_RATE

    def __post_init__(self) -> None:
        self._pre: deque[np.ndarray] = deque(maxlen=max(1, round(self.pre_roll_s / self.frame_s)))
        self._frames: list[np.ndarray] = []
        self._probs: list[float] = []
        self._silence = 0  # consecutive non-speech frames at the end
        self.in_speech = False
        # Timing on this channel's own audio clock, counted in frames pushed.
        self._clock = 0
        self._base = 0  # clock index of self._frames[0]
        self._start = 0  # clock index where the current sentence's speech began
        self._last = 0  # clock index of its most recent speech frame
        self.spans: list[tuple[float, float]] = []  # (speech start, speech end) in seconds,
        # one per sentence returned by the latest push()/flush()

    @property
    def clock_s(self) -> float:
        return self._clock * self.frame_s

    @property
    def speech_start_s(self) -> float | None:
        """When the sentence in progress began, or None when idle."""
        return self._start * self.frame_s if self.in_speech else None

    def push(self, frame: np.ndarray, prob: float) -> list[np.ndarray]:
        """Feed one frame; returns the sentences it completed (usually none)."""
        self.spans = []
        now, self._clock = self._clock, self._clock + 1
        speech = prob >= self.threshold
        if not self.in_speech:
            if not speech:
                self._pre.append(frame)
                return []
            self.in_speech = True
            self._base = now - len(self._pre)
            self._start = self._last = now
            self._frames = [*self._pre, frame]
            self._probs = [0.0] * len(self._pre) + [prob]
            self._pre.clear()
            self._silence = 0
            return []
        self._frames.append(frame)
        self._probs.append(prob)
        if speech:
            self._silence, self._last = 0, now
        else:
            self._silence += 1
        if self._silence * self.frame_s >= self.end_silence_s:
            return self._close()
        if len(self._frames) * self.frame_s >= self.max_s:
            return self._force_cut()
        return []

    def flush(self) -> list[np.ndarray]:
        """Close whatever is in progress (end of input)."""
        self.spans = []
        return self._close() if self.in_speech else []

    def _emit(self, frames: list[np.ndarray], probs: list[float], end: int) -> list[np.ndarray]:
        spoken = sum(p >= self.threshold for p in probs) * self.frame_s
        if not frames or spoken < self.min_speech_s:
            return []
        self.spans.append((self._start * self.frame_s, end * self.frame_s))
        return [np.concatenate(frames)]

    def _close(self) -> list[np.ndarray]:
        drop = max(0, self._silence - round(self.keep_tail_s / self.frame_s))
        end = len(self._frames) - drop
        out = self._emit(self._frames[:end], self._probs[:end], self._last + 1)
        self._frames, self._probs, self._silence, self.in_speech = [], [], 0, False
        return out

    def _force_cut(self) -> list[np.ndarray]:
        n = len(self._frames)
        start = max(n // 2, n - round(self.cut_window_s / self.frame_s))
        cut = start + int(np.argmin(self._probs[start:])) + 1
        out = self._emit(self._frames[:cut], self._probs[:cut], self._base + cut)
        self._frames, self._probs = self._frames[cut:], self._probs[cut:]
        self._base += cut
        self._start = self._base  # the rest continues with no gap
        self._silence = 0
        for p in reversed(self._probs):
            if p >= self.threshold:
                break
            self._silence += 1
        return out


class SileroVad:
    """Speech probability for one 512-sample frame (Silero VAD via mlx-audio)."""

    def __init__(self, model_id: str = "mlx-community/silero-vad"):
        from mlx_audio.vad.utils import load

        self._model = load(model_id)
        self._state = self._model.initial_state(sample_rate=SAMPLE_RATE)

    def prob(self, frame: np.ndarray) -> float:
        p, self._state = self._model.feed(frame, self._state, sample_rate=SAMPLE_RATE)
        return float(np.array(p).reshape(-1)[0])
