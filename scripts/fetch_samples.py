"""Download a small public test set into samples/public/.

Stand-ins until real meeting recordings exist:
  zh-tw-ml2021  NTU ML2021 lectures: Taiwan Mandarin with English terms (MIT)
  ja-fleurs     FLEURS Japanese read speech (CC BY 4.0)
  mt-ntrex      NTREX-128 zh-TW / Japanese parallel news sentences (CC BY-SA 4.0)

Usage: uv run scripts/fetch_samples.py [--n 40] [--out samples/public]
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import tarfile
import urllib.request
from pathlib import Path

import soundfile as sf

LATIN = re.compile(r"[A-Za-z]{2,}")
MIN_SEC, MAX_SEC = 2.0, 15.0
NTREX = "https://raw.githubusercontent.com/MicrosoftTranslator/NTREX/main/NTREX-128/newstest2019-ref.{}.txt"


def write_manifest(folder: Path, rows: list[dict]) -> None:
    with (folder / "manifest.jsonl").open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"  {len(rows)} clips -> {folder}")


def fetch_ml2021(out: Path, n: int, stride: int = 7, max_scan: int = 3000) -> None:
    """Half the clips contain English terms, half are plain Mandarin."""
    from datasets import Audio, load_dataset

    folder = out / "zh-tw-ml2021"
    (folder / "audio").mkdir(parents=True, exist_ok=True)
    ds = load_dataset("ky552/ML2021_ASR_ST", split="dev", streaming=True)
    ds = ds.cast_column("audio", Audio(decode=False))
    want = {True: n - n // 2, False: n // 2}  # keyed by "has English terms"
    rows = []
    for i, ex in enumerate(ds):
        if i >= max_scan or not any(want.values()):
            break
        if i % stride:
            continue
        mixed = bool(LATIN.search(ex["transcription"]))
        if not want[mixed]:
            continue
        data, sr = sf.read(io.BytesIO(ex["audio"]["bytes"]), dtype="float32")
        seconds = len(data) / sr
        if not MIN_SEC <= seconds <= MAX_SEC:
            continue
        want[mixed] -= 1
        name = f"ml2021-{i:05d}.wav"
        sf.write(folder / "audio" / name, data, sr)
        rows.append(
            {
                "id": name[:-4],
                "audio": f"audio/{name}",
                "lang": "zh",
                "text": ex["transcription"],
                "en": ex["translation"],
                "seconds": round(seconds, 2),
                "source": "ky552/ML2021_ASR_ST (MIT)",
            }
        )
    write_manifest(folder, rows)


def fetch_fleurs_ja(out: Path, n: int) -> None:
    from huggingface_hub import HfFileSystem, hf_hub_download

    folder = out / "ja-fleurs"
    (folder / "audio").mkdir(parents=True, exist_ok=True)
    tsv = hf_hub_download("google/fleurs", "data/ja_jp/dev.tsv", repo_type="dataset")
    with open(tsv, encoding="utf-8") as f:
        # columns: id, file, raw transcript, normalised transcript, ...
        texts = {r[1]: r[2] for r in csv.reader(f, delimiter="\t", quoting=csv.QUOTE_NONE)}
    rows = []
    # Stream the archive and stop early; only the part we read is downloaded.
    with HfFileSystem().open("datasets/google/fleurs/data/ja_jp/audio/dev.tar.gz", "rb") as raw:
        with tarfile.open(fileobj=raw, mode="r|gz") as tar:
            for member in tar:
                if len(rows) >= n:
                    break
                name = Path(member.name).name
                if not member.isfile() or name not in texts:
                    continue
                data, sr = sf.read(io.BytesIO(tar.extractfile(member).read()), dtype="float32")
                seconds = len(data) / sr
                if not MIN_SEC <= seconds <= MAX_SEC:
                    continue
                sf.write(folder / "audio" / name, data, sr)
                rows.append(
                    {
                        "id": f"fleurs-ja-{name[:-4]}",
                        "audio": f"audio/{name}",
                        "lang": "ja",
                        "text": texts[name],
                        "seconds": round(seconds, 2),
                        "source": "google/fleurs ja_jp dev (CC BY 4.0)",
                    }
                )
    write_manifest(folder, rows)


def fetch_ntrex(out: Path) -> None:
    folder = out / "mt-ntrex"
    folder.mkdir(parents=True, exist_ok=True)
    sides = {}
    for lang, code in (("zh", "zho-TW"), ("ja", "jpn")):
        with urllib.request.urlopen(NTREX.format(code)) as r:
            sides[lang] = r.read().decode("utf-8").splitlines()
    assert len(sides["zh"]) == len(sides["ja"]), "NTREX files are not line-aligned"
    with (folder / "pairs.jsonl").open("w", encoding="utf-8") as f:
        for i, (zh, ja) in enumerate(zip(sides["zh"], sides["ja"])):
            row = {"id": f"ntrex-{i:04d}", "zh": zh, "ja": ja, "source": "NTREX-128 (CC BY-SA 4.0)"}
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"  {len(sides['zh'])} sentence pairs -> {folder}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=40, help="clips per language")
    ap.add_argument("--out", type=Path, default=Path("samples/public"))
    args = ap.parse_args()
    print("Taiwan Mandarin + English terms (ML2021)")
    fetch_ml2021(args.out, args.n)
    print("Japanese (FLEURS)")
    fetch_fleurs_ja(args.out, args.n)
    print("zh-TW / ja text pairs (NTREX)")
    fetch_ntrex(args.out)


if __name__ == "__main__":
    main()
