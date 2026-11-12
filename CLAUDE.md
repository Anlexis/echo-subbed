# Echo-subbed

Local, offline, real-time translation between Taiwan Mandarin (Traditional Chinese,
with English terms mixed in) and Japanese. Users: me (reads both) and my supervisor
(Japanese only). Meetings are in person and on Zoom/Teams.

## Constraints
- Runs fully offline on MacBook Air / MacBook Pro M3 (Apple Silicon). No cloud APIs.
- Free, commercially usable licenses only (Apache 2.0 / MIT). No PLaMo for now.
- Keep memory use low (some Macs may have 8–16GB).

## Stack
- Python 3.12, uv for dependencies
- ASR: Qwen3-ASR-1.7B 8-bit via mlx-audio (zh language forced for the Taiwan side;
  pass glossary terms as hotword context). Fallback: Apple SpeechAnalyzer.
- MT: Hy-MT2-1.8B 4-bit via mlx-lm (aidsoid/Hy-MT2-1.8B-MLX-4bit)
- VAD: Silero VAD; close a sentence at ~0.5s pause, force a cut at ~8s
- Backend: FastAPI + WebSocket. Frontend: single-page browser subtitle UI.
- Glossary: glossary.yaml (terms kept in English or mapped to Japanese)

## Phases (build one at a time, don't start the next until I confirm)
0. Bake-off scripts: score ASR and MT models on recordings in samples/
1. In-person subtitles: mic -> VAD -> ASR -> MT -> subtitle UI, 2-language picker
2. Zoom/Teams: capture meeting-app audio (Core Audio process tap) + mic as separate
   channels; channel decides language; floating always-on-top subtitle window
3. Voice: TTS to earphones, then into meetings via BlackHole virtual mic; half-duplex
   to avoid echo
4. Polish: glossary UI, transcripts, minutes, packaging

## Backlog (build one at a time, in this order)
1. DONE, awaiting my test: pause fix. A line is shown at the pause; if the same
   speaker resumes within 2 s it is joined and re-translated in place. Voice waits.
2. DONE (file-based; in-page editor comes with item 3): terms list the user can edit: product names (e.g. Agentic Star) and people's
   names. Japanese names that sound the same can be written with different
   characters (斉藤 / 斎藤), which read differently in Chinese, so each entry needs
   its spelling per language plus "sounds like" variants that get corrected to it.
3. DONE, awaiting my review: settings UI, with a proper design pass: model picker (larger ASR/MT models when
   disk and memory allow, with size/speed/accuracy shown), voice picker (several
   voices per language), and the terms editor. The main reading surface is the
   floating window on a shared screen; keep it minimal and readable from a distance.
4. DONE, awaiting my test (signing + notarization still open): sharing: one-command install + launcher for Mac colleagues; subtitle page
   viewable by others on the office network; unsigned Echo-subbed.app built with
   `packaging/build_app.sh` (guide: docs/INSTALL.md); signed .app later. No Windows port.
5. DONE, awaiting my test: any language pair, not only zh/ja (`--langs`).
6. DONE, awaiting my test: pause-listening button; saved transcript (Zoom/Teams already have one).
7. DONE: install guides say that speed depends on the chip, and what was measured
   on which Mac (M4 24 GB, MacBook Air M2 16 GB).
8. DONE, awaiting my test: language picker in the page: the user picks the
   meeting's two languages from two lists (not from a list of pairs, which
   would grow too long as languages are added). Listed: Japanese, English,
   Traditional Chinese (Taiwan), Simplified Chinese. I can test Japanese with
   each of the other three; other combinations are marked "not tried yet".
   Simplified Chinese is its own choice. Two languages per meeting, not three or more.
9. Output choice in the page: subtitles only, or subtitles + voice.
10. Model recommendation: an instant suggestion from the Mac's chip, memory and
    the chosen languages, with the reason in plain words; plus a "Test on this Mac"
    button that measures the real delay. Most colleagues have a MacBook Air M2, 16 GB.
11. First-run setup screen (languages, output, microphone check, recommended
    model, download) and page text in the reader's language (en, ja, zh-TW, zh-CN).
12. Each reader picks what they read on their own device; join by QR code.
13. Number check: flag a line when the digits in the original and the
    translation disagree.
14. Grey out low-confidence lines.
15. Shared team terms file, so names are right on everyone's Mac.
16. Polite register for Japanese output to customers (Hy-MT2 style prompt).
17. Self-check screen and a "send log" button, so non-IT users can report
    problems without Terminal.
- Parked: Vietnamese (recognition and translation passed a smoke test, but the
  text helpers split Vietnamese words and drop spaces when joining; needs its
  own item and someone who can test it).
- Parked: measure whether Traditional Chinese is more accurate when translated
  to Simplified and converted, than when asked for directly (two samples said yes).
- Parked: signing and notarizing the .app.
- Plan for items 8–10: `~/.claude/plans/1-for-languages-let-s-tender-storm.md`.
- Dropped for now: click-a-word-to-fix in the live page. Fixing needs someone who
  reads the source language; the terms list covers the need.

## Working on this repo
- README.md explains how to run, test and navigate the code; read it first.
- `uv sync`, then `uv run pytest` (no models, mic or network needed). Keep it passing.
- In a cloud or Linux session only the tests can run. Anything touching the mic,
  app audio, voice or the models must be reported as unverified until I try it on a Mac.
- Commit to a branch and open a pull request; don't push to main without asking.

## Conventions
- Show source text next to translation; highlight numbers.
- Target latency: under 2s from sentence end to translation shown.
- Log per-sentence timings (ASR ms, MT ms).
- Write tests for the pipeline pieces that don't need audio hardware.