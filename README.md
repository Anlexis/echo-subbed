# Echo-subbed

**Live subtitles and voice translation between Taiwan Mandarin and Japanese, on your own Mac.**

It listens to the microphone, and optionally to a meeting app such as Zoom or
Teams, and shows each sentence in both languages in a browser page. It can also
speak the translation. Everything runs on the Mac itself: no cloud service
hears the meeting.

![The subtitle page: what was said on the left, its translation on the right](docs/images/subtitle-page.png)

*The subtitle page, playing a test recording. Left: what was said. Right: the
translation. Numbers are highlighted so they can be checked against the original.*

| 🔒 Private | 🗣️ Two languages | ⏱️ Quick | 💻 On a Mac |
| --- | --- | --- | --- |
| Works offline. It goes online only when you ask it to download a model. | Traditional Chinese (with English terms mixed in) and Japanese by default. English and Simplified Chinese can be picked in the page. | On an M4 the translation shows 1 to 1.7 s after a sentence ends. [Older chips are slower.](#known-limits) | An Apple Silicon Mac, about 3.5 GB of disk and about 5 GB of free memory. |

**Contents:**
[In one picture](#in-one-picture) ·
[Quick start](#quick-start) ·
[Ways to use it](#ways-to-use-it) ·
[In the page](#in-the-page) ·
[Command-line options](#command-line-options) ·
[Installing for colleagues](#installing-it-on-a-colleagues-mac) ·
[Status](#status) ·
[Known limits](#known-limits) ·
[For developers](#for-developers)

`CLAUDE.md` holds the project's constraints, the build order and the backlog.
Read it before changing anything.

## In one picture

```mermaid
flowchart LR
    mic(["🎤 Microphone"]) --> cut
    app(["💻 Zoom or Teams<br/>(optional)"]) --> cut
    cut["Cut into<br/>sentences"] --> asr["Recognise<br/>the speech"]
    asr --> mt["Translate"]
    mt --> page(["🖥️ Subtitle page<br/>in the browser"])
    mt --> voice(["🔊 Voice<br/>(optional)"])
```

A sentence closes when the speaker pauses for half a second. It is then
recognised, translated and shown, with the original next to the translation.

## Quick start

### What you need

| You need | Notes |
| --- | --- |
| An Apple Silicon Mac (M-series) | The models run on MLX. Developed on an M4 with 24 GB; the target is an M3 MacBook Air or Pro. |
| [uv](https://docs.astral.sh/uv/) | `brew install uv`. It installs Python 3.12 and every dependency. |
| Disk and memory | About 3.5 GB of disk for the default models, and about 5 GB of free memory. |
| Chrome or Edge | For the floating window. Safari shows the page but cannot float it. |
| Optional | `ffmpeg` to play non-WAV recordings with `--file`; BlackHole to speak into a meeting. |

### Three steps

**1. Get the code and the models** (first time only):

```bash
git clone git@github.com:Anlexis/echo-subbed.git
cd echo-subbed
uv sync
uv run echo-subbed --download     # first run only: fetches the models (about 3.5 GB)
```

**2. Open http://127.0.0.1:8765 and speak.**

**3. Later runs need no network:**

```bash
uv run echo-subbed
```

> [!IMPORTANT]
> The first run asks for microphone permission for the app it was started from
> (Terminal or Visual Studio Code). Without it macOS delivers silence and
> nothing appears.

> [!TIP]
> Setting it up for someone who does not use Terminal? See
> [Installing it on a colleague's Mac](#installing-it-on-a-colleagues-mac).

## Ways to use it

| I want | Start it with | Details |
| --- | --- | --- |
| 🗣️ Subtitles for people in the same room | `uv run echo-subbed` | [In person](#in-person) |
| 💻 Subtitles for a Zoom or Teams meeting | `uv run echo-subbed --app zoom` | [Zoom or Teams](#zoom-or-teams) |
| 🔊 The translation spoken aloud | `uv run echo-subbed --speak "MacBook Air Speakers"` | [Voice](#voice) |
| 📱 Colleagues reading along on their own screens | `uv run echo-subbed --share` | [Letting others read along](#letting-others-read-along) |
| 🌐 Languages other than Chinese and Japanese | Press <kbd>S</kbd> in the page, then **Languages** | [Choosing the languages](#choosing-the-languages) |

Flags can be combined, for example `uv run echo-subbed --app zoom --speak ja="AirPods"`.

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

```mermaid
flowchart LR
    mic(["🎤 Your microphone"]) -- "language detected<br/>automatically" --> echo["Echo-subbed"]
    app(["💻 Zoom or Teams audio"]) -- "taken as Chinese" --> echo
    echo --> page(["🖥️ Subtitles for<br/>both channels"])
```

> [!IMPORTANT]
> **One-time permission:** System Settings → Privacy & Security → Screen &
> System Audio Recording, for the app you start it from. Quit and reopen that app.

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

What the last command does:

```mermaid
flowchart LR
    zh(["Someone speaks<br/>Chinese"]) --> ja_voice["Japanese voice"]
    ja_voice -- "--speak ja=AirPods" --> ears(["🎧 AirPods"])
    ja(["Someone speaks<br/>Japanese"]) --> zh_voice["Chinese voice"]
    zh_voice -- "--speak zh=BlackHole 2ch" --> hole(["BlackHole 2ch"])
    hole --> meeting(["💻 Zoom or Teams<br/>hears it as the microphone"])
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

### Letting others read along

```bash
uv run echo-subbed --share
```

```mermaid
flowchart LR
    host["💻 One Mac runs<br/>Echo-subbed --share"] -- "address +<br/>6-digit code" --> net(("Same Wi-Fi or<br/>office network"))
    net --> mac(["Mac browser"])
    net --> pc(["Windows PC browser"])
    net --> phone(["📱 Phone browser"])
```

The terminal (and Settings → Sharing) shows an address and a 6-digit code.
Anyone on the same Wi-Fi or office network opens the address in a browser, on a
Mac, Windows PC or phone, and types the code. They get the subtitles and nothing
else: they cannot change modes, voice, models or terms.

- Only one Mac needs to run Echo-subbed; everyone else just needs a browser.
- The code changes each time the app starts. Eight wrong tries lock that device out for a minute.
- macOS may ask whether to allow incoming connections: choose Allow.

> [!WARNING]
> Subtitles cross the local network unencrypted. Use it on a network you trust.

## In the page

### Keys

| Key | Does |
| --- | --- |
| <kbd>0</kbd> | Auto-detect which of the meeting's two languages is spoken into the mic |
| <kbd>1</kbd> | Lock the mic to the first language (shows the second) |
| <kbd>2</kbd> | Lock the mic to the second language (shows the first) |
| <kbd>P</kbd> | Pause or resume listening (for a private aside) |
| <kbd>F</kbd> | Floating always-on-top subtitle window |
| <kbd>V</kbd> | Voice on or off (when an output is set) |
| <kbd>S</kbd> | Settings |
| <kbd>+</kbd> / <kbd>-</kbd> | Text size |

### Settings panel

Press <kbd>S</kbd>. Choices are kept in `settings.json`; command-line flags win when given.

<img src="docs/images/settings-terms.png" alt="The settings panel, open on the Terms and names tab" width="760">

| Tab | What you do there |
| --- | --- |
| **Languages** | Pick the meeting's two languages. See [Choosing the languages](#choosing-the-languages). |
| **Terms & names** | Add, edit and remove entries; saved as you type. See [Terms and names](#terms-and-names). |
| **Voice** | Per language, the output and the voice. |
| **Models** | Switch between downloaded models, or download a larger one. Each shows download size, memory needed, and measured accuracy where available. |
| **Display** | Subtitle text size. |
| **Sharing** | The address and code for people reading along. |
| **Transcript** | Download everything shown so far, in both languages, as Markdown or a spreadsheet file; or clear it. It lives in memory only and is never written to disk unless you download it. |

### Choosing the languages

A meeting has two languages. Press <kbd>S</kbd>, open **Languages**, pick
**Language 1** and **Language 2** from the lists, and press **Use these**. The
lists hold Japanese, English, Traditional Chinese (Taiwan) and Simplified
Chinese; the default is Traditional Chinese with Japanese.

Which combinations have been tried:

| | Japanese | English | Traditional Chinese | Simplified Chinese |
| --- | :---: | :---: | :---: | :---: |
| **Japanese** | | ✅ | ✅ | ✅ |
| **English** | ✅ | | 🟡 | 🟡 |
| **Traditional Chinese** | ✅ | 🟡 | | ✖️ |
| **Simplified Chinese** | ✅ | 🟡 | ✖️ | |

✅ tried · 🟡 can be chosen, and the page says it has not been tried yet ·
✖️ cannot be chosen: they are the same spoken language

- The change takes a second or two, needs no restart, and is remembered.
- The buttons, keys 1 and 2, voices and the terms editor follow the pair.
- Language 1 is key 1, and is the language a meeting app (Zoom, Teams) is taken to speak.
- To list another language, add its code to `OFFERED` in `src/echo_subbed/languages.py`.

Traditional and Simplified Chinese are the same spoken language: the
recogniser cannot tell them apart, so the choice decides which characters are
shown and which voice speaks. A term's Simplified spelling is its `zh` spelling
converted, unless the entry gives its own (`zhs: 后藤`).

Languages that are not on the lists work from the command line, and then appear on them:

```bash
uv run echo-subbed --langs en,ja        # same as choosing it in the page
uv run echo-subbed --langs zh,en --app zoom --app-lang en
```

`--langs A,B` wins over the page's saved choice. The known languages:

| Code | Language | In the page's lists | How far it has been tested |
| --- | --- | :---: | --- |
| `zh` | Traditional Chinese | ✅ | Measured |
| `ja` | Japanese | ✅ | Measured |
| `zhs` | Simplified Chinese | ✅ | Tried on a few synthesised sentences |
| `en` | English | ✅ | Tried on a few synthesised sentences |
| `ko` | Korean | | Tried on a few synthesised sentences |
| `de`, `fr`, `es` | German, French, Spanish | | Not tried at all |

Add more in `src/echo_subbed/languages.py`. A term can carry a spelling for any
language (`ko: 경사 하강법`).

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

With those two entries:

| The recogniser writes | Chinese subtitles show | Japanese subtitles show |
| --- | --- | --- |
| エージェンティックスター | Agentic Star | Agentic Star |
| 斎藤, 齋藤 or さいとう | 齊藤 | 斉藤 |

- Recognition is nudged toward the listed spelling, anything on `sounds_like` is
  corrected to it, and translation is told how to render it.
- Japanese-form characters in Chinese subtitles are converted automatically
  (渡辺 → 渡邊). A name needs an entry only when it has look-alikes, such as
  斉藤 / 斎藤, which read differently in Chinese.

## Command-line options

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

The flags for [microphones](#in-person), [meeting apps](#zoom-or-teams) and
[voice](#voice) are shown in their sections above.

## Installing it on a colleague's Mac

There are two ways, both for Apple Silicon Macs. **`docs/INSTALL.md` is the
full guide** to hand to colleagues: steps, permissions, updating, removing,
troubleshooting. `docs/INSTALL.ja.md` is the same guide in Japanese.

| | Echo-subbed.app | `install.sh` |
| --- | --- | --- |
| They receive | One zip (about 150 MB) | This folder (GitHub access, or a zip of it) |
| They do | Drag to Applications, approve it once in System Settings | Run `zsh install.sh` in Terminal |
| Starts with | A double-click; an "Echo" item in the menu bar | Double-click `Echo-subbed.command` (a Terminal window) |
| Options | Meeting audio and sharing from the menu | Every command-line flag |
| Updating | Replace the app with a newer zip | `git pull`, then `zsh install.sh` again |

- Build the app's zip with `zsh packaging/build_app.sh` (output in `dist/`).
- The app is not signed with an Apple developer certificate, so each Mac has to
  approve it once.
- There is no Windows version of the app itself; Windows colleagues can
  [read along](#letting-others-read-along) with `--share`.

`docs/INSTALL.html` and `docs/INSTALL.ja.html` are the same guides as single
web pages that are easier to read: open one in a browser, or send the file. Each
is self-contained (no internet needed) and shows only the steps for the chosen
way of installing. The pages leave out the section on building the app. When
the guide changes, update all four files.

## Status

✅ done and used for real · 🟡 built, not yet fully tested

| | Part | State |
| :---: | --- | --- |
| ✅ | Phase 0: scripts that score ASR and MT models | Done |
| ✅ | Phase 1: in-person subtitles from the microphone | Done, used in real conversation |
| ✅ | Phase 2: Zoom/Teams audio as a second channel, floating window | Done, confirmed on a real meeting app |
| 🟡 | Phase 3: spoken translations | Built; speaking into a meeting through BlackHole is untested |
| 🟡 | Joining sentences split by a pause | Built; tested on recordings only |
| 🟡 | Terms and names list | Built; tested on synthesised speech only |
| 🟡 | Settings panel (terms, voice, models, display) | Built; model download and voice preview untested |
| 🟡 | Sharing: read-along over the network, installer for colleagues | Built; installer tested on a fresh copy on one Mac only |
| 🟡 | Echo-subbed.app (double-click, no terminal; unsigned) | Built; see `docs/INSTALL.md` for what was and was not tested |
| 🟡 | Pause button, downloadable transcript | Built; tested on recordings |
| 🟡 | Other language pairs (`--langs`) | Built; only Chinese and Japanese are measured |
| 🟡 | Choosing the two languages in the page; Simplified Chinese | Built; tested on synthesised speech only |

## Known limits

> [!WARNING]
> **Numbers can be mistranslated.** In one test "three hundred thousand dollars"
> became 三百萬美元 (three million). Check figures against the original line,
> which is why it is shown.

**Speed depends on the chip.** Figures and advice are in `docs/INSTALL.md`,
"How fast it is on which Mac".

| Mac | Recognition model | Measured |
| --- | --- | --- |
| M4, 24 GB | Qwen3-ASR 1.7B (the default) | 1 to 1.7 s per sentence, recognition and translation together |
| MacBook Air M2, 16 GB | Qwen3-ASR 1.7B (the default) | Recognition alone took 1.0 to 5.8 s |
| MacBook Air M2, 16 GB | Qwen3-ASR 0.6B (the small one) | Recognition alone took 0.55 to 1.05 s |

- On battery with Low Power Mode on, a sentence takes about 3 s instead of 1 to 1.7 s.
- Tested mostly on recordings and synthesised speech; real meetings will differ.
- A forced cut at 8 s can split a long sentence; joining repairs most of these.
- Two complete sentences spoken within 2 s become one line.
- The larger models in the settings panel show estimates until someone measures them.
- macOS shows its screen-recording indicator while app audio is captured.

## For developers

### How it works

```mermaid
flowchart LR
    mic(["Microphone"]) --> seg
    app(["Meeting app"]) --> seg
    seg["Cut into sentences<br/>(Silero VAD,<br/>per channel)<br/><br/>segmenter.py<br/>channels.py"] --> asr
    subgraph pipeline["pipeline.py"]
        asr["Recognise<br/>(Qwen3-ASR)<br/><br/>asr.py"] --> fix["Fix terms<br/><br/>glossary.py<br/>textnorm.py"]
        fix --> mt["Translate<br/>(Hy-MT2)<br/><br/>mt.py"]
    end
    mt --> page["Browser page<br/>(WebSocket)<br/><br/>server.py<br/>static/index.html"]
    mt --> say["macOS voice<br/>(say)<br/><br/>speech.py"]
```

Each box names the step, what does it in brackets, and the file in
`src/echo_subbed/` that holds it.

What happens to one sentence:

```mermaid
flowchart LR
    speak(["Someone<br/>is speaking"]) -- "a pause of 0.5 s,<br/>or 8 s without one" --> show["The sentence closes:<br/>recognised,<br/>translated, shown"]
    show -- "same speaker<br/>carries on<br/>within 2 s" --> join["Joins the same line,<br/>which is translated<br/>again in place"]
    show -- "nothing more<br/>within 2 s" --> final(["The line is final:<br/>the voice speaks it"])
    join -- "nothing more<br/>within 2 s" --> final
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

### Where things are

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

- `packaging/` holds the PyInstaller recipe and `build_app.sh` for Echo-subbed.app.
- Per-sentence timings print in the terminal and append to `logs/timings.jsonl`.
  "total" counts from the moment a sentence closed to its translation.
- The pictures in `docs/images/` are captures of the real page playing
  synthesised speech. Retake them when the page's look changes.

### Development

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

<details>
<summary><b>Scoring models (Phase 0)</b></summary>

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

</details>

<details>
<summary><b>Working in a cloud or Linux session</b></summary>

A session without an Apple Silicon Mac can read, edit and test the code, but
cannot run the app for real.

| | |
| --- | --- |
| ✅ **Works** | `uv sync` and `uv run pytest`. Every dependency has a Linux build (x86-64, glibc 2.35 or newer), and the Mac-only capture library is skipped there. This was checked by resolving the dependencies for Linux, not by running on a Linux machine. |
| ✖️ **Does not work** | Recognition and translation at useful speed, the microphone, app-audio capture, and speech. These need MLX on Apple Silicon, macOS permissions, and the `say` command. |
| **So** | Verify logic changes with tests, using the fakes already in `tests/`, and say plainly that mic, app-audio, voice or model behaviour still needs a check on a Mac. |
| **Not in the repository** | Models, `samples/public/`, `results/`, `logs/`, `settings.json`. |

</details>

## What it is built on

| Part | Used for | Licence |
| --- | --- | --- |
| Qwen3-ASR | Speech recognition | Apache 2.0 |
| Hy-MT2 | Translation | Apache 2.0 |
| Silero VAD | Hearing where speech starts and stops | MIT |
| mlx-audio, mlx-lm | Running the models on Apple Silicon | MIT |
| macloop | Capturing a meeting app's audio | MIT |
| OpenCC data | Converting between Traditional, Simplified and Japanese character forms | Apache 2.0 |
| FastAPI | The page and its WebSocket | MIT |

BlackHole, if you install it, is GPL-3.0 and is not part of this repository.
