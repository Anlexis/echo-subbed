# Echo-subbed

Local, offline, real-time translation between Taiwan Mandarin and Japanese.
See CLAUDE.md for the stack, constraints and phases.

## Phase 1: in-person subtitles

```bash
uv run echo-subbed            # then open http://127.0.0.1:8765
uv run echo-subbed --list-devices
uv run echo-subbed --device "MacBook Air Microphone"
uv run echo-subbed --file some.wav    # play a recording instead of the mic
```

In the page: **0** auto-detect the speaker's language, **1** lock to Chinese
(shows Japanese), **2** lock to Japanese (shows Chinese), **+ / -** text size.

- Runs offline: it only uses models already downloaded. If one is missing, run
  once with `--download` while online.
- The first run asks for microphone permission for the app you launch it from
  (Terminal or VS Code). Without it macOS delivers silence and nothing appears.
- A sentence closes after a 0.5 s pause, or is cut at 8 s.
- Per-sentence timings print in the terminal and append to `logs/timings.jsonl`.
  "total" counts from the moment the sentence closed to the translation.

## Phase 0: bake-off

```bash
uv sync
uv run scripts/fetch_samples.py     # public stand-in test data -> samples/public/
uv run scripts/bakeoff_asr.py       # -> results/asr_summary.md, asr_details.jsonl
uv run scripts/bakeoff_mt.py        # -> results/mt_summary.md, mt_details.jsonl, mt_rating_sheet.csv
uv run pytest
```

Models download from Hugging Face on first use (about 4.5 GB for the defaults).
Compare other models with `--models <repo-id> ...` on either bake-off script.

### Your own recordings

Put each recording in `samples/own/zh/` or `samples/own/ja/` with a same-named
transcript: `meeting1.wav` + `meeting1.txt`. Both bake-off scripts pick them up
automatically alongside the public clips.

### Reading the ASR table

- **error %**: character errors for Chinese/Japanese plus word errors for English terms.
- **EN terms kept %**: share of English words in the reference that the model wrote.
- **language right %**: how often the model's own language pick was correct.
- **forced** gives the language up front; **auto** lets the model pick from every
  language; **auto-pair** lets it pick between Chinese and Japanese only;
  **auto-pair 2s** does that on just the first 2 seconds of speech.

### Glossary

`glossary.yaml` feeds ASR hotwords and translation terminology. The starter entries
are machine-learning terms matching the public clips; replace them with real ones.
