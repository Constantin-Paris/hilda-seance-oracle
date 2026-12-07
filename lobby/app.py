"""Hilda's lobby: a free CPU Space that sends players to whichever GPU copy of the game is awake.

Hugging Face gives a sleeping Space back its GPU, and on wake-up it may find none free ("not enough hardware
capacity"), then it stays in error. The lobby never needs a GPU, so it is always reachable. When a visitor
arrives it:
  1. sends them straight to a copy that is already running with both models loaded;
  2. otherwise wakes every copy that is asleep or failed, and waits;
  3. sends them to the first copy that is ready. The unused copy goes back to sleep on its own.

GPUs are woken only while someone is waiting on this page, so an idle lobby costs nothing.
Needs the Space secret HF_TOKEN: a fine-grained token with write access to the game Spaces only.
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path

import requests
from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from huggingface_hub import HfApi

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("lobby")

# Game copies, in order of preference: [repo id, direct URL].
TARGETS: list[tuple[str, str]] = [
    tuple(t) for t in json.loads(os.environ.get("LOBBY_TARGETS", json.dumps([
        ["Chakoh/seance", "https://chakoh-seance.hf.space"],
        ["Chakoh/hilda-A10G", "https://chakoh-hilda-a10g.hf.space"],
    ])))
]
WAKE_STAGES = {"SLEEPING", "RUNTIME_ERROR", "STOPPED"}  # never restart a copy that is running or starting
WAKE_COOLDOWN_S = 120  # one wake request per copy per 2 minutes, however many visitors poll
CACHE_S = 4

TOKEN = os.environ.get("HF_TOKEN")
api = HfApi(token=TOKEN)
if not TOKEN:
    log.warning("HF_TOKEN secret missing: the lobby can report status but cannot wake the game copies.")

_lock = threading.Lock()
_last_wake: dict[str, float] = {}
_cache: tuple[float, dict] | None = None

ROOT = Path(__file__).parent
app = FastAPI(title="Hilda's lobby")
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


def _probe(repo: str, url: str) -> dict:
    """Stage of one copy, and whether its game server reports both models loaded."""
    info = {"repo": repo, "url": url, "stage": "UNKNOWN", "ready": False, "error": None}
    try:
        rt = api.get_space_runtime(repo)
        info["stage"] = rt.stage
        info["error"] = (rt.raw or {}).get("errorMessage")
    except Exception as exc:  # network or API hiccup: report, never crash the page
        info["error"] = f"{type(exc).__name__}"
        return info
    if info["stage"] == "RUNNING":
        try:
            h = requests.get(f"{url}/api/health", timeout=5).json()
            info["ready"] = bool(h.get("tts_ready") and h.get("stt_ready"))
        except Exception:
            pass
    return info


def _status() -> dict:
    global _cache
    with _lock:
        now = time.time()
        if _cache and now - _cache[0] < CACHE_S:
            return _cache[1]
        copies = [_probe(repo, url) for repo, url in TARGETS]
        ready = next((c for c in copies if c["ready"]), None)
        if ready is None and TOKEN:
            for c in copies:
                if c["stage"] in WAKE_STAGES and now - _last_wake.get(c["repo"], 0) > WAKE_COOLDOWN_S:
                    _last_wake[c["repo"]] = now
                    try:
                        api.restart_space(c["repo"])
                        log.info("woke %s (was %s: %s)", c["repo"], c["stage"], c["error"])
                        c["stage"] = "WAKING"
                    except Exception as exc:
                        c["error"] = f"{type(exc).__name__}: {str(exc)[:160]}"
                        log.warning("could not wake %s: %s", c["repo"], c["error"])
        result = {
            "ready_url": ready["url"] if ready else None,
            "copies": [{k: c[k] for k in ("repo", "stage", "ready", "error")} for c in copies],
            "all_paused": all(c["stage"] == "PAUSED" for c in copies),
        }
        _cache = (now, result)
        return result


@app.get("/api/status")
def status() -> JSONResponse:
    return JSONResponse(_status(), headers={"Cache-Control": "no-store"})


@app.get("/")
def index() -> FileResponse:
    return FileResponse(ROOT / "static" / "index.html", headers={"Cache-Control": "no-store"})


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("PORT", 7860)))
