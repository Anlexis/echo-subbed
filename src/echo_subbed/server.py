"""Microphone (and optionally a meeting app) -> VAD -> ASR -> translation -> subtitles.

In person:  uv run echo-subbed                 then open http://127.0.0.1:8765
Meetings:   uv run echo-subbed --app zoom      (mic + the app's audio, as two channels)
Voice:      add --speak DEVICE, or --speak ja=DEVICE --speak zh=DEVICE (see --list-devices)
Keys in the page: 0 = auto-detect, 1 / 2 = lock the mic to one of the two languages,
F = floating always-on-top window, V = voice on/off, S = settings (languages, terms, models).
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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

import numpy as np
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response

from . import paths
from . import settings as st
from .api import add_settings_routes
from .channels import Router
from .glossary import GlossaryFile
from .languages import DEFAULT_PAIR, LANGUAGES, choose_pair, describe, member
from .pipeline import Interpreter
from .segmenter import FRAME, SAMPLE_RATE
from .sharing import COOKIE, JOIN_PAGE, Access, lan_address, new_code
from .speech import HeldSpeech, Speaker, output_devices, per_language
from .transcript import Transcript

log = logging.getLogger("echo_subbed")
# Badge and lang attribute for every language: lines from an earlier pair stay on screen.
LANGS = {code: {"tag": lang.tag, "html": lang.html or code} for code, lang in LANGUAGES.items()}
STATIC = Path(__file__).parent / "static"
Block = tuple[np.ndarray, float]  # audio, time.monotonic() when its last sample was captured
PERMISSION_HELP = (
    "macOS blocked app-audio capture. Open System Settings → Privacy & Security → "
    "Screen & System Audio Recording, allow "
    + ("Echo-subbed, then quit and reopen it." if paths.frozen() else
       "the app you started this from (Terminal or Visual Studio Code), then quit and reopen that app.")
)


class Hub:
    """Fans events out to every open page and replays recent ones to new pages."""

    def __init__(self, history: int = 200):
        self.clients: set[WebSocket] = set()
        self.sentences: deque[dict] = deque(maxlen=history)
        self.status = {"type": "status", "state": "loading", "mode": "auto", "detail": "", "channels": {}}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.viewers = 0  # other people's browsers currently watching
        self.transcript = Transcript()  # the whole session, for download; memory only

    def emit(self, event: dict) -> None:
        """Safe to call from the worker thread."""
        if self.loop and not self.loop.is_closed():
            asyncio.run_coroutine_threadsafe(self.broadcast(event), self.loop)

    def remember(self, event: dict) -> None:
        if event["type"] in ("source", "translation"):
            self.transcript.remember(event)
        if event["type"] == "status":
            self.status = {**self.status, **event}
        elif event["type"] == "source":
            for s in reversed(self.sentences):
                if s["source"]["id"] == event["id"]:  # a line revised after the speaker carried on
                    s["source"] = event
                    return
            self.sentences.append({"source": event, "translation": None})
        elif event["type"] == "translation":
            for s in reversed(self.sentences):
                if s["source"]["id"] == event["id"]:
                    s["translation"] = event
                    break

    async def broadcast(self, event: dict) -> None:
        if event["type"] != "history":
            self.remember(event)
        for ws in list(self.clients):
            try:
                await ws.send_json(event)
            except Exception:
                self.clients.discard(ws)


# ---- audio sources -------------------------------------------------------------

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
    """Play an audio file as if it were a live channel (for testing)."""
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


def list_apps() -> list[dict]:
    """Running apps whose audio can be captured: [{'name', 'pid', ...}]."""
    import macloop

    return list(macloop.AppAudioSource.list_applications())


def find_app_pids(name: str) -> list[int]:
    """Every running app whose name contains `name` (Zoom and Teams use helpers)."""
    return [int(a["pid"]) for a in list_apps() if name.lower() in str(a["name"]).lower()]


def app_blocks(pids: list[int], stop: threading.Event) -> Iterator[Block]:
    """Audio played by the given apps only, mono 16 kHz."""
    import macloop

    with macloop.AudioEngine() as engine:
        stream = engine.create_stream(macloop.AppAudioSource, pids=pids)
        sink = macloop.AsrSink(routes=[engine.route("app", stream=stream)], chunk_frames=FRAME,
                               sample_rate=SAMPLE_RATE, channels=1, sample_format="f32")
        try:
            for chunk in sink.chunks():
                if stop.is_set():
                    break
                yield np.asarray(chunk.samples, dtype=np.float32).reshape(-1), time.monotonic()
        finally:
            sink.close()


def merged(sources: dict[str, Iterator[Block]]) -> Iterator[tuple[str, np.ndarray, float]]:
    """Interleave several channels in arrival order; ends when all of them end."""
    q: queue.Queue = queue.Queue()

    def pump(name: str, blocks: Iterator[Block]) -> None:
        try:
            for audio, captured in blocks:
                q.put((name, audio, captured))
        except Exception as exc:
            q.put((name, exc, 0.0))
        finally:
            q.put((name, None, 0.0))

    for name, blocks in sources.items():
        threading.Thread(target=pump, args=(name, blocks), daemon=True, name=f"audio-{name}").start()
    alive = len(sources)
    while alive:
        name, audio, captured = q.get()
        if audio is None:
            alive -= 1
        elif isinstance(audio, Exception):
            raise audio
        else:
            yield name, audio, captured


# ---- engine --------------------------------------------------------------------

@dataclass
class Config:
    asr: str = "mlx-community/Qwen3-ASR-1.7B-8bit"
    mt: str = "aidsoid/Hy-MT2-1.8B-MLX-4bit"
    glossary: Path = paths.data_dir() / "glossary.yaml"
    device: int | str | None = None
    file: str | None = None  # play a file as the mic channel
    app: str | None = None  # capture this app's audio as a second channel
    app_file: str | None = None  # play a file as the app channel (testing)
    pair: tuple[str, str] = DEFAULT_PAIR  # the two languages of the meeting
    mic_lang: str = "auto"
    app_lang: str | None = None  # the channel decides the language; default: the first of the pair
    echo_gate: bool = True
    speak: dict = field(default_factory=dict)  # {"ja": output device for spoken Japanese, ...}
    voices: dict = field(default_factory=dict)  # {"ja": voice name, ...}; defaults in speech.py
    voice_rate: int | None = None  # words per minute; None = the voice's normal pace
    half_duplex: bool = True  # ignore the mic while the tool is speaking
    merge_gap_s: float = 2.0  # speaker resumes within this long: extend the same line (0 = off)
    timing_log: Path | None = paths.data_dir() / "logs" / "timings.jsonl"
    fetch_missing: bool = False  # download absent models before loading (the app's first start)

    @property
    def has_app(self) -> bool:
        return bool(self.app or self.app_file)


class Engine(threading.Thread):
    """Owns the models and the audio loop. Everything MLX runs on this one thread."""

    def __init__(self, hub: Hub, cfg: Config):
        super().__init__(daemon=True, name="engine")
        self.hub, self.cfg = hub, cfg
        self.pair = cfg.pair
        self.modes = {"mic": cfg.mic_lang}
        self.labels = {"mic": "Mic"}
        if cfg.has_app:
            self.modes["app"] = cfg.app_lang or cfg.pair[0]
            self.labels["app"] = cfg.app or "App"
        self.stop_event = threading.Event()
        self.paused = False  # True: audio is thrown away, nothing is recognised
        self.speaker = Speaker(cfg.speak, cfg.voices, cfg.voice_rate)
        self.glossary_file = GlossaryFile(cfg.glossary)  # re-read whenever the file is saved
        self.models = {"asr": cfg.asr, "mt": cfg.mt}  # what is loaded now
        self._wanted: dict = {}  # changes asked for from the page: "asr"/"mt" model ids, "pair"
        self._lock = threading.Lock()

    def _status(self, **extra) -> dict:
        channels = {ch: {"label": self.labels[ch], "mode": m} for ch, m in self.modes.items()}
        voice = {"available": self.speaker.available, "on": self.speaker.enabled,
                 "devices": self.speaker.devices}
        return {"type": "status", "mode": self.modes["mic"], "channels": channels, "voice": voice,
                "paused": self.paused, "pair": describe(self.pair), "langs": LANGS, **extra}

    def set_paused(self, on: bool) -> None:
        """Stop or resume listening. The engine loop notices on its next block of audio."""
        self.paused = bool(on)
        self.hub.emit(self._status(state="paused" if self.paused else "listening"))

    def set_voice(self, on: bool) -> None:
        self.speaker.enabled = bool(on)
        self.hub.emit(self._status())

    def set_speech(self, lang: str, voice: str | None = None, device: str | None = None) -> None:
        """Change a language's voice or output from the page, and remember it."""
        if voice is not None:
            self.speaker.voices[lang] = voice
            st.save_choice("voices", dict(self.speaker.voices))
        if device is not None:
            if device:
                self.speaker.devices[lang] = device
            else:
                self.speaker.devices.pop(lang, None)
            kept = {k: v for k, v in (st.load_saved().get("speak") or {}).items() if k not in self.pair}
            st.save_choice("speak", {**kept, **self.speaker.devices})  # other pairs' outputs stay saved
        self.hub.emit(self._status())

    def request_model(self, kind: str, repo: str) -> None:
        """Switch model; the engine thread does it between sentences."""
        with self._lock:
            self._wanted[kind] = repo

    def request_pair(self, pair: tuple[str, str]) -> None:
        """Change the meeting's two languages; the engine thread does it between sentences."""
        with self._lock:
            self._wanted["pair"] = tuple(pair)

    def _apply_requests(self, interpreter: Interpreter) -> bool:
        """Do what the page asked for. Returns True if anything changed, in which
        case the caller must drop half-heard audio (see _run)."""
        with self._lock:
            wanted, self._wanted = self._wanted, {}
        models = {k: wanted[k] for k in ("asr", "mt") if k in wanted and wanted[k] != self.models[k]}
        pair = wanted.get("pair")
        if pair == self.pair:
            pair = None
        if not models and not pair:
            return False
        if models:
            self._switch_models(interpreter, models)
        if pair:
            self._switch_pair(interpreter, pair)
        self._warm_up(interpreter)
        self.hub.emit(self._status(state="paused" if self.paused else "listening", detail=""))
        return True

    def _switch_models(self, interpreter: Interpreter, wanted: dict[str, str]) -> None:
        import mlx.core as mx

        from .asr import QwenAsr
        from .mt import HyMt

        loaders = {"asr": QwenAsr, "mt": HyMt}
        for kind, repo in wanted.items():
            previous = self.models[kind]
            self.hub.emit(self._status(state="loading", detail=f"Loading {repo.split('/')[-1]}…"))
            setattr(interpreter, kind, None)  # free the old one first: memory is tight
            mx.clear_cache()
            try:
                model = loaders[kind](repo)
                self.models[kind] = repo
                st.save_choice(kind, repo)
                log.info("%s model: %s (loaded in %.1f s)", kind, repo, model.load_s)
            except Exception:
                log.exception("could not load %s; going back to %s", repo, previous)
                model = loaders[kind](previous)
            setattr(interpreter, kind, model)

    def _switch_pair(self, interpreter: Interpreter, pair: tuple[str, str]) -> None:
        """Same models, other languages: quick, nothing is reloaded."""
        self.hub.emit(self._status(state="loading", detail="Changing languages…"))
        self.pair = interpreter.pair = pair
        # A lock on a language that is still in the meeting stays; otherwise the mic
        # detects and the meeting app speaks the first language, as at startup.
        self.modes = {ch: mode if mode == "auto" else member(pair, mode) or ("auto" if ch == "mic" else pair[0])
                      for ch, mode in self.modes.items()}
        saved = {k: v for k, v in (st.load_saved().get("speak") or {}).items() if k in pair and v}
        kept = {k: v for k, v in self.speaker.devices.items() if k in pair}
        self.speaker.devices = {**saved, **kept}  # a new dict: the speaker thread may be reading the old one
        st.save_choice("langs", ",".join(pair))
        log.info("languages: %s", " / ".join(pair))

    @staticmethod
    def _warm_up(interpreter: Interpreter) -> None:
        """So the first real sentence is not slow."""
        a, b = interpreter.pair
        interpreter.asr.transcribe(np.zeros(SAMPLE_RATE, dtype=np.float32), lang=a)
        interpreter.mt.translate(LANGUAGES[a].sample, a, b)

    def set_mode(self, mode: str, channel: str = "mic") -> None:
        if mode in ("auto", *self.pair) and channel in self.modes:
            self.modes[channel] = mode
            self.hub.emit(self._status())

    def run(self) -> None:
        try:
            self._run()
        except Exception as exc:  # show the failure in the page instead of dying silently
            log.exception("engine stopped")
            detail = f"{type(exc).__name__}: {exc}"
            if "TCC" in detail:
                detail = PERMISSION_HELP
            elif os.environ.get("HF_HUB_OFFLINE") == "1" and "offline" in detail.lower():
                detail = "A model is not on this Mac yet. Run once with --download while online."
            self.hub.emit(self._status(state="error", detail=detail))

    def _fetch_missing(self) -> None:
        def report(done_gb: float, total_gb: float) -> None:
            self.hub.emit(self._status(
                state="loading",
                detail=f"Downloading models (first start only): {done_gb:.1f} of {total_gb:.1f} GB"))

        st.fetch_missing([self.models["asr"], self.models["mt"], st.VAD_REPO], st.Downloads(),
                         report, stopped=self.stop_event.is_set)

    def _load(self) -> tuple[dict, Interpreter]:
        from .asr import QwenAsr
        from .mt import HyMt
        from .segmenter import SileroVad

        cfg = self.cfg
        self.hub.emit(self._status(state="loading", detail="Loading models…"))
        vads = {ch: SileroVad() for ch in self.modes}  # each channel keeps its own VAD state
        interpreter = Interpreter(QwenAsr(self.models["asr"]), HyMt(self.models["mt"]), self.glossary_file,
                                  timing_log=cfg.timing_log, merge_gap_s=cfg.merge_gap_s, pair=self.pair)
        self._warm_up(interpreter)
        if cfg.timing_log:
            cfg.timing_log.parent.mkdir(parents=True, exist_ok=True)
        log.info("models ready (%d glossary terms)", len(self.glossary_file.current().terms))
        if self.glossary_file.error:
            log.warning("glossary not loaded: %s", self.glossary_file.error)
        return vads, interpreter

    def _sources(self) -> dict[str, Iterator[Block]]:
        cfg, stop = self.cfg, self.stop_event
        sources = {"mic": file_blocks(cfg.file, stop) if cfg.file else mic_blocks(cfg.device, stop)}
        if cfg.app_file:
            sources["app"] = file_blocks(cfg.app_file, stop)
        elif cfg.app:
            pids = find_app_pids(cfg.app)
            if not pids:
                raise RuntimeError(f'No running app matches "{cfg.app}". Start it first; see --list-apps.')
            log.info('capturing audio from "%s" (%d process%s)', cfg.app, len(pids), "" if len(pids) == 1 else "es")
            sources["app"] = app_blocks(pids, stop)
        return sources

    def _run(self) -> None:
        if self.cfg.fetch_missing:
            self._fetch_missing()
            if self.stop_event.is_set():
                return
        vads, interpreter = self._load()
        hub = self.hub
        sources = self._sources()
        gate = ("mic", "app") if self.cfg.echo_gate and "app" in sources else None
        router = Router(list(sources), echo_gate=gate)
        buffers = {ch: np.zeros(0, dtype=np.float32) for ch in sources}

        speaker = self.speaker
        speaker.start()  # idle until a language has an output
        if speaker.available:
            log.info("voice: %s", ", ".join(f"{lang} -> {dev}" for lang, dev in speaker.devices.items()))
        resumed_at = 0.0  # audio captured before this is stale (it arrived during a model switch)

        # Voice waits until a line can no longer be extended; text does not.
        held = HeldSpeech(speaker.say, self.cfg.merge_gap_s)

        def handle(channel: str, sentence: np.ndarray, span: tuple[float, float], waited_ms: float = 0.0) -> None:
            def emit(event: dict) -> None:
                hub.emit(event)
                if event["type"] == "translation":
                    held.update(channel, event["id"], event["text"], event["lang"], span[1])

            hub.emit({"type": "status", "state": "translating"})
            interpreter.handle(sentence, emit, waited_ms, mode=self.modes[channel], channel=channel, span=span)

        hub.emit(self._status(state="listening", detail=""))
        was_paused = False
        for channel, audio, captured in merged(sources):
            fresh = False  # True: drop whatever was half-heard and start every channel anew
            if self._wanted and self._apply_requests(interpreter):  # also while paused
                fresh = True
                resumed_at = time.monotonic()  # audio captured during the change is stale
            if self.paused and not was_paused:
                fresh = True
            if fresh:
                # The channels' clocks restart with the router, so the open lines must go
                # too, or the next sentence would be glued onto one from before.
                router = Router(list(sources), echo_gate=gate)
                buffers = {ch: np.zeros(0, dtype=np.float32) for ch in sources}
                held.clear()
                interpreter.reset()
            was_paused = self.paused
            if self.paused or captured < resumed_at:
                continue
            mute_mic = self.cfg.half_duplex and speaker.available
            buf = np.concatenate([buffers[channel], audio])
            seg = router.segs[channel]
            while len(buf) >= FRAME:
                frame, buf = buf[:FRAME], buf[FRAME:]
                was_speaking = router.speaking
                prob = vads[channel].prob(frame)
                if mute_mic and channel == "mic" and speaker.active_at(captured):
                    prob = 0.0  # half-duplex: don't translate our own translated voice
                sentences = router.push(channel, frame, prob)
                for sentence, span in zip(sentences, list(router.spans)):
                    handle(channel, sentence, span, (time.monotonic() - captured) * 1000)
                held.tick(channel, seg.clock_s, seg.speech_start_s)
                if (sentences or router.speaking != was_speaking) and not self.paused:
                    hub.emit({"type": "status", "state": "hearing" if router.speaking else "listening"})
            buffers[channel] = buf
        for channel, sentence, span in router.flush():
            handle(channel, sentence, span)
        held.flush()
        hub.emit(self._status(state="stopped", detail="Audio file finished"))


