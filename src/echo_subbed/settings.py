"""What the settings panel shows and changes: models, voices, terms.

Choices made in the page are kept in settings.json so they survive a restart.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import threading
from dataclasses import asdict, dataclass
from pathlib import Path

import yaml

from . import paths
from .glossary import Glossary, Term
from .languages import DEFAULT_PAIR, LANGUAGES, spoken
from .textnorm import to_script

SETTINGS_FILE = paths.data_dir() / "settings.json"
VAD_REPO = "mlx-community/silero-vad"
REPO_ID = re.compile(r"[A-Za-z0-9][\w.-]*/[A-Za-z0-9][\w.-]*")
VOICE_LOCALES = {code: lang.voice_locale for code, lang in LANGUAGES.items()}
LANGUAGE_NAMES = {code: lang.name for code, lang in LANGUAGES.items()}
SAMPLES = {code: lang.sample for code, lang in LANGUAGES.items()}


# ---- models --------------------------------------------------------------------

@dataclass(frozen=True)
class ModelOption:
    id: str  # Hugging Face repo
    name: str
    size_gb: float  # download size
    memory_gb: float  # memory while running
    measured: bool  # True: memory and the note come from this project's bake-off
    note: str


# Measured figures: 40 Taiwan Mandarin + 40 Japanese clips on an M4 (results/).
MODELS: dict[str, list[ModelOption]] = {
    "asr": [
        ModelOption("mlx-community/Qwen3-ASR-0.6B-8bit", "Qwen3-ASR 0.6B", 1.0, 1.8, True,
                    "Fastest. Chinese as accurate as the default; Japanese errors 9.5% vs 5.6%."),
        ModelOption("mlx-community/Qwen3-ASR-1.7B-8bit", "Qwen3-ASR 1.7B", 2.5, 3.4, True,
                    "Default. Errors: Chinese 6.9%, Japanese 5.6%."),
        ModelOption("mlx-community/Qwen3-ASR-1.7B-bf16", "Qwen3-ASR 1.7B, full precision", 4.1, 5.0, False,
                    "Same model without compression. Not measured here; expect a small gain, slower."),
    ],
    "mt": [
        ModelOption("aidsoid/Hy-MT2-1.8B-MLX-4bit", "Hy-MT2 1.8B", 1.0, 1.3, True,
                    "Default. About 0.3 s per sentence."),
        ModelOption("mlx-community/Hy-MT2-1.8B-8bit", "Hy-MT2 1.8B, less compressed", 1.9, 2.3, False,
                    "Same model, lighter compression. Not measured here."),
        ModelOption("mlx-community/Hy-MT2-7B-4bit", "Hy-MT2 7B", 4.2, 5.0, False,
                    "Larger model, likely better on hard sentences. Not measured here; slower."),
    ],
}
DEFAULTS = {"asr": "mlx-community/Qwen3-ASR-1.7B-8bit", "mt": "aidsoid/Hy-MT2-1.8B-MLX-4bit"}


def in_catalogue(repo: str, kind: str | None = None) -> bool:
    """Only listed models can be fetched or switched to from the page."""
    kinds = [kind] if kind else list(MODELS)
    return any(repo == o.id for k in kinds for o in MODELS.get(k, []))


def hub_cache() -> Path:
    base = os.environ.get("HF_HUB_CACHE") or os.environ.get("HUGGINGFACE_HUB_CACHE")
    if base:
        return Path(base)
    return Path(os.environ.get("HF_HOME", Path.home() / ".cache" / "huggingface")) / "hub"


def model_dir(repo: str) -> Path:
    return hub_cache() / ("models--" + repo.replace("/", "--"))


def is_downloaded(repo: str) -> bool:
    """True when a snapshot holds real weights (links to unfinished files don't count)."""
    for weights in model_dir(repo).glob("snapshots/*/*.safetensors"):
        try:
            if weights.stat().st_size > 1_000_000:  # follows the cache's symlink
                return True
        except OSError:
            continue
    return False


def downloaded_bytes(repo: str) -> int:
    """Bytes fetched so far, finished or partial."""
    total = 0
    for f in (model_dir(repo) / "blobs").glob("*"):
        try:
            total += f.stat().st_size
        except OSError:
            pass
    return total


class Downloads:
    """Fetches models in the background, one process each (see paths.fetch_command).

    The app itself stays offline; only a download the user starts goes online.
    """

    def __init__(self, runner=subprocess.Popen):
        self._runner = runner
        self._procs: dict[str, subprocess.Popen] = {}
        self._failed: dict[str, str] = {}
        self._lock = threading.Lock()

    def start(self, repo: str) -> None:
        if not REPO_ID.fullmatch(repo):
            raise ValueError(f"not a model id: {repo!r}")
        with self._lock:
            if repo in self._procs and self._procs[repo].poll() is None:
                return
            self._failed.pop(repo, None)
            env = {k: v for k, v in os.environ.items() if k != "HF_HUB_OFFLINE"}
            self._procs[repo] = self._runner(
                paths.fetch_command(repo), env=env,
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)

    def cancel(self, repo: str) -> None:
        with self._lock:
            proc = self._procs.pop(repo, None)
        if proc and proc.poll() is None:
            proc.terminate()

    def state(self, repo: str, size_gb: float) -> dict | None:
        """None when idle; else {"percent": 0-100} or {"error": "..."}."""
        with self._lock:
            proc = self._procs.get(repo)
            if proc is not None and proc.poll() is not None:
                del self._procs[repo]
                if proc.returncode != 0:
                    tail = (proc.stderr.read() if proc.stderr else "").strip().splitlines()[-1:]
                    self._failed[repo] = tail[0][:200] if tail else f"exit code {proc.returncode}"
                proc = None
            if proc is None:
                return {"error": self._failed[repo]} if repo in self._failed else None
        total = max(size_gb * 1e9, 1)
        return {"percent": min(99, int(100 * downloaded_bytes(repo) / total))}


def fetch_missing(repos: list[str], downloads: Downloads, report=lambda done_gb, total_gb: None,
                  sleep=None, stopped=lambda: False) -> None:
    """Download whichever of `repos` is not on this Mac, one after another.

    Used on the app's first start. Raises RuntimeError with a line a person can
    act on if a download fails.
    """
    import time

    sleep = sleep or time.sleep
    missing = [r for r in repos if not is_downloaded(r)]
    sizes = {o.id: o.size_gb for options in MODELS.values() for o in options}
    total = sum(sizes.get(r, 0.01) for r in missing)
    for repo in missing:
        downloads.start(repo)
        while True:
            state = downloads.state(repo, sizes.get(repo, 0.01))
            if state is None:  # the process ended cleanly
                break
            if "error" in state:
                raise RuntimeError(f"Could not download {repo.split('/')[-1]}. Check the internet "
                                   f"connection and start again. ({state['error']})")
            if stopped():
                downloads.cancel(repo)
                return
            report(min(total, sum(downloaded_bytes(r) for r in missing) / 1e9), total)
            sleep(1.0)


def model_listing(current: dict[str, str], downloads: Downloads) -> dict:
    out: dict = {}
    for kind, options in MODELS.items():
        rows = [asdict(o) for o in options]
        if current[kind] not in {o.id for o in options}:  # chosen with --asr / --mt
            rows.append(asdict(ModelOption(current[kind], current[kind].split("/")[-1], 0, 0, False,
                                           "Chosen on the command line.")))
        for row in rows:
            row["downloaded"] = is_downloaded(row["id"])
            row["download"] = None if row["downloaded"] else downloads.state(row["id"], row["size_gb"])
        out[kind] = {"current": current[kind], "options": rows}
    out["disk_free_gb"] = round(shutil.disk_usage(Path.home()).free / 1e9, 1)
    try:
        out["memory_gb"] = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30)
    except (ValueError, OSError):
        out["memory_gb"] = None
    return out


