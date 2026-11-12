# Echo-subbed

Live subtitles and voice translation between Taiwan Mandarin (Traditional
Chinese, with English terms mixed in) and Japanese. Everything runs on the Mac
itself: no cloud service hears the meeting.

It listens to the microphone, and optionally to a meeting app such as Zoom or
Teams, cuts the audio into sentences, recognises and translates each one, and
shows both languages in a browser page. It can also speak the translation.

`CLAUDE.md` holds the project's constraints, the build order and the backlog.
Read it before changing anything.

## Status

| Part | State |
| --- | --- |
| Phase 0: scripts that score ASR and MT models | Done |
| Phase 1: in-person subtitles from the microphone | Done, used in real conversation |
| Phase 2: Zoom/Teams audio as a second channel, floating window | Done, confirmed on a real meeting app |
| Phase 3: spoken translations | Built; speaking into a meeting through BlackHole is untested |
| Joining sentences split by a pause | Built; tested on recordings only |
| Terms and names list | Built; tested on synthesised speech only |
| Settings panel (terms, voice, models, display) | Built; model download and voice preview untested |
| Sharing: read-along over the network, installer for colleagues | Built; installer tested on a fresh copy on one Mac only |
| Echo-subbed.app (double-click, no terminal; unsigned) | Built; see `docs/INSTALL.md` for what was and was not tested |
| Pause button, downloadable transcript | Built; tested on recordings |
| Other language pairs (`--langs`) | Built; only Chinese and Japanese are measured |
| Choosing the two languages in the page; Simplified Chinese | Built; tested on synthesised speech only |

## Requirements

- An Apple Silicon Mac (M-series). The models run on MLX. Developed on an M4
  with 24 GB; the target is an M3 MacBook Air or Pro.