# ---- web -----------------------------------------------------------------------

def create_app(hub: Hub, engine=None, access: Access | None = None, share_url: str | None = None) -> FastAPI:
    """engine: anything with start() and set_mode(); None serves the page only (tests).

    access: who may view and who may control. By default only this Mac can do either.
    """
    from contextlib import asynccontextmanager

    access = access or Access()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        hub.loop = asyncio.get_running_loop()
        if engine:
            engine.start()
        yield
        if engine and hasattr(engine, "stop_event"):
            engine.stop_event.set()

    app = FastAPI(lifespan=lifespan)

    @app.middleware("http")
    async def gate(request: Request, call_next):
        host = request.client.host if request.client else None
        if request.url.path.startswith("/api/") and not access.may_control(host):
            return JSONResponse({"detail": "only the presenter's Mac can change settings"}, status_code=403)
        return await call_next(request)

    if engine is not None and hasattr(engine, "glossary_file"):
        add_settings_routes(app, engine)

    @app.get("/api/share")
    async def share_info() -> dict:
        return {"on": bool(access.code), "url": share_url, "code": access.code, "viewers": hub.viewers}

    def channel_labels() -> dict[str, str]:
        return {ch: info["label"] for ch, info in (hub.status.get("channels") or {}).items()}

    @app.get("/api/transcript")
    async def transcript(format: str = "md"):
        name = "echo-subbed-" + time.strftime("%Y%m%d-%H%M")
        if format == "csv":
            body, kind, ext = hub.transcript.as_csv(channel_labels()), "text/csv", "csv"
        else:
            body, kind, ext = hub.transcript.as_markdown(channel_labels()), "text/markdown", "md"
        return Response(body, media_type=f"{kind}; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="{name}.{ext}"'})

    @app.get("/api/transcript/count")
    async def transcript_count() -> dict:
        return {"lines": len(hub.transcript.lines)}

    @app.post("/api/transcript/clear")
    async def transcript_clear() -> dict:
        hub.transcript.clear()
        hub.sentences.clear()
        await hub.broadcast({"type": "history", "sentences": []})
        return {"ok": True}

    @app.get("/")
    async def index(request: Request):
        host = request.client.host if request.client else None
        if not access.may_view(host, request.cookies):
            if not access.code:
                return HTMLResponse("Sharing is off on the presenter's Mac.", status_code=403)
            return HTMLResponse(JOIN_PAGE, headers={"Cache-Control": "no-store"})
        # no-cache: after an update the browser must not show the old page
        return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})

    @app.post("/join")
    async def join(request: Request, body: dict):
        host = request.client.host if request.client else "?"
        token = access.join(host, str(body.get("code", "")))
        if not token:
            locked = access._tries.get(host, (0, 0))[0] >= 8
            return JSONResponse({"detail": "wrong code"}, status_code=429 if locked else 403)
        response = JSONResponse({"ok": True})
        response.set_cookie(COOKIE, token, httponly=True, samesite="strict", max_age=12 * 3600)
        return response

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        host = ws.client.host if ws.client else None
        if not access.may_view(host, ws.cookies):
            await ws.close(code=4403)
            return
        owner = access.may_control(host)
        await ws.accept()
        await ws.send_json({"type": "role", "viewer": not owner})
        await ws.send_json(hub.status)
        await ws.send_json({"type": "history", "sentences": list(hub.sentences)})
        hub.clients.add(ws)
        hub.viewers += not owner
        try:
            while True:
                msg = await ws.receive_json()
                if not owner:
                    continue  # viewers only watch
                if msg.get("type") == "mode" and msg.get("mode") in ("auto", *getattr(engine, "pair", DEFAULT_PAIR)):
                    if engine:
                        engine.set_mode(msg["mode"], msg.get("channel", "mic"))
                    else:
                        await hub.broadcast({"type": "status", "mode": msg["mode"]})
                elif msg.get("type") == "voice" and engine and hasattr(engine, "set_voice"):
                    engine.set_voice(bool(msg.get("on")))
                elif msg.get("type") == "pause" and engine and hasattr(engine, "set_paused"):
                    engine.set_paused(bool(msg.get("on")))
        except WebSocketDisconnect:
            pass
        finally:
            hub.clients.discard(ws)
            hub.viewers -= not owner

    return app


