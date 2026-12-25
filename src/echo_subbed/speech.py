"""Speak translations aloud with macOS's built-in voices (offline, no model).

Each target language can go to its own output device: Japanese to the
supervisor's earphones, Chinese into the meeting through a virtual mic.
"""

from __future__ import annotations

import logging
import queue
import subprocess
import threading
import time
from collections import deque
from typing import Callable

from .languages import LANGUAGES, member

log = logging.getLogger("echo_subbed")

DEFAULT_VOICES = {code: lang.voice for code, lang in LANGUAGES.items()}


def say_command(text: str, voice: str, device: str | None, rate: int | None = None) -> list[str]:
    cmd = ["say", "-v", voice]
    if device and device != "default":
        cmd += ["-a", device]
    if rate:
        cmd += ["-r", str(rate)]
    # A leading dash would be read as an option.
    return cmd + [text if not text.startswith("-") else " " + text]


def output_devices() -> str:
    """Names `say` accepts for -a (it prints the list on stderr)."""
    res = subprocess.run(["say", "-a", "?"], capture_output=True, text=True)
    return (res.stdout + res.stderr).strip()


class Speaker(threading.Thread):
    """Speaks queued sentences one at a time, and remembers when it was speaking.

    devices: {"ja": device for Japanese translations, "zh": device for Chinese}.
    A language with no device is never spoken.
    """

    def __init__(self, devices: dict[str, str], voices: dict[str, str] | None = None,
                 rate: int | None = None, max_pending: int = 2, tail_s: float = 0.3,
                 run=subprocess.run, clock=time.monotonic):
        super().__init__(daemon=True, name="speaker")
        self.devices = {k: v for k, v in devices.items() if v}
        self.voices = {**DEFAULT_VOICES, **(voices or {})}
        self.rate, self.max_pending, self.tail_s = rate, max_pending, tail_s
        self.enabled = True
        self.skipped = 0
        self._run, self._clock = run, clock
        self._queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self._lock = threading.Lock()
        self._speaking_since: float | None = None  # start time of the sentence being spoken
        self._spoken: deque[tuple[float, float]] = deque(maxlen=50)  # (start, end)

    @property
    def available(self) -> bool:
        return bool(self.devices)

    def say(self, text: str, lang: str) -> bool:
        """Queue a sentence. Returns False when this language is not spoken."""
        if not (self.enabled and lang in self.devices and text.strip()):
            return False
        # Speech is slower than talk: if we fall behind, skip the oldest waiting
        # sentence (it stays on screen) rather than drift further out of sync.
        while self._queue.qsize() >= self.max_pending:
            try:
                self._queue.get_nowait()
                self.skipped += 1
            except queue.Empty:
                break
        self._queue.put((text, lang))
        return True

    def speak_now(self, text: str, lang: str, voice: str | None = None, device: str | None = None) -> None:
        cmd = say_command(text, voice or self.voices[lang], device or self.devices[lang], self.rate)
        start = self._clock()
        with self._lock:
            self._speaking_since = start
        try:
            self._run(cmd, check=False)
        except Exception:
            log.exception("could not speak")
        finally:
            with self._lock:
                self._spoken.append((start, self._clock()))
                self._speaking_since = None

    def run(self) -> None:
        while True:
            text, lang = self._queue.get()
            device = self.devices.get(lang)  # read once: the output may be switched off meanwhile
            if self.enabled and device:
                self.speak_now(text, lang, device=device)

    def active_at(self, t: float) -> bool:
        """Was the tool speaking at time t (or within tail_s after it stopped)?"""
        with self._lock:
            if self._speaking_since is not None and t >= self._speaking_since:
                return True
            return any(start <= t <= end + self.tail_s for start, end in self._spoken)


def per_language(values: list[str] | None, langs: tuple[str, ...]) -> dict[str, str]:
    """Turn repeated 'VALUE' / 'LANG=VALUE' options into {lang: value}.

    A bare value applies to every language; 'ja=AirPods' sets one language and
    wins over a bare value. Adding a language needs no new command-line option.
    """
    out: dict[str, str] = {}
    specific: dict[str, str] = {}
    for value in values or []:
        lang, sep, rest = value.partition("=")
        code = member(langs, lang) if sep else None  # zh= also means Simplified in a zhs meeting
        if code:
            specific[code] = rest
        else:
            out = {code: value for code in langs}
    return {**out, **specific}


class HeldSpeech:
    """Holds each channel's latest translation until the speaker's turn is over.

    Text on screen can be revised when a speaker carries on after a pause; speech
    cannot. So a translation is spoken only once no continuation can still join
    it: the channel has stayed quiet for gap_s, or a different line has started.
    """

    def __init__(self, say: Callable[[str, str], object], gap_s: float):
        self._say, self.gap_s = say, gap_s
        self._pending: dict[str, tuple[int, str, str, float]] = {}  # channel -> (id, text, lang, end_s)

    def update(self, channel: str, sid: int, text: str, lang: str, end_s: float) -> None:
        """A translation arrived (new line, or a revision of the pending one)."""
        held = self._pending.get(channel)
        if held and held[0] != sid:
            self._say(held[1], held[2])
        self._pending[channel] = (sid, text, lang, end_s)

    def tick(self, channel: str, clock_s: float, speech_start_s: float | None) -> None:
        """Call as audio advances. speech_start_s: when the sentence in progress began."""
        held = self._pending.get(channel)
        if not held:
            return
        resumed_at = clock_s if speech_start_s is None else speech_start_s
        if resumed_at - held[3] > self.gap_s:
            del self._pending[channel]
            self._say(held[1], held[2])

    def clear(self) -> None:
        """Forget what is waiting without speaking it (listening was paused)."""
        self._pending.clear()

    def flush(self) -> None:
        for _, text, lang, _ in self._pending.values():
            self._say(text, lang)
        self._pending.clear()