# ---- voices --------------------------------------------------------------------

_VOICE_LINE = re.compile(r"^(.+?)\s+([a-z]{2}_[A-Z]{2})\s+#")


def parse_voices(listing: str) -> dict[str, list[str]]:
    """`say -v ?` output -> {"ja": [voice names], "zh": [...], ...} for every known language."""
    by_locale: dict[str, list[str]] = {}
    for line in listing.splitlines():
        m = _VOICE_LINE.match(line)
        if m:
            by_locale.setdefault(m.group(2), []).append(m.group(1).strip())
    return {lang: list(dict.fromkeys(by_locale.get(locale, []))) for lang, locale in VOICE_LOCALES.items()}


def match_voice(current: str, options: list[str]) -> str:
    """The listed name for the voice in use.

    macOS lists a voice as 'Kyoko' or 'Kyoko (Japanese (Japan))' depending on how
    it is asked, so compare by the name before the bracket.
    """
    base = lambda name: name.split(" (")[0]
    for name in options:
        if name == current:
            return name
    for name in options:
        if base(name) == base(current):
            return name
    return current


def parse_outputs(listing: str) -> list[str]:
    """`say -a ?` output ('   70 MacBook Air Speakers') -> device names."""
    names = []
    for line in listing.splitlines():
        m = re.match(r"^\s*\d+\s+(.+?)\s*$", line)
        if m:
            names.append(m.group(1))
    return names