def setup_models() -> None:
    """Fetch the default models once (the only step that needs the internet)."""
    from huggingface_hub import snapshot_download

    for repo in (st.DEFAULTS["asr"], st.DEFAULTS["mt"], st.VAD_REPO):
        if st.is_downloaded(repo):
            print(f"  already here: {repo}")
            continue
        print(f"  downloading:  {repo}")
        snapshot_download(repo)
    print("Models are ready. From now on the app works without the internet.")


def fetch_model(repo: str) -> None:
    """Download one model and exit: what the .app runs as its own helper process."""
    from huggingface_hub import snapshot_download

    os.environ.pop("HF_HUB_OFFLINE", None)
    snapshot_download(repo)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="echo-subbed", description="Live subtitles and translation between two languages")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--device", help="microphone name or number (see --list-devices)")
    ap.add_argument("--list-devices", action="store_true")
    ap.add_argument("--app", help='also capture this app\'s audio, e.g. "zoom" or "teams" (see --list-apps)')
    ap.add_argument("--list-apps", action="store_true")
    ap.add_argument("--langs", metavar="A,B",
                    help="the two languages of the meeting (default: the pair chosen in the page's settings, "
                         f"else zh,ja). Known: {', '.join(LANGUAGES)}")
    ap.add_argument("--app-lang", help="language spoken on the app channel (default: the first of --langs)")
    ap.add_argument("--mic-lang", default=Config.mic_lang,
                    help="language spoken into the mic (default: auto = detect between the two)")
    ap.add_argument("--no-echo-gate", action="store_true",
                    help="keep mic sentences that overlap app audio (use with headphones)")
    ap.add_argument("--speak", action="append", metavar="[LANG=]DEVICE",
                    help='speak translations aloud on this output ("default" = system output). '
                         'Plain DEVICE speaks every language there; ja=DEVICE / zh=DEVICE sends the '
                         'translation INTO that language to its own output. Repeatable.')
    ap.add_argument("--voice", action="append", metavar="LANG=NAME",
                    help="voice for a language, e.g. ja=Kyoko (see `say -v ?`). Repeatable.")
    ap.add_argument("--voice-rate", type=int, help="speaking speed in words per minute")
    ap.add_argument("--full-duplex", action="store_true",
                    help="keep listening to the mic while the tool speaks (only if the mic cannot hear it)")
    ap.add_argument("--merge-gap", type=float, default=Config.merge_gap_s, metavar="SECONDS",
                    help="a speaker who resumes within this long extends the same subtitle line, "
                         "which is re-translated in place (default 2.0; 0 = never join)")
    ap.add_argument("--file", help="play this audio file instead of the microphone")
    ap.add_argument("--app-file", help="play this audio file as the app channel (testing)")
    ap.add_argument("--asr", help="speech recognition model (default: the one chosen in settings)")
    ap.add_argument("--mt", help="translation model (default: the one chosen in settings)")
    ap.add_argument("--glossary", type=Path, default=Config.glossary)
    ap.add_argument("--share", action="store_true",
                    help="let others on this network read the subtitles in a browser, with an access code")
    ap.add_argument("--open", action="store_true", help="open the page in the browser once the app is up")
    ap.add_argument("--setup", action="store_true", help="download the default models, then exit")
    ap.add_argument("--download", action="store_true",
                    help="allow fetching missing models from Hugging Face (otherwise fully offline)")
    ap.add_argument("--fetch", metavar="REPO", help=argparse.SUPPRESS)  # the .app's download helper
    return ap


