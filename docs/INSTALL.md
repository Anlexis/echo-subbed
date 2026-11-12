# Installing Echo-subbed

English | [日本語](INSTALL.ja.md)

Echo-subbed shows live subtitles and translations for a meeting. It runs
entirely on your Mac: no audio or text is sent anywhere.

This guide covers both ways to install it, how to update and remove it, and
what to do when something does not work. The last part is for whoever builds
the app for others.

## Which way should I use?

| | **A. The app** | **B. The installer script** |
| --- | --- | --- |
| Best for | Most people | People comfortable with Terminal, or who change the code |
| You receive | `Echo-subbed-x.y.z.zip` (about 150 MB) | The project folder |
| Install | Drag to Applications, approve once | One command in Terminal |
| Start | Double-click the app | Double-click `Echo-subbed.command` |
| While running | An **Echo** item in the menu bar | A Terminal window |
| Options | Meeting audio and sharing, from the menu | Every option, as command-line flags |

Both use the same models and can be installed on the same Mac. The models are
downloaded once and shared.

## What you need

- A Mac with Apple Silicon (M1, M2, M3, M4 or later). Intel Macs do not work.
- macOS 14 or later for the installer script. The app needs the macOS version
  it was built on or later; the person who sent it will tell you (see
  [Building the app](#building-the-app)).
- 16 GB of memory is comfortable. With 8 GB, close other apps first: the models
  use about 5 GB.
- About 6 GB of free disk.
- Speed depends on the chip, not only on memory: see
  [How fast it is on which Mac](#how-fast-it-is-on-which-mac).
- Internet for the first start only, to download the models (about 3.5 GB).
  After that it works offline.
- Chrome or Edge, for the floating always-on-top subtitle window. Safari shows
  the page but cannot float it.

### How fast it is on which Mac

The aim is a translation within 2 seconds of the end of a sentence. Whether a
Mac reaches that depends mostly on its chip. Two Macs have been measured:

| Mac | Recognition model | Recognition | Translation |
| --- | --- | --- | --- |
| M4, 24 GB | Qwen3-ASR 1.7B (the default) | 1 to 1.7 s for both steps together | |
| MacBook Air M2, 16 GB | Qwen3-ASR 1.7B (the default) | 1.0 to 5.8 s | 0.5 to 2.3 s |
| MacBook Air M2, 16 GB | Qwen3-ASR 0.6B (the small one) | 0.55 to 1.05 s | 0.5 to 2.3 s |

- **On an M1 or M2, use the small recognition model.** Press **S** in the page,
  open **Models**, download **Qwen3-ASR 0.6B** (1 GB) and choose **Use**. The
  default model is too slow there. The small model makes more mistakes in
  Japanese (9.5% of characters wrong against 5.6% in this project's test) and
  about the same in Chinese.
- M1 and M3 have not been measured. Expect an M1 to behave like the M2 or
  slower, and an M3 to fall between the M2 and the M4.
- Memory on the M2: the default models together used 3.7 GB at their peak; the
  small recognition model alone used 1.0 GB after loading.
- The M2 figures come from one synthesised sentence of about 6 seconds per
  language, on 2026-11-12, plugged in. The M4 figures come from 40 public clips
  per language. Real meetings will differ.

## A. The app

### Install

1. Double-click `Echo-subbed-x.y.z.zip` to unpack it.
2. Drag **Echo-subbed** into your **Applications** folder. Do not run it from
   Downloads.
3. Double-click it. macOS refuses the first time, with a message that it
   "could not verify" the app. This is expected: the app is not signed with a
   paid Apple developer certificate. Click **Done**.
4. Open **System Settings → Privacy & Security**, scroll down to **Security**,
   and click **Open Anyway** next to the line about Echo-subbed. Confirm with
   your password or Touch ID.
5. Double-click the app again and choose **Open**. From now on it opens
   normally.

On macOS 14 the shorter way also works: right-click the app, choose **Open**,
then **Open**.

If your Mac is managed by your company and **Open Anyway** does not appear, IT
has blocked unsigned apps. Use way B, or ask IT.

### First start

- **Echo** appears in the menu bar and the subtitle page opens in your browser.
- The page shows *Downloading models (first start only): 1.2 of 3.5 GB*. This
  takes a few minutes to half an hour depending on the connection. You can
  leave it; if you quit, it continues next time.
- macOS asks to let Echo-subbed use the **microphone**. Choose **Allow**. If
  you choose Don't Allow, nothing is ever recognised and no error is shown;
  fix it in System Settings → Privacy & Security → Microphone.
- When the page says *Listening*, speak.

### The menu

Click **Echo** in the menu bar.

| Item | Does |
| --- | --- |
| Open subtitles | Opens the page again if you closed it |
| Meeting audio | **Off**, **Zoom** or **Microsoft Teams**: also subtitle what the meeting app plays |
| Share on this network | Lets others read along in a browser; the address and code appear below it |
| Open settings folder | The folder with your terms list and settings |
| Show log | What the app has been doing, for troubleshooting |
| Restart | Starts again, for example after starting Zoom |
| Quit Echo-subbed | Stops listening and closes |

Changing **Meeting audio** or **Share** restarts the app, which takes a few
seconds. The choice is remembered.

Everything else is in the page: press **S** for settings. That is where you
choose the meeting's two languages (any two of Japanese, English, Traditional
Chinese and Simplified Chinese), and set voices, models, terms, text size and
the transcript. The keys are listed in `README.md`.

### Zoom or Teams audio

1. Start Zoom or Teams first.
2. Choose **Echo → Meeting audio → Zoom** (or Microsoft Teams).
3. The first time, macOS asks for permission to record audio. Allow it. If the
   page shows a message about *Screen & System Audio Recording*, open System
   Settings → Privacy & Security → Screen & System Audio Recording, turn on
   Echo-subbed, then choose **Echo → Restart**.

Use headphones, or the microphone also hears the meeting.

### Where the app keeps things

| What | Where |
| --- | --- |
| Terms list, settings | `~/Library/Application Support/Echo-subbed/` |
| Log | `~/Library/Logs/Echo-subbed/echo-subbed.log` |
| Models | `~/.cache/huggingface/hub/` |

### Update

Quit the app, drag the new version into Applications, and choose **Replace**.
Your terms, settings and models are kept.

Because the app is unsigned, macOS treats each new version as a new app: you
approve it again with **Open Anyway**, and it asks again for the microphone
(and meeting audio). If macOS does not ask and nothing is recognised, turn
Echo-subbed off and on again in System Settings → Privacy & Security →
Microphone.

### Remove

1. Quit the app and drag it from Applications to the Trash.
2. Optional, to remove your terms and settings:
   `rm -rf ~/Library/Application\ Support/Echo-subbed ~/Library/Logs/Echo-subbed`
3. Optional, to free the 3.5 GB of models (skip this if you also use way B):
   `rm -rf ~/.cache/huggingface/hub/models--mlx-community--Qwen3-ASR-1.7B-8bit ~/.cache/huggingface/hub/models--aidsoid--Hy-MT2-1.8B-MLX-4bit ~/.cache/huggingface/hub/models--mlx-community--silero-vad`

### Options the menu does not have

A language that is not on the page's lists, a specific microphone, speaking
into a meeting and the rest are command-line options. The app accepts all of them from Terminal:

```bash
/Applications/Echo-subbed.app/Contents/MacOS/Echo-subbed --langs en,ko
/Applications/Echo-subbed.app/Contents/MacOS/Echo-subbed --list-devices
```

`README.md` lists every option.

## B. The installer script

### Install

1. Get the project folder: `git clone git@github.com:Anlexis/echo-subbed.git`,
   or unpack the zip of the folder you were sent.
2. Open **Terminal**, type `cd ` (with the space), drag the folder into the
   window, and press Return.
3. Run:

   ```bash
   zsh install.sh
   ```

It checks the Mac (chip, macOS version, memory, free disk), installs
[uv](https://docs.astral.sh/uv/) if missing, installs the packages, downloads
the models (about 3.5 GB, the slow step), and creates **Echo-subbed.command**
in the folder.

If it stops, for example because the connection dropped, run it again. It
skips what is done and the download continues where it stopped.

To only check whether a Mac is ready, without installing anything:

```bash
zsh install.sh --check
```

### Start

Double-click **Echo-subbed.command**. A Terminal window opens and the subtitle
page opens in the browser. Close the Terminal window to stop.

The first time, macOS asks to let **Terminal** use the microphone. Choose Allow.

To always start with the same options, open `Echo-subbed.command` in a text
editor and add them to the last line, for example `--app zoom` or `--share`.
The installer never overwrites this file once it exists. Or start it from
Terminal with any option in `README.md`:

```bash
uv run echo-subbed --app zoom --share
```

For Zoom or Teams audio, the permission goes to Terminal: System Settings →
Privacy & Security → Screen & System Audio Recording → Terminal, then quit and
reopen Terminal.

### Update

```bash
git pull
zsh install.sh
```

### Remove

```bash
zsh install.sh --uninstall
```

This removes the packages and the launcher from the folder, and prints the
commands to delete the models if you want the disk space back. Your terms list
and settings are left alone. Then delete the folder.

## Troubleshooting

| What you see | What to do |
| --- | --- |
| "Apple could not verify Echo-subbed…" | Expected the first time. Follow steps 3 to 5 under [Install](#install). |
| "Echo-subbed is damaged and can't be opened" | The zip was unpacked by something other than Finder, or changed in transit. Ask for the zip again, or run `xattr -dr com.apple.quarantine /Applications/Echo-subbed.app` in Terminal. |
| No **Echo** in the menu bar | The menu bar is full (common on MacBooks with a notch). Quit another menu-bar app, or use the browser page, which works without it. |
| Page says *Downloading models* and the numbers do not move | Check the internet connection. Choose **Echo → Restart**; it continues. |
| Page says *Could not download…* | Same: check the connection, then **Echo → Restart**. |
| Page says *Listening* but nothing appears when you speak | Microphone permission. System Settings → Privacy & Security → Microphone: turn on Echo-subbed (way A) or Terminal (way B), then restart. |
| *No running app matches "zoom"* | Start Zoom or Teams first, then **Echo → Restart**. |
| A message about *Screen & System Audio Recording* | See [Zoom or Teams audio](#zoom-or-teams-audio). |
| The page does not open | Go to http://127.0.0.1:8765 yourself. If that fails, look at **Echo → Show log**. |
| Subtitles are slow (3 s or more) | On an M1 or M2, switch to the small recognition model: see [How fast it is on which Mac](#how-fast-it-is-on-which-mac). Low Power Mode also slows the models: plug in, or turn it off in System Settings → Battery. |
| The app will not start at all | From Terminal, run `/Applications/Echo-subbed.app/Contents/MacOS/Echo-subbed --list-devices` and send the output, with the log, to whoever gave you the app. |

## Building the app

For whoever makes the zip for others. On an Apple Silicon Mac, in the project
folder:

```bash
zsh packaging/build_app.sh
```

It takes about four minutes and writes:

- `dist/Echo-subbed.app`
- `dist/Echo-subbed-<version>.zip`, the file to send. The version comes from
  `pyproject.toml`.

Send the zip by AirDrop, a shared drive or chat. Do not re-zip it with other
tools: the build uses `ditto`, which keeps the signature and internal links
intact.

### Things to know before sending it

- **macOS version.** MLX, the library that runs the models, ships a separate
  build for each macOS release, and the build bundles the one for the Mac it
  runs on. An app built on macOS 15 runs on macOS 15 and later, not on 14.
  The build prints the minimum at the end (`Needs: macOS …`). Build on the
  oldest macOS your colleagues use.
- **Not signed.** The app is signed "ad hoc", which lets it run on Apple
  Silicon but does not identify a developer. That is why each Mac approves it
  once, and why macOS asks for permissions again after each update. A
  Developer ID certificate from the Apple Developer Program, plus
  notarization, removes both; `build_app.sh` is where that would be added.
- **Models are not inside.** The app is about 360 MB; the 3.5 GB of models are
  downloaded on first start. The first start therefore needs internet.
- **The starter terms list** is the repository's `glossary.yaml` at build
  time. Check it holds nothing you would not send to colleagues.

### How it is put together

| File | Role |
| --- | --- |
| `packaging/Echo-subbed.spec` | PyInstaller recipe: what goes in, the permission texts macOS shows |
| `packaging/launcher.py` | The script PyInstaller freezes |
| `packaging/build_app.sh` | Build, check, sign ad hoc, zip |
| `src/echo_subbed/macapp.py` | Menu-bar item, log file, first-start download |
| `src/echo_subbed/paths.py` | Sends settings and terms to the Library when running as the app |

The build leaves out the packages only the model-scoring scripts use
(`datasets`, `pandas`, `pyarrow`, `sacrebleu`). The scoring scripts therefore
run from the repository only.

After building, `build_app.sh` checks that MLX's Metal shader file
(`mlx.metallib`) sits beside the `libmlx.dylib` in the bundle and stops if it
does not: without it the app starts and then fails on the first sentence.

### What has been tested

On one Mac (MacBook Air M2, 16 GB, macOS 15.7), on 2026-11-12:

- The build, and that the zip unpacks with its signature intact.
- The app's first start: it downloaded the models (3.3 GB, about four
  minutes on that connection), then recognised and translated a Japanese
  recording played in with `--file`.
- The unpacked copy from the zip doing the same, offline.
- The settings page's data (models, voices, terms) served from the app.
- Quitting the app the standard way.
- Command-line options given to the app's binary (`--help`, `--list-devices`).
- `install.sh`: `--check`, a full install with the models already present,
  the installed command translating the same recording, and `--uninstall`.

Not tested yet. Treat these as unknown until someone tries them:

- **Approving the app on another Mac** (the "could not verify" steps). The
  steps above are Apple's documented behaviour, not something seen with this app.
- **The live microphone in the app**, including the permission question.
- **Zoom or Teams audio from the app**, and which permission macOS asks for.
- **Clicking the menu items** (Meeting audio, Share, Restart). The page and the
  quit path were exercised; the menu itself was never clicked.
- An M3 or M4 Mac, a Mac with 8 GB, and macOS 26.
- `install.sh` on a Mac with no uv and no models.
- Replacing an older version of the app with a newer one.
