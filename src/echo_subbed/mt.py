"""Translation: Hy-MT2 through mlx-lm."""

from __future__ import annotations

import time
from dataclasses import dataclass

from .glossary import Glossary
from .languages import LANGUAGES, spoken
from .textnorm import to_script

# Hy-MT2 wants the target language named in the prompt's own language.
TARGET_NAMES = {code: lang.mt_zh for code, lang in LANGUAGES.items()}


@dataclass
class MtResult:
    text: str
    ms: float
    tokens: int


def build_prompt(text: str, tgt: str, terms: list[tuple[str, str]] | None = None, src: str | None = None) -> str:
    """Hy-MT2's documented prompt, with its terminology block when terms apply.

    The model card asks for a Chinese prompt when Chinese is one side of the
    pair, and an English prompt between two other languages.
    """
    if src is not None and "zh" not in (spoken(src), spoken(tgt)):
        head = ""
        if terms:
            head = "Reference the following translations:\n" + "".join(f"{s} translates to {t}\n" for s, t in terms) + "\n"
        return (
            f"{head}Translate the following text into {LANGUAGES[tgt].mt_en}. Note that you should "
            f"only output the translated result without any additional explanation:\n\n{text}"
        )
    head = ""
    if terms:
        head = "参考下面的翻译：\n" + "".join(f"{s} 翻译成 {t}\n" for s, t in terms) + "\n"
    return (
        f"{head}将以下文本翻译为{TARGET_NAMES[tgt]}，"
        f"注意只需要输出翻译后的结果，不要额外解释：\n\n{text}"
    )


class HyMt:
    def __init__(self, model_id: str):
        from mlx_lm import load
        from mlx_lm.sample_utils import make_logits_processors, make_sampler

        t0 = time.perf_counter()
        self.model_id = model_id
        self.model, self.tok = load(model_id)
        # Greedy decoding: the same sentence always gives the same subtitle.
        self._sampler = make_sampler(temp=0.0)
        self._processors = make_logits_processors(repetition_penalty=1.05)
        self.load_s = time.perf_counter() - t0

    def translate(
        self,
        text: str,
        src: str,
        tgt: str,
        glossary: Glossary | None = None,
        max_tokens: int = 256,
    ) -> MtResult:
        from mlx_lm import stream_generate

        t0 = time.perf_counter()
        terms = glossary.matches(text, src, tgt) if glossary else None
        prompt = self.tok.apply_chat_template(
            [{"role": "user", "content": build_prompt(text, tgt, terms, src)}],
            add_generation_prompt=True,
        )
        pieces, count = [], 0
        for step in stream_generate(
            self.model,
            self.tok,
            prompt,
            max_tokens=max_tokens,
            sampler=self._sampler,
            logits_processors=self._processors,
        ):
            pieces.append(step.text)
            count = step.generation_tokens
        out = "".join(pieces).strip()
        out = to_script(out, tgt, phrases=True)  # Chinese in the reader's script; other languages untouched
        return MtResult(text=out, ms=(time.perf_counter() - t0) * 1000, tokens=count)
