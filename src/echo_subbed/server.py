"""Phase 1: microphone -> VAD -> ASR -> translation -> browser subtitles.

Run:  uv run echo-subbed          then open http://127.0.0.1:8765
Keys in the page: 0 = auto-detect, 1 = Chinese speaker, 2 = Japanese speaker.
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import os
import queue
import threading
import time
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import numpy as np
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse

from .pipeline import MODES, Interpreter
from .segmenter import FRAME, SAMPLE_RATE, Segmenter

log = logging.getLogger("echo_subbed")
STATIC = Path(__file__).parent / "static"
Block = tuple[np.ndarray, float]  # audio, time.monotonic() when its last sample was captured


class Hub:
    """Fans events out to every open page and replays recent ones to new pages."""

    def __init__(self, history: int = 200):
        self.clients: set[WebSocket] = set()
        self.sentences: deque[dict] = deque(maxlen=history)
        self.status = {"type": "status", "state": "loading", "mode": "auto", "detail": ""}
        self.loop: asyncio.AbstractEventLoop | None = None

    def emit(self, event: dict) -> None:
        """Safe to call from the worker thread."""
        if self.loop and not self.loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.broadcast(event), self.loop)

    def remember(self, event: dict) -> None:
        if event["type"] == "status":
            self.status = {**self.status, **event}
        elif event["type"] == "source":
            self.sentences.append({"source": event, "translation": None})
        elif event["type"] == "translation":
            for s in reversed(self.sentences):
                if s["source"]["id"] == event["id"]:
                    s["translation"] = event
                    break

    async def broadcast(self, event: dict) -> None:
        self.remember(event)
        for ws in list(self.clients):
            try:
                await ws.send_json(event)
            except Exception:
                self.clients.discard(ws)


def mic_blocks(device: int | str | None, stop: threading.Event) -> Iterator[Block]:
    import sounddevice as sd

    q: queue.Queue[Block] = queue.Queue()

    def callback(indata, frames, time_info, status):
        if status:
            log.warning("mic: %s", status)
        q.put((indata[:, 0].copy(), time.monotonic()))

    with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                        blocksize=FRAME, device=device, callback=callback):
        while not stop.is_set():
            try:
                yield q.get(timeout=0.2)
            except queue.Empty:
                continue


def file_blocks(path: str, stop: threading.Event, realtime: bool = True) -> Iterator[Block]:
    """Play an audio file as if it were the microphone (for testing without one)."""
    from .asr import load_audio

    wav = np.concatenate([load_audio(path), np.zeros(SAMPLE_RATE, dtype=np.float32)])
    start = time.monotonic()
    for i in range(0, len(wav) - FRAME + 1, FRAME):
        if stop.is_set():
            return
        due = start + (i + FRAME) / SAMPLE_RATE
        if realtime:
            time.sleep(max(0.0, due - time.monotonic()))
        yield wav[i : i + FRAME], due if realtime else time.monotonic()


@dataclass
class Config:
    asr: str = "mlx-community/Qwen3-ASR-1.7B-8bit"
    mt: str = "aidsoid/Hy-MT2-1.8B-MLX-4bit"
    glossary: Path = Path("glossary.yaml")
    device: int | str | None = None
    file: str | None = None
    timing_log: Path | None = Path("logs/timings.jsonl")


class Engine(threading.Thread):
    """Owns the models and the audio loop. Everything MLX runs on this one thread."""

    def __init__(self, hub: Hub, cfg: Config):
        super().__init__(daemon=True, name="engine")
        self.hub, self.cfg = hub, cfg
        self.mode = "auto"
        self.stop_event = threading.Event()
        self.interpreter: Interpreter | None = None

    def set_mode(self, mode: str) -> None:
        if mode not in MODES:
            return
        self.mode = mode
        if self.interpreter:
            self.interpreter.mode = mode
        self.hub.emit({"type": "status", "mode": mode})

    def run(self) -> None:
        try:
            self._run()
        except Exception as exc:  # show the failure in the page instead of dying silently
            log.exception("engine stopped")
            detail = f"{type(exc).__name__}: {exc}"
            if os.environ.get("HF_HUB_OFFLINE") == "1" and "offline" in detail.lower():
                detail = "A model is not on this Mac yet. Run once with --download while online."
            self.hub.emit({"type": "status", "state": "error", "detail": detail})

    def _load(self) -> tuple:
        from .asr import QwenAsr
        from .glossary import Glossary
        from .mt import HyMt
        from .segmenter import SileroVad

        cfg = self.cfg
        self.hub.emit({"type": "status", "state": "loading", "detail": "Loading models…"})
        vad = SileroVad()
        asr = QwenAsr(cfg.asr)
        mt = HyMt(cfg.mt)
        glossary = Glossary.load(cfg.glossary) if cfg.glossary.exists() else Glossary()
        # Warm up so the first real sentence is not slow.
        asr.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), lang="zh")
        mt.translate("你好", "zh", "ja")
        if cfg.timing_log:
            cfg.timing_log.parent.mkdir(parents=True, exist_ok=True)
        self.interpreter = Interpreter(asr, mt, glossary, self.mode, cfg.timing_log)
        log.info("models ready (%d glossary terms)", len(glossary.terms))
        return vad, self.interpreter

    def _run(self) -> None:
        vad, interpreter = self._load()
        cfg, hub = self.cfg, self.hub
        blocks = file_blocks(cfg.file, self.stop_event) if cfg.file else mic_blocks(cfg.device, self.stop_event)
        seg = Segmenter()
        buf = np.zeros(0, dtype=np.float32)
        hub.emit({"type": "status", "state": "listening", "detail": ""})
        for audio, captured in blocks:
            buf = np.concatenate([buf, audio]) if buf.size else audio
            while len(buf) >= FRAME:
                frame, buf = buf[:FRAME], buf[FRAME:]
                was_speaking = seg.in_speech
                sentences = seg.push(frame, vad.prob(frame))
                for sentence in sentences:
                    hub.emit({"type": "status", "state": "translating"})
                    interpreter.handle(sentence, hub.emit, (time.monotonic() - captured) * 1000)
                if sentences or seg.in_speech != was_speaking:
                    hub.emit({"type": "status", "state": "hearing" if seg.in_speech else "listening"})
        for sentence in seg.flush():
            interpreter.handle(sentence, hub.emit)
        hub.emit({"type": "status", "state": "stopped", "detail": "Audio file finished" if cfg.file else ""})


def create_app(hub: Hub, engine=None) -> FastAPI:
    """engine: anything with start() and set_mode(); None serves the page only (tests)."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        hub.loop = asyncio.get_running_loop()
        if engine:
            engine.start()
        yield
        if engine and hasattr(engine, "stop_event"):
            engine.stop_event.set()

    app = FastAPI(lifespan=lifespan)

    @app.get("/")
    async def index():
        return FileResponse(STATIC / "index.html")

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await ws.accept()
        await ws.send_json(hub.status)
        await ws.send_json({"type": "history", "sentences": list(hub.sentences)})
        hub.clients.add(ws)
        try:
            while True:
                msg = await ws.receive_json()
                if msg.get("type") == "mode" and msg.get("mode") in MODES:
                    if engine:
                        engine.set_mode(msg["mode"])
                    else:
                        await hub.broadcast({"type": "status", "mode": msg["mode"]})
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(ws)

    return app


def main() -> None:
    import uvicorn

    ap = argparse.ArgumentParser(description="Live Taiwan Mandarin <-> Japanese subtitles")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--device", help="microphone name or number (see --list-devices)")
    ap.add_argument("--list-devices", action="store_true")
    ap.add_argument("--file", help="play this audio file instead of the microphone")
    ap.add_argument("--asr", default=Config.asr)
    ap.add_argument("--mt", default=Config.mt)
    ap.add_argument("--glossary", type=Path, default=Config.glossary)
    ap.add_argument("--download", action="store_true",
                    help="allow fetching missing models from Hugging Face (otherwise fully offline)")
    args = ap.parse_args()
    if not args.download:
        # Never touch the network: use only models already on this Mac.
        os.environ.setdefault("HF_HUB_OFFLINE", "1")

    if args.list_devices:
        import sounddevice as sd

        print(sd.query_devices())
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    device = int(args.device) if args.device and args.device.isdigit() else args.device
    hub = Hub()
    engine = Engine(hub, Config(asr=args.asr, mt=args.mt, glossary=args.glossary, device=device, file=args.file))
    print(f"\n  Subtitles: http://127.0.0.1:{args.port}\n")
    uvicorn.run(create_app(hub, engine), host="127.0.0.1", port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