def run_one_shot(args) -> bool:
    """Flags that do one thing and exit. True if one of them ran."""
    if args.fetch:
        fetch_model(args.fetch)
        return True
    if args.setup:
        setup_models()
        return True
    if args.list_devices:
        import sounddevice as sd

        print(sd.query_devices())
        print("\nOutputs for --speak:\n" + output_devices())
        return True
    if args.list_apps:
        try:
            for a in sorted(list_apps(), key=lambda a: str(a["name"]).lower()):
                print(f'{a["pid"]:>7}  {a["name"]}')
        except RuntimeError as exc:
            raise SystemExit(PERMISSION_HELP if "TCC" in str(exc) else str(exc))
        return True
    return False


@dataclass
class Launch:
    """Everything needed to serve: built by prepare(), run by main() or the menu-bar app."""
    app: FastAPI
    engine: Engine
    host: str
    port: int
    url: str
    share_url: str | None = None
    code: str | None = None


def prepare(ap: argparse.ArgumentParser, args, fetch_missing: bool = False) -> Launch:
    saved = st.load_saved()
    try:
        pair = choose_pair(args.langs, saved.get("langs"))
    except ValueError as exc:
        ap.error(f"--langs: {exc}")
    for flag, name in (("--app-lang", "app_lang"), ("--mic-lang", "mic_lang")):
        value = getattr(args, name)
        if value and value != "auto":
            if not member(pair, value):
                ap.error(f"{flag} must be auto or one of {', '.join(pair)}")
            setattr(args, name, member(pair, value))  # zh also means Simplified in a zhs meeting
    if not args.download:
        # Never touch the network: use only models already on this Mac.
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
    device = int(args.device) if args.device and args.device.isdigit() else args.device
    models = {}
    for kind, flag in (("asr", args.asr), ("mt", args.mt)):
        models[kind] = flag or saved.get(kind) or st.DEFAULTS[kind]
        if not flag and not args.download and not st.is_downloaded(models[kind]):
            models[kind] = st.DEFAULTS[kind]  # the saved choice was deleted from disk
    speak = per_language(args.speak, pair) if args.speak else {k: v for k, v in (saved.get("speak") or {}).items() if k in pair}
    voices = {**{k: v for k, v in (saved.get("voices") or {}).items() if k in LANGUAGES}, **per_language(args.voice, pair)}
    hub = Hub()
    engine = Engine(hub, Config(
        asr=models["asr"], mt=models["mt"], glossary=args.glossary, device=device, file=args.file,
        app=args.app, app_file=args.app_file, pair=pair, mic_lang=args.mic_lang, app_lang=args.app_lang,
        echo_gate=not args.no_echo_gate, speak=speak, voices=voices, voice_rate=args.voice_rate,
        half_duplex=not args.full_duplex, merge_gap_s=max(0.0, args.merge_gap), fetch_missing=fetch_missing))
    url = f"http://127.0.0.1:{args.port}"
    access, share_url = Access(), None
    if args.share:
        access = Access(new_code())
        share_url = f"http://{lan_address() or '<this Mac>'}:{args.port}"
    return Launch(create_app(hub, engine, access, share_url), engine, "0.0.0.0" if args.share else "127.0.0.1",
                  args.port, url, share_url, access.code)


def main() -> None:
    import uvicorn

    ap = build_parser()
    args = ap.parse_args()
    if run_one_shot(args):
        return
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%H:%M:%S")
    launch = prepare(ap, args)
    print(f"\n  Subtitles: {launch.url}", flush=True)
    if launch.share_url:
        print(f"  For others on this network: {launch.share_url}   access code: {launch.code}", flush=True)
    print(flush=True)
    if args.open:
        import webbrowser

        threading.Timer(1.5, webbrowser.open, [launch.url]).start()
    uvicorn.run(launch.app, host=launch.host, port=launch.port, log_level="warning")


if __name__ == "__main__":
    main()