- [uv](https://docs.astral.sh/uv/) (`brew install uv`). It installs Python 3.12
  and every dependency.
- About 3.5 GB of disk for the default models, and about 5 GB of free memory.
- Chrome or Edge for the floating window (Safari shows the page but cannot float it).
- Optional: `ffmpeg` to play non-WAV recordings with `--file`; BlackHole to
  speak into a meeting.

## Quick start

```bash
git clone git@github.com:Anlexis/echo-subbed.git
cd echo-subbed
uv sync
uv run echo-subbed --download     # first run only: fetches the models (about 3.5 GB)
```

Then open http://127.0.0.1:8765 and speak. Later runs need no network:

```bash
uv run echo-subbed
```

The first run asks for microphone permission for the app it was started from
(Terminal or Visual Studio Code). Without it macOS delivers silence and nothing
appears.

## Using it

### Keys in the page

| Key | Does |
| --- | --- |
| 0 | Auto-detect which of the meeting's two languages is spoken into the mic |
| 1 | Lock the mic to the first language (shows the second) |
| 2 | Lock the mic to the second language (shows the first) |
| P | Pause or resume listening (for a private aside) |
| F | Floating always-on-top subtitle window |
| V | Voice on or off (when an output is set) |
| S | Settings |
| + / - | Text size |

### In person

```bash
uv run echo-subbed
uv run echo-subbed --list-devices                 # microphones, then speech outputs
uv run echo-subbed --device "MacBook Air Microphone"
```

### Zoom or Teams

```bash
uv run echo-subbed --list-apps          # names of running apps
uv run echo-subbed --app zoom           # the mic plus Zoom's audio, as two channels
```

- **One-time permission:** System Settings → Privacy & Security → Screen &
  System Audio Recording, for the app you start it from. Quit and reopen that app.
- Start the meeting app first, and use the name `--list-apps` shows.
- The meeting app's audio is treated as Chinese (`--app-lang`); the mic is
  auto-detected (`--mic-lang`).
- Without headphones the mic also hears the meeting. Mic sentences that overlap
  app audio are dropped. With headphones add `--no-echo-gate`, so people talking
  over each other are both kept.

### Voice

```bash
uv run echo-subbed --speak "MacBook Air Speakers"                  # every translation, one output
uv run echo-subbed --speak ja="AirPods"                            # only the Japanese voice
uv run echo-subbed --app zoom --speak ja="AirPods" --speak zh="BlackHole 2ch"
```

- `--speak LANG=DEVICE` sends the translation **into** that language to its own
  output: `ja=` is the Japanese voice, heard when someone speaks Chinese.
- **Into a meeting:** install BlackHole (`brew install blackhole-2ch`, then
  restart), pass `--speak zh="BlackHole 2ch"`, and choose BlackHole 2ch as the
  microphone in Zoom or Teams.
- The mic is ignored while the tool speaks. If every output is earphones or
  BlackHole, add `--full-duplex` to keep listening.
- Voice starts up to 2 s after the speaker stops: it waits until the subtitle
  line can no longer change.
- Voices are macOS's own (Kyoko, Meijia by default); `--voice ja=NAME` or the
  settings panel changes them.

### Settings panel

Press **S**. Choices are kept in `settings.json`; command-line flags win when given.

- **Languages:** the meeting's two languages. See "Choosing the languages" below.
- **Terms & names:** add, edit and remove entries; saved as you type.
- **Voice:** per language, the output and the voice.
- **Models:** switch between downloaded models, or download a larger one. Each
  shows download size, memory needed, and measured accuracy where available.
- **Display:** subtitle text size.
- **Sharing:** the address and code for people reading along.
- **Transcript:** download everything shown so far, in both languages, as
  Markdown or a spreadsheet file; or clear it. It lives in memory only and is
  never written to disk unless you download it.

### Terms and names

`glossary.yaml` lists the product names and people's names the tool must get
right. Edit it in the settings panel or as a file; a change applies from the
next sentence.

```yaml
terms:
  - term: Agentic Star
    sounds_like: [エージェンティックスター]
  - zh: 齊藤            # how this person's name is written in Chinese
    ja: 斉藤            # ... and in Japanese
    sounds_like: [斎藤, 齋藤, さいとう]   # what it gets mistaken for
```

- Recognition is nudged toward the listed spelling, anything on `sounds_like` is
  corrected to it, and translation is told how to render it.
- Japanese-form characters in Chinese subtitles are converted automatically
  (渡辺 → 渡邊). A name needs an entry only when it has look-alikes, such as
  斉藤 / 斎藤, which read differently in Chinese.

### Choosing the languages

A meeting has two languages. Press **S**, open **Languages**, pick
**Language 1** and **Language 2** from the lists, and press **Use these**. The
lists hold Japanese, English, Traditional Chinese (Taiwan) and Simplified
Chinese; the default is Traditional Chinese with Japanese.

The change takes a second or two, needs no restart, and is remembered. The
buttons, keys 1 and 2, voices and the terms editor follow the pair. Language 1
is key 1, and is the language a meeting app (Zoom, Teams) is taken to speak.

Japanese with each of the other three has been tried. For any other
combination the page says it has not been tried yet. To list another language,
add its code to `OFFERED` in `src/echo_subbed/languages.py`.

Traditional and Simplified Chinese are the same spoken language: the
recogniser cannot tell them apart, so the choice decides which characters are
shown and which voice speaks. A term's Simplified spelling is its `zh` spelling
converted, unless the entry gives its own (`zhs: 后藤`).

Languages that are not on the lists work from the command line, and then appear on them:

```bash
uv run echo-subbed --langs en,ja        # same as choosing it in the page
uv run echo-subbed --langs zh,en --app zoom --app-lang en
```

`--langs A,B` wins over the page's saved choice. Known languages: `zh`
(Traditional Chinese), `zhs` (Simplified Chinese), `ja`, `en`, `ko`, `de`,
`fr`, `es`; add more in `src/echo_subbed/languages.py`. Only Traditional
Chinese and Japanese have been measured; Simplified Chinese, English and Korean
were tried on a few synthesised sentences, and German, French and Spanish have
not been tried at all. A term can carry a spelling for any language
(`ko: 경사 하강법`).

### Other options

| Flag | Does |
| --- | --- |
| `--langs A,B` | The meeting's two languages (default: the pair chosen in the page, else `zh,ja`) |
| `--merge-gap SECONDS` | A speaker who resumes within this long extends the same line (default 2; 0 = off) |
| `--asr`, `--mt` | Model ids from Hugging Face, overriding the settings panel |
| `--file`, `--app-file` | Play a recording as the mic or app channel, for testing |
| `--port` | Port for the page (default 8765) |
| `--share` | Let others on the network read the subtitles with an access code |
| `--open` | Open the page in the browser once the app is up |
| `--setup` | Download the default models, then exit |
| `--download` | Allow fetching missing models; otherwise the app never goes online |

## Sharing with colleagues

### Letting others read along

```bash
uv run echo-subbed --share
```

The terminal (and Settings → Sharing) shows an address and a 6-digit code.
Anyone on the same Wi-Fi or office network opens the address in a browser, on a
Mac, Windows PC or phone, and types the code. They get the subtitles and nothing
else: they cannot change modes, voice, models or terms.

- Only one Mac needs to run Echo-subbed; everyone else just needs a browser.
- The code changes each time the app starts. Eight wrong tries lock that device out for a minute.
- macOS may ask whether to allow incoming connections: choose Allow.
- Subtitles cross the local network unencrypted. Use it on a network you trust.

### Installing it on a colleague's Mac

There are two ways, both for Apple Silicon Macs. **`docs/INSTALL.md` is the
full guide** to hand to colleagues: steps, permissions, updating, removing,
troubleshooting. `docs/INSTALL.ja.md` is the same guide in Japanese.

`docs/INSTALL.html` and `docs/INSTALL.ja.html` are the same guides as single
web pages that are easier to read: open one in a browser, or send the file. Each
is self-contained (no internet needed) and shows only the steps for the chosen
way of installing. The pages leave out the section on building the app. When
the guide changes, update all four files.

| | Echo-subbed.app | `install.sh` |
| --- | --- | --- |
| They receive | One zip (about 150 MB) | This folder (GitHub access, or a zip of it) |
| They do | Drag to Applications, approve it once in System Settings | Run `zsh install.sh` in Terminal |
| Starts with | A double-click; an "Echo" item in the menu bar | Double-click `Echo-subbed.command` (a Terminal window) |
| Options | Meeting audio and sharing from the menu | Every command-line flag |
| Updating | Replace the app with a newer zip | `git pull`, then `zsh install.sh` again |

Build the app's zip with `zsh packaging/build_app.sh` (output in `dist/`). The
app is not signed with an Apple developer certificate, so each Mac has to
approve it once. There is no Windows version of the app itself; Windows
colleagues can read along with `--share`.

## How it works

```
microphone ─┐                                             ┌─ browser page (WebSocket)
            ├─ Silero VAD ─ sentence ─ ASR ─ fix terms ─ MT ─┤
meeting app ┘   per channel   cutter    (Qwen3-ASR)   (Hy-MT2) └─ macOS voice (say)
```

- **One sentence at a time.** A sentence closes after a 0.5 s pause, or is cut
  at 8 s. If the same speaker carries on within 2 s, the piece joins the same
  line and the line is translated again in place.
- **Language.** In auto mode the recogniser chooses between Chinese and Japanese
  only. On the app channel the language is fixed.
- **Noise.** Lines that are a filler sound, the terms list read back, or an
  unsure one-character blip are dropped.
- **One thread owns the models.** MLX work all happens on the engine thread;
  audio capture and speech run on their own threads.

| File in `src/echo_subbed/` | Holds |
| --- | --- |
| `server.py` | Command line, audio sources, the engine loop, the page and WebSocket |
| `api.py`, `settings.py` | Settings endpoints; model list, downloads, voices, saved choices |
| `sharing.py` | Access code, read-only viewers, the code-entry page |
| `paths.py` | Where settings, terms and logs live (this folder, or the Library for the .app) |
| `macapp.py` | Echo-subbed.app's entry: menu-bar item, first-start model download |
| `transcript.py` | The session's lines, as Markdown or CSV |
| `pipeline.py` | One sentence in, subtitle events out; joining; noise filters |
| `segmenter.py`, `channels.py` | Sentence cutting from VAD output; several channels and the echo gate |
| `asr.py`, `mt.py` | Wrappers for Qwen3-ASR (mlx-audio) and Hy-MT2 (mlx-lm) |
| `languages.py` | The known languages, the ones the page lists, and what each model and macOS call them |
| `glossary.py`, `textnorm.py` | Terms list and corrections; script conversion, scoring, number highlighting |
| `speech.py` | Speaking with `say`, half-duplex timing, holding speech until a line is final |
| `static/index.html` | The whole page: subtitles, floating window, settings panel |
| `bakeoff.py`, `samples.py` | Used by the scoring scripts in `scripts/` |

`packaging/` holds the PyInstaller recipe and `build_app.sh` for Echo-subbed.app.

Per-sentence timings print in the terminal and append to `logs/timings.jsonl`.
"total" counts from the moment a sentence closed to its translation.

## Development

```bash
uv sync
uv run pytest            # about 100 tests, about a second; needs no models, mic or network
```

The tests cover everything that does not need audio hardware or a model:
sentence cutting, joining, noise filters, the terms list, the settings
endpoints and the WebSocket. Models and macOS tools are replaced by fakes.

To try a change end to end without a microphone, play a recording:

```bash
uv run echo-subbed --file some.wav
```

### Scoring models (Phase 0)

```bash
uv run scripts/fetch_samples.py     # public stand-in clips -> samples/public/
uv run scripts/bakeoff_asr.py       # -> results/asr_summary.md
uv run scripts/bakeoff_mt.py        # -> results/mt_summary.md, mt_rating_sheet.csv
```

Your own recordings go in `samples/own/zh/` or `samples/own/ja/` as an audio
file plus a same-named `.txt` transcript; both scripts pick them up. Compare
other models with `--models <repo-id> ...`. In the ASR table, **forced** gives
the language up front, **auto** lets the model pick any language, and
**auto-pair** lets it pick between Chinese and Japanese only.

Measured on an M4 with 40 clips per language (public stand-in data, not meetings):

| Model | Chinese errors | Japanese errors | Memory |
| --- | --- | --- | --- |
| Qwen3-ASR 1.7B 8-bit (default) | 6.9% | 5.6% | 3.4 GB |
| Qwen3-ASR 0.6B 8-bit | 6.9% | 9.5% | 1.8 GB |

Hy-MT2 1.8B 4-bit translates a short sentence in about 0.3 s and uses 1.3 GB.

### Working in a cloud or Linux session

A session without an Apple Silicon Mac can read, edit and test the code, but
cannot run the app for real.

- **Works:** `uv sync` and `uv run pytest`. Every dependency has a Linux build
  (x86-64, glibc 2.35 or newer), and the Mac-only capture library is skipped
  there. This was checked by resolving the dependencies for Linux, not by
  running on a Linux machine.
- **Does not work:** recognition and translation at useful speed, the
  microphone, app-audio capture, and speech. These need MLX on Apple Silicon,
  macOS permissions, and the `say` command.
- **So:** verify logic changes with tests, using the fakes already in `tests/`,
  and say plainly that mic, app-audio, voice or model behaviour still needs a
  check on a Mac.
- Not in the repository: models, `samples/public/`, `results/`, `logs/`,
  `settings.json`.

## Known limits

- Tested mostly on recordings and synthesised speech; real meetings will differ.
- **Numbers can be mistranslated.** In one test "three hundred thousand dollars" became
  三百萬美元 (three million). Check figures against the original line, which is why it is shown.
- **Speed depends on the chip.** The 1 to 1.7 s per sentence was measured on an
  M4. On a MacBook Air M2 the default recognition model took 1.0 to 5.8 s; the
  small one (Qwen3-ASR 0.6B) took 0.55 to 1.05 s. Figures and advice are in
  `docs/INSTALL.md`, "How fast it is on which Mac".
- On battery with Low Power Mode on, a sentence takes about 3 s instead of 1 to 1.7 s.
- A forced cut at 8 s can split a long sentence; joining repairs most of these.
- Two complete sentences spoken within 2 s become one line.
- The larger models in the settings panel show estimates until someone measures them.
- macOS shows its screen-recording indicator while app audio is captured.

## What it is built on

Qwen3-ASR and Hy-MT2 (Apache 2.0), Silero VAD (MIT), mlx-audio and mlx-lm (MIT),
macloop (MIT), OpenCC data (Apache 2.0), FastAPI (MIT). BlackHole, if you
install it, is GPL-3.0 and is not part of this repository.
