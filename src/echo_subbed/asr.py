"""Speech recognition: Qwen3-ASR through mlx-audio.

Three ways to decide the language of an utterance:
  lang="zh"            forced (what Phase 2 does: the audio channel decides)
  lang=None            the model picks from every language it knows
  pair=("zh", "ja")    the model picks, but only between these languages
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

from .languages import LANGUAGES, spoken

SAMPLE_RATE = 16000
LANG_NAMES = {code: lang.asr_name for code, lang in LANGUAGES.items()}
# The recogniser names spoken languages: "Chinese" comes back as zh, whichever script is shown.
_CODES = {name.lower(): code for code, name in LANG_NAMES.items() if spoken(code) == code}


@dataclass
class AsrResult:
    text: str
    lang: str | None  # "zh" / "ja", or the model's own name for anything else
    ms: float
    confidence: float | None = None  # pair mode only: probability of the pick
    certainty: float | None = None  # 0-1: how sure the model was of the words (low = likely noise)


def lang_code(name: str | None) -> str | None:
    if not name or name.lower() == "none":
        return None
    return _CODES.get(name.lower(), name.lower())


def parse_output(raw: str) -> tuple[str | None, str]:
    """Split 'language Chinese<asr_text>你好' into ('zh', '你好')."""
    head, sep, text = raw.partition("<asr_text>")
    if sep and head.startswith("language"):
        return lang_code(head[len("language") :].strip()), text.strip()
    return None, raw.strip()


def load_audio(path) -> np.ndarray:
    """Mono float32 at 16 kHz."""
    from mlx_audio.stt.utils import load_audio as _load

    return np.array(_load(str(path), sr=SAMPLE_RATE))


def speech_onset(wav: np.ndarray, frame: int = 320, lead: int = 1600) -> int:
    """Sample index where speech starts (0.1 s early), by loudness.

    A cheap stand-in for VAD: the first 20 ms frame that is clearly above the
    clip's noise floor (30% of the way from the quiet level to the loud level).
    """
    n = len(wav) // frame
    if n == 0:
        return 0
    rms = np.sqrt((wav[: n * frame].reshape(n, frame) ** 2).mean(axis=1))
    floor, loud = np.percentile(rms, 10), np.percentile(rms, 95)
    if loud <= 0:
        return 0
    return max(0, int(np.argmax(rms >= floor + 0.3 * (loud - floor))) * frame - lead)


class _PairConstraint:
    """Restricts the language token to the allowed languages.

    Auto-detect makes the model write 'language <Name>' before the transcript.
    This masks every other choice for the <Name> token and records how much of
    the probability the winner took.
    """

    def __init__(self, tokenizer, langs: tuple[str, ...]):
        prefix = tokenizer.encode("language", add_special_tokens=False)
        self.position = len(prefix) + 1  # which generated token is the name
        self.ids = []
        for code in langs:
            ids = tokenizer.encode(f"language {LANG_NAMES[code]}", add_special_tokens=False)
            self.ids.append(ids[len(prefix)])
        if len(set(self.ids)) != len(self.ids):
            raise ValueError(f"languages {langs} share a first token")
        self.calls = 0
        self.confidence: float | None = None

    def __call__(self, tokens, logits):
        import mlx.core as mx

        self.calls += 1
        if self.calls != self.position:
            return logits
        choices = np.array(logits[0, mx.array(self.ids)].astype(mx.float32))
        probs = np.exp(choices - choices.max())
        self.confidence = float(probs.max() / probs.sum())
        bias = np.full(logits.shape[-1], -np.inf, dtype=np.float32)
        bias[self.ids] = 0.0
        return logits + mx.array(bias).astype(logits.dtype)


class QwenAsr:
    def __init__(self, model_id: str):
        from mlx_audio.stt import load

        t0 = time.perf_counter()
        self.model_id = model_id
        self.model = load(model_id)
        self._tok = self.model._tokenizer
        self.load_s = time.perf_counter() - t0

    def transcribe(
        self,
        audio: np.ndarray,
        *,
        lang: str | None = None,
        pair: tuple[str, ...] | None = None,
        hotwords: list[str] | None = None,
        max_tokens: int = 256,
    ) -> AsrResult:
        t0 = time.perf_counter()
        constraint = _PairConstraint(self._tok, pair) if pair and not lang else None
        tokens, logps = [], []
        for tok, logprobs in self.model.stream_generate(
            audio,
            max_tokens=max_tokens,
            language=LANG_NAMES[lang] if lang else None,
            logits_processors=[constraint] if constraint else None,
            system_prompt=", ".join(hotwords) if hotwords else None,
        ):
            tokens.append(int(tok))
            logps.append(float(logprobs[int(tok)]))
        raw = self._tok.decode(tokens)
        detected, text = (lang, raw.strip()) if lang else parse_output(raw)
        words = logps if lang else logps[3:]  # skip the 'language X<asr_text>' preamble
        certainty = float(np.exp(np.mean(words))) if words else None
        return AsrResult(
            text=text,
            lang=detected,
            ms=(time.perf_counter() - t0) * 1000,
            confidence=constraint.confidence if constraint else None,
            certainty=certainty,
        )
