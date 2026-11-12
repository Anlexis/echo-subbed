"""HTTP endpoints behind the settings panel (local only: the server binds 127.0.0.1)."""

from __future__ import annotations

import threading

from fastapi import FastAPI, HTTPException

from . import settings as st
from .languages import describe, describe_picker, parse_pair


def add_settings_routes(app: FastAPI, engine, downloads: st.Downloads | None = None) -> None:
    downloads = downloads or st.Downloads()
    cache: dict = {}

    def voices() -> dict[str, list[str]]:
        if "voices" not in cache:
            cache["voices"] = st.installed_voices()
        return cache["voices"]

    def known_model(kind: str, repo: str) -> None:
        if kind not in st.MODELS or not st.in_catalogue(repo or "", kind):
            raise HTTPException(400, "unknown model")

    @app.get("/api/settings")
    def get_settings() -> dict:
        speaker, glossary = engine.speaker, engine.glossary_file
        languages = {
            lang: {
                "name": st.LANGUAGE_NAMES[lang],
                "voice": st.match_voice(speaker.voices[lang], voices()[lang]),
                "device": speaker.devices.get(lang, ""),
                "voices": voices()[lang],
            }
            for lang in engine.pair
        }
        current = glossary.current()
        return {
            "models": st.model_listing(engine.models, downloads),
            "voice": {"on": speaker.enabled, "outputs": st.output_names(), "languages": languages},
            "terms": st.terms_to_rows(current, engine.pair),
            "languages": describe(engine.pair),
            "picker": describe_picker(engine.pair),
            "terms_error": glossary.error,
        }

    @app.post("/api/languages")
    def set_languages(body: dict) -> dict:
        codes = body.get("pair")
        try:
            pair = parse_pair(",".join(codes))
        except (TypeError, ValueError) as exc:
            raise HTTPException(400, str(exc) if isinstance(exc, ValueError) else "give two languages")
        engine.request_pair(pair)
        return {"ok": True}

    @app.post("/api/models/use")
    def use_model(body: dict) -> dict:
        kind, repo = body.get("kind"), body.get("id")
        known_model(kind, repo)
        if not st.is_downloaded(repo):
            raise HTTPException(409, "download this model first")
        engine.request_model(kind, repo)
        return {"ok": True}

    @app.post("/api/models/download")
    def download_model(body: dict) -> dict:
        repo = body.get("id") or ""
        if not st.in_catalogue(repo):
            raise HTTPException(400, "unknown model")
        downloads.start(repo)
        return {"ok": True}

    @app.post("/api/models/cancel")
    def cancel_download(body: dict) -> dict:
        downloads.cancel(body.get("id") or "")
        return {"ok": True}

    @app.post("/api/voice")
    def set_voice(body: dict) -> dict:
        lang = body.get("lang")
        if lang not in engine.pair:
            raise HTTPException(400, "unknown language")
        if "voice" in body:
            if body["voice"] not in voices()[lang]:
                raise HTTPException(400, "voice not installed")
            engine.set_speech(lang, voice=body["voice"])
        if "device" in body:
            device = body["device"] or ""
            if device and device != "default" and device not in st.output_names():
                raise HTTPException(400, "output not connected")
            engine.set_speech(lang, device=device)
        return {"ok": True}

    @app.post("/api/voice/preview")
    def preview_voice(body: dict) -> dict:
        lang, voice = body.get("lang"), body.get("voice")
        if lang not in engine.pair or voice not in voices()[lang]:
            raise HTTPException(400, "voice not installed")
        speaker = engine.speaker
        device = speaker.devices.get(lang) or "default"
        threading.Thread(target=speaker.speak_now, args=(st.SAMPLES[lang], lang),
                         kwargs={"voice": voice, "device": device}, daemon=True).start()
        return {"ok": True}

    @app.put("/api/terms")
    def put_terms(body: dict) -> dict:
        rows = body.get("terms")
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise HTTPException(400, "terms must be a list")
        return {"ok": True, "count": st.save_terms(engine.glossary_file.path, rows)}
