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

## Conventions
- Show source text next to translation; highlight numbers.
- Target latency: under 2s from sentence end to translation shown.
- Log per-sentence timings (ASR ms, MT ms).
- Write tests for the pipeline pieces that don't need audio hardware.