def installed_voices() -> dict[str, list[str]]:
    res = subprocess.run(["say", "-v", "?"], capture_output=True, text=True)
    return parse_voices(res.stdout)


def output_names() -> list[str]:
    res = subprocess.run(["say", "-a", "?"], capture_output=True, text=True)
    return parse_outputs(res.stdout + res.stderr)


# ---- terms ---------------------------------------------------------------------

TERMS_HEADER = """\
# Terms and names the tool must get right. Edit here or in the app's settings;
# changes apply to the next sentence.
#
#   term:        the name as you'd write it in English (optional for people)
#   zh:          how it is written in Chinese   (default: same as term)
#   ja:          how it is written in Japanese  (default: same as term)
#   zhs:         how it is written in Simplified Chinese (default: zh, converted)
#   sounds_like: what it gets mistaken for, in any language. Whatever the
#                recogniser writes from this list is corrected to zh / ja.
#
# Japanese names that sound the same can use different characters (斉藤 / 斎藤),
# which read differently in Chinese, so give the right characters per language:
#   - zh: 齊藤
#     ja: 斉藤
#     sounds_like: [斎藤, 齋藤, さいとう]
"""


def _has_english_name(t: Term) -> bool:
    """An entry led by an English term (a product), as opposed to a person's
    name given only as its spellings in the meeting's languages."""
    return t.term.isascii() or t.term not in (t.zh, t.ja, *t.forms.values())


def terms_to_rows(glossary: Glossary, pair: tuple[str, str] = DEFAULT_PAIR) -> list[dict]:
    """For the editor: one column per language of the pair; blank = same as the English term.

    Spellings in languages outside the pair ride along in "other" so saving keeps them.
    """
    rows = []
    for t in glossary.terms:
        named = _has_english_name(t)
        row = {"term": t.term if named else "", "sounds_like": list(t.aliases)}
        for code in pair:
            row[code] = "" if named and t.form(code) == t.term else t.form(code)
        spelled = {"zh": t.zh, "ja": t.ja, **t.forms}  # what the entry itself says, not fallbacks
        row["other"] = {code: text for code, text in spelled.items()
                        if code not in pair and not (named and text == t.term)}
        rows.append(row)
    return rows


def rows_to_terms(rows: list[dict]) -> list[Term]:
    terms = []
    for row in rows:
        spell = {code: str(row.get(code) or "").strip() for code in LANGUAGES}
        for code, text in (row.get("other") or {}).items():
            if code in LANGUAGES and not spell[code]:
                spell[code] = str(text).strip()
        term = str(row.get("term") or "").strip()
        base = term or next((v for v in spell.values() if v), "")
        if not base:
            continue  # an empty row in the editor
        sounds = row.get("sounds_like") or []
        if isinstance(sounds, str):
            sounds = re.split(r"[,、，]", sounds)
        aliases = tuple(dict.fromkeys(s.strip() for s in sounds if str(s).strip()))
        zh = spell["zh"] or base
        extra = {c: v for c, v in spell.items() if c not in ("zh", "ja") and v and v != base
                 and not (spoken(c) == "zh" and v == to_script(zh, c))}  # derived from zh: not a spelling of its own
        terms.append(Term(term=base, zh=zh, ja=spell["ja"] or base, aliases=aliases, forms=extra))
    return terms


def save_terms(path: Path, rows: list[dict]) -> int:
    entries = []
    for t in rows_to_terms(rows):
        entry: dict = {}
        if _has_english_name(t):
            entry["term"] = t.term
        if t.zh != t.term or "term" not in entry:
            entry["zh"] = t.zh
        if t.ja != t.term or "term" not in entry:
            entry["ja"] = t.ja
        entry.update(t.forms)
        if t.aliases:
            entry["sounds_like"] = list(t.aliases)
        entries.append(entry)
    body = yaml.safe_dump({"terms": entries}, allow_unicode=True, sort_keys=False, default_flow_style=None, width=100)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(TERMS_HEADER + body, encoding="utf-8")
    tmp.replace(path)  # never leave a half-written file for the live reload to read
    return len(entries)


# ---- saved choices -------------------------------------------------------------

def load_saved(path: Path = SETTINGS_FILE) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_choice(key: str, value, path: Path = SETTINGS_FILE) -> None:
    data = load_saved(path)
    data[key] = value
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
