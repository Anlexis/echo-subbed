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
- A sentence closes after a 0.5 s pause, or is cut at 8 s. If the same speaker
  carries on within 2 s, the new piece joins that line and the line is
  re-translated in place (`--merge-gap SECONDS`, 0 = off). Voice waits until the
  line can no longer change, so it starts up to 2 s after the speaker stops.
- Per-sentence timings print in the terminal and append to `logs/timings.jsonl`.
  "total" counts from the moment the sentence closed to the translation.

## Settings

Press **S** in the page (or the Settings button). Choices are remembered in
`settings.json`; command-line flags still win when given.

- **Terms & names:** add, edit and remove entries; saved as you type.
- **Voice:** per language, pick the output and the voice, and preview it.
- **Models:** switch between downloaded models, or download a larger one. The
  list shows download size, memory needed, and measured accuracy where available.
- **Display:** subtitle text size.

## Terms and names

`glossary.yaml` lists the product names and people's names the tool must get
right. Save the file and it applies to the next sentence; no restart.

```yaml
terms:
  - term: Agentic Star
    sounds_like: [エージェンティックスター]
  - zh: 齊藤            # how this person's name is written in Chinese
    ja: 斉藤            # ... and in Japanese
    sounds_like: [斎藤, 齋藤, さいとう]   # what it gets mistaken for
```

- Recognition is nudged toward the listed spelling, anything on the `sounds_like`
  list is corrected to it, and translation is told how to render it.
- Katakana near-misses of a listed reading are corrected too (エージェンティックスパー).
- With a terms list, a non-speech sound makes the recogniser read the list back;
  those lines, and unsure one-character blips, are dropped as noise.
- Japanese-form characters in Chinese subtitles are converted automatically
  (渡辺 → 渡邊), so a name only needs an entry when it has look-alikes, like 斉藤 / 斎藤.

## Phase 3: voice

```bash
uv run echo-subbed --list-devices                        # mics, then speech outputs
uv run echo-subbed --speak "MacBook Air Speakers"        # speak every translation there
uv run echo-subbed --speak ja="AirPods"                  # only Japanese, in the earphones
uv run echo-subbed --app zoom --speak ja="AirPods" --speak zh="BlackHole 2ch"
```

- `--speak DEVICE` speaks all translations on that output (`default` = system
  output). `--speak LANG=DEVICE` sends the translation **into** that language to
  its own output: `ja=` is the Japanese voice (heard when someone speaks Chinese),
  `zh=` the Chinese voice. **V** in the page turns voice on and off.
- **Into a meeting:** install BlackHole (`brew install blackhole-2ch`, then restart),
  pass `--speak zh="BlackHole 2ch"`, and choose BlackHole 2ch as the microphone in
  Zoom/Teams. The far side then hears the Chinese voice, not the original speaker.
- **Half-duplex:** the mic is ignored while the tool is speaking, so it never
  translates its own voice. If every output is earphones or BlackHole, add
  `--full-duplex` to keep listening.
- Voices are macOS's built-in Kyoko (ja) and Meijia (zh-TW); change with
  `--voice ja=NAME`, speed with `--voice-rate`.
- When speech falls behind, the oldest waiting sentence is skipped (it stays on screen).

## Phase 2: Zoom / Teams meetings

```bash
uv run echo-subbed --list-apps          # names of running apps
uv run echo-subbed --app zoom           # mic + Zoom's audio as two channels
uv run echo-subbed --app teams --app-lang zh --mic-lang auto
```

- **One-time permission:** app-audio capture needs System Settings → Privacy &
  Security → Screen & System Audio Recording for the app you launch from
  (Terminal or Visual Studio Code). Quit and reopen that app afterwards.
- **The channel decides the language:** the meeting app's audio is treated as
  Chinese (`--app-lang`), the mic is auto-detected (`--mic-lang`); keys 0/1/2
  still switch the mic.
- **Floating window:** press **F** (or the Float button) in Chrome or Edge for a
  small always-on-top subtitle window to place over the meeting.
- **Echo:** without headphones the mic also hears the meeting. Mic sentences that
  overlap app audio are dropped; with headphones, add `--no-echo-gate` so talking
  over each other is kept.
- Start the meeting app before echo-subbed, and use the name shown by `--list-apps`.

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
