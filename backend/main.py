"""FastAPI server: static frontend at `/`, art at `/assets`, the game at `/ws/game`.

Run:  python -m backend.main [--mock-audio] [--no-stt] [--host 0.0.0.0] [--port 7860]
The port defaults to $PORT, else 7860, so local runs and Hugging Face Spaces match.
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import logging
import os
import struct
import threading
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from backend import schemas as S
from backend.oracle_engine import (
    Card, Consultation, Drawn, GameOver, Note, PlayerSaid, ReplayRequested, Say, Shuffle,
)
from backend.stt_service import STTEvent, STTService, STTStream
from backend.tts_service import StreamStats, TTSService

ROOT = Path(__file__).resolve().parent.parent
FRONTEND_DIR = ROOT / "frontend"
ASSETS_DIR = ROOT / "assets"
VOICES_DIR = ROOT / "voices"
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".avif")

log = logging.getLogger("oracle")


def _env_flag(name: str) -> bool:
    return os.environ.get(name, "").lower() in {"1", "true", "yes", "on"}


@dataclass
class Config:
    mock_audio: bool = _env_flag("ORACLE_MOCK_AUDIO")
    no_stt: bool = _env_flag("ORACLE_NO_STT")


CONFIG = Config()
tts: TTSService
stt: STTService


# ============================================================================ assets
def _find_image(folder: Path, stems: list[str]) -> str | None:
    """URL of the first image in `folder` whose stem matches (case-insensitive), any extension."""
    if not folder.is_dir():
        return None
    files = {p.stem.lower(): p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXTS}
    for stem in stems:
        if stem.lower() in files:
            p = files[stem.lower()]
            return f"/assets/{p.relative_to(ASSETS_DIR).as_posix()}"
    return None


def oracle_image_url() -> str | None:
    url = _find_image(ASSETS_DIR / "oracle", ["oracle_1x1", "oracle"])
    if url:
        return url
    folder = ASSETS_DIR / "oracle"
    imgs = sorted(p for p in folder.glob("*") if p.suffix.lower() in IMAGE_EXTS) if folder.is_dir() else []
    return f"/assets/oracle/{imgs[0].name}" if imgs else None


def card_back_url() -> str | None:
    return _find_image(ASSETS_DIR / "cards", ["back", "card_back", "00_back"])


def background_url() -> str | None:
    """Full-screen table art: `assets/background/background.*`, else the first image there."""
    folder = ASSETS_DIR / "background"
    url = _find_image(folder, ["background", "bg"])
    if url or not folder.is_dir():
        return url
    imgs = sorted(p for p in folder.iterdir() if p.suffix.lower() in IMAGE_EXTS)
    return f"/assets/background/{imgs[0].name}" if imgs else None


def card_asset_url(card: Card) -> str | None:
    """9:16 art for a card: exact stem (e.g. `00_the_fool`), else any `major_NN_*` / `NN_*` file."""
    folder = ASSETS_DIR / "cards"
    url = _find_image(folder, [Path(card.asset_filename).stem])
    if url or not folder.is_dir():
        return url
    num = Path(card.asset_filename).stem.split("_", 1)[0]  # "00".."18"
    for p in sorted(folder.iterdir()):
        stem = p.stem.lower()
        if p.suffix.lower() in IMAGE_EXTS and (stem.startswith(f"major_{num}_") or stem.startswith(f"{num}_")):
            return f"/assets/cards/{p.name}"
    return None


def card_view(card: Card, lang: str) -> S.CardView:
    return S.CardView(
        id=card.id, numeral=card.numeral, name=card.name(lang),  # type: ignore[arg-type]
        name_fr=card.name_fr, name_en=card.name_en,
        asset_url=card_asset_url(card),
        svg_sigil=card.svg_sigil, reading_mood=card.reading_mood,
    )


def capabilities() -> S.Capabilities:
    return S.Capabilities(
        stt=stt.available, tts=tts.available, mock_audio=CONFIG.mock_audio,
        stt_device=stt.device if stt.available else f"none ({stt.error or 'disabled'})",
        tts_device=tts.device,
        semantic_vad_source=stt.vad_source if stt.available else "none",
    )


# ============================================================================ app
@asynccontextmanager
async def lifespan(app: FastAPI):
    global tts, stt
    tts = TTSService(VOICES_DIR, mock=CONFIG.mock_audio)
    stt = STTService(mock=CONFIG.mock_audio or CONFIG.no_stt)
    # Load in the background so the port opens immediately (Spaces health check). Sequential, STT
    # first, on purpose: moshi captures its CUDA graphs once, during its warm-up, and that capture
    # fails if Pocket TTS is using (or has already initialized work on) the GPU. Once captured,
    # moshi only replays graphs, so both models then share the GPU safely.
    async def load_models() -> None:
        await stt.load()
        await tts.load()

    tasks = [asyncio.create_task(load_models())]
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="Hilda the Séance Oracle", lifespan=lifespan)


@app.middleware("http")
async def revalidate_static(request, call_next):
    """Browsers revalidate frontend/assets on each load, so dropped-in art and edits show at once."""
    response = await call_next(request)
    if request.method == "GET" and not request.url.path.startswith("/api"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/api/health")
async def health() -> JSONResponse:
    return JSONResponse({
        "tts_ready": tts.ready.is_set(), "stt_ready": stt.ready.is_set(),
        "capabilities": capabilities().model_dump(),
        "tts_error": tts.error, "stt_error": stt.error,
    })


@app.get("/api/manifest")
async def manifest() -> JSONResponse:
    from backend.oracle_engine import DECK

    return JSONResponse({
        "oracle_image": oracle_image_url(),
        "card_back": card_back_url(),
        "background": background_url(),
        "cards": [card_view(c, "en").model_dump() for c in DECK],
    })


# ============================================================================ session
class Session:
    def __init__(self, ws: WebSocket) -> None:
        self.ws = ws
        self.send_lock = asyncio.Lock()
        self.engine_lock = asyncio.Lock()
        self.engine: Consultation | None = None
        self.lang: str = "en"
        self.speaking_mode: str = "open"
        self.player_name: str = ""
        self.utt_id = 0
        self.speak_task: asyncio.Task | None = None
        self.cancel: threading.Event | None = None
        self.oracle_speaking = False  # from first chunk sent until the browser reports playback_done
        self.listen: STTStream | None = None
        self.finalizing = False
        self.closed = False
        self.final_utt: int | None = None

    # ------------------------------------------------------------------ io
    async def send(self, msg) -> None:
        if self.closed:
            return
        data = msg.model_dump_json() if hasattr(msg, "model_dump_json") else json.dumps(msg)
        async with self.send_lock:
            with contextlib.suppress(Exception):
                await self.ws.send_text(data)

    async def send_bytes(self, data: bytes) -> None:
        if self.closed:
            return
        async with self.send_lock:
            with contextlib.suppress(Exception):
                await self.ws.send_bytes(data)

    async def send_state(self) -> None:
        if not self.engine:
            return
        snap = self.engine.snapshot()
        snap["slots"] = [card_view(c, self.lang) if c else None for c in snap["slots"]]
        await self.send(S.StateMsg(**snap))

    # ------------------------------------------------------------------ oracle speech
    async def stop_speaking(self, interrupted: bool) -> None:
        """Cancel the current TTS stream immediately (cooperative stop + task cancel)."""
        if self.cancel is not None and not self.cancel.is_set():
            self.cancel.set()
            if interrupted:
                await self.send(S.OracleInterruptedMsg(utt_id=self.utt_id))
        if self.speak_task is not None and not self.speak_task.done():
            self.speak_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self.speak_task
        self.oracle_speaking = False

    async def speak(self, say: Say) -> int:
        await self.stop_speaking(interrupted=True)
        self.utt_id += 1
        utt = self.utt_id
        cancel = threading.Event()
        self.cancel = cancel
        self.oracle_speaking = True
        if self.listen is not None:  # mic is gated while the Oracle speaks
            self.listen.abort()
            stt.release(self)
            self.listen = None
        step = self.engine.step if self.engine else 0
        await self.send(S.OracleSayMsg(utt_id=utt, step=step, text=say.text, mood=say.mood, final=say.final))
        self.speak_task = asyncio.create_task(self._stream_voice(utt, say.text, cancel))
        return utt

    async def _stream_voice(self, utt: int, text: str, cancel: threading.Event) -> None:
        stats = StreamStats()
        header = struct.pack("<I", utt)
        try:
            async for pcm in tts.stream(text, self.lang, cancel, stats):
                if cancel.is_set():
                    break
                await self.send_bytes(header + pcm)
        except asyncio.CancelledError:
            stats.interrupted = True
            cancel.set()
        finally:
            if self.cancel is cancel and not cancel.is_set():
                self.cancel = None  # finished normally: nothing left to interrupt server-side
            rtf = stats.rtf if tts.available and not (stats.interrupted or cancel.is_set()) else None
            log.info("voice utt=%d lang=%s audio=%.1fs wall=%.1fs rtf=%s interrupted=%s", utt, self.lang,
                     stats.audio_seconds, stats.wall_seconds, f"{stats.rtf:.2f}" if stats.rtf else None,
                     stats.interrupted or cancel.is_set())
            await self.send(S.OracleAudioEndMsg(
                utt_id=utt, interrupted=stats.interrupted or cancel.is_set(),
                audio_seconds=round(stats.audio_seconds, 2), rtf=round(rtf, 2) if rtf else None))
            await self.send(S.TelemetryMsg(
                mimi_frames=stt.total_frames, text_tokens=stt.total_tokens,
                text_delay_s=stt.text_delay_s, tts_rtf=round(tts.last_rtf, 2) if tts.last_rtf and tts.available else None))

    # ------------------------------------------------------------------ effects
    async def run(self, effects) -> None:
        for e in effects:
            if isinstance(e, Say):
                utt = await self.speak(e)
                if e.final:
                    self.final_utt = utt
            elif isinstance(e, Note):
                await self.send(S.OracleNoteMsg(step=self.engine.step if self.engine else 0, text=e.text))
            elif isinstance(e, Shuffle):
                await self.send(S.ShuffleMsg(fan_size=e.fan_size))
            elif isinstance(e, Drawn):
                await self.send(S.CardDrawnMsg(slot=e.slot, fan_index=e.fan_index, card=card_view(e.card, self.lang)))
            elif isinstance(e, PlayerSaid):
                await self.send(S.PlayerSaidMsg(step=self.engine.step if self.engine else 0, text=e.text,
                                                source=e.source, stance=e.stance))
            elif isinstance(e, GameOver):
                await self.send(S.GameOverMsg(utt_id=self.final_utt or self.utt_id, summary=e.summary,
                                              theme_label=e.theme_label))
            elif isinstance(e, ReplayRequested):
                await self.send(S.ReplayReadyMsg())
        await self.send_state()

    # ------------------------------------------------------------------ listening (STT)
    def _on_stt(self, ev: STTEvent) -> None:
        if self.closed:
            return
        if ev.kind == "partial":
            asyncio.create_task(self.send(S.TranscriptMsg(text=ev.text, final=False)))
        elif ev.kind == "vad":
            asyncio.create_task(self.send(S.VadMsg(p_end=round(ev.p_end, 3), speaking=ev.speaking,
                                                   end_of_turn=ev.end_of_turn)))
            if (ev.end_of_turn and self.speaking_mode == "open" and self.listen is not None
                    and not self.listen.closed and self.listen.words):
                asyncio.create_task(self.finish_listening(ended_by_pause=True))
        elif ev.kind == "telemetry":
            asyncio.create_task(self.send(S.TelemetryMsg(
                mimi_frames=ev.mimi_frames, text_tokens=ev.text_tokens, text_delay_s=stt.text_delay_s,
                tts_rtf=round(tts.last_rtf, 2) if tts.last_rtf and tts.available else None)))

    async def start_listening(self) -> None:
        if not stt.available or self.engine is None or self.listen is not None:
            return
        if self.oracle_speaking:  # gated: only an explicit barge_in opens the mic mid-speech
            return
        if not stt.acquire(self):
            await self.send(S.ErrorMsg(message="stt_busy"))
            return
        self.listen = stt.stream(self, self._on_stt)

    async def finish_listening(self, ended_by_pause: bool = False) -> None:
        stream = self.listen
        if stream is None or self.finalizing:
            return
        self.finalizing = True
        try:
            text = await stream.finalize()
        finally:
            self.listen = None
            self.finalizing = False
            stt.release(self)
        await self.send(S.TranscriptMsg(text=text, final=True))
        if text and self.engine is not None:
            async with self.engine_lock:
                await self.run(self.engine.player_input(text, "voice", ended_by_pause=ended_by_pause))

    def feed_audio(self, data: bytes) -> None:
        if self.listen is not None and not self.oracle_speaking and not self.listen.closed:
            self.listen.feed(data)

    # ------------------------------------------------------------------ messages
    async def handle(self, msg) -> None:
        if isinstance(msg, S.PingMsg):
            await self.send(S.PongMsg())
            return
        if isinstance(msg, S.SetupMsg):
            await self.stop_speaking(interrupted=False)
            self.player_name, self.lang, self.speaking_mode = msg.player_name, msg.lang, msg.speaking_mode
            self.engine = Consultation(msg.player_name, msg.lang, msg.speaking_mode)
            async with self.engine_lock:
                await self.run(self.engine.start())
            return
        if isinstance(msg, S.ReplayMsg):
            await self.stop_speaking(interrupted=False)
            self.player_name = msg.player_name or self.player_name
            self.lang = msg.lang or self.lang
            self.speaking_mode = msg.speaking_mode or self.speaking_mode
            self.engine = Consultation(self.player_name or "Stranger", self.lang, self.speaking_mode)  # type: ignore[arg-type]
            self.final_utt = None
            async with self.engine_lock:
                await self.run(self.engine.start())
            return
        if isinstance(msg, S.SettingsMsg):
            if msg.lang:
                self.lang = msg.lang
                if self.engine:
                    self.engine.set_lang(msg.lang)
            if msg.speaking_mode:
                self.speaking_mode = msg.speaking_mode
                if self.engine:
                    self.engine.speaking_mode = msg.speaking_mode
            await self.send_state()
            return
        if isinstance(msg, S.PlaybackDoneMsg):
            if msg.utt_id == self.utt_id:
                self.oracle_speaking = False
            return
        if isinstance(msg, S.BargeInMsg):
            # Immediate cancel of the server TTS stream; the browser already flushed its PCM queue.
            was_speaking = self.oracle_speaking or (self.speak_task is not None and not self.speak_task.done())
            await self.stop_speaking(interrupted=True)
            if was_speaking and self.engine is not None:
                self.engine.barge_in()
            return
        if isinstance(msg, S.MicStartMsg):
            await self.start_listening()
            return
        if isinstance(msg, S.MicStopMsg):
            await self.finish_listening(ended_by_pause=False)
            return
        if self.engine is None:
            await self.send(S.ErrorMsg(message="setup_required"))
            return
        # Any UI action while she talks cuts her off cleanly first (zero overlap).
        if self.oracle_speaking or (self.speak_task is not None and not self.speak_task.done()):
            await self.stop_speaking(interrupted=True)
        async with self.engine_lock:
            eng = self.engine
            if isinstance(msg, S.ThemeMsg):
                await self.run(eng.choose_theme(msg.theme))
            elif isinstance(msg, S.FanPickMsg):
                await self.run(eng.pick(fan_index=msg.fan_index, position=msg.position))
            elif isinstance(msg, S.AdvanceStepMsg):
                await self.run(eng.advance())
            elif isinstance(msg, S.TextInputMsg):
                await self.run(eng.player_input(msg.text, "text"))

    async def close(self) -> None:
        self.closed = True
        if self.cancel:
            self.cancel.set()
        if self.speak_task:
            self.speak_task.cancel()
        if self.listen:
            self.listen.abort()
        stt.release(self)


@app.websocket("/ws/game")
async def ws_game(ws: WebSocket) -> None:
    await ws.accept()
    session = Session(ws)
    await session.send(S.HelloMsg(capabilities=capabilities(), oracle_image=oracle_image_url(),
                                  card_back=card_back_url(), background=background_url()))

    async def announce_when_ready() -> None:  # capabilities change once the models finish loading
        await asyncio.gather(tts.ready.wait(), stt.ready.wait())
        await session.send(S.HelloMsg(capabilities=capabilities(), oracle_image=oracle_image_url(),
                                      card_back=card_back_url(), background=background_url()))

    ready_task = asyncio.create_task(announce_when_ready())
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("bytes") is not None:
                session.feed_audio(message["bytes"])
                continue
            raw = message.get("text")
            if not raw:
                continue
            try:
                msg = S.parse_client_msg(raw)
            except ValidationError as exc:
                await session.send(S.ErrorMsg(message=f"bad_message: {exc.errors()[0].get('msg', '')}"))
                continue
            await session.handle(msg)
    except WebSocketDisconnect:
        pass
    finally:
        ready_task.cancel()
        await session.close()


# Static mounts last so /api and /ws routes win.
ASSETS_DIR.mkdir(exist_ok=True)
app.mount("/assets", StaticFiles(directory=ASSETS_DIR), name="assets")
app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")


def main() -> None:
    parser = argparse.ArgumentParser(description="Hilda the Séance Oracle server")
    parser.add_argument("--host", default=os.environ.get("HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "7860")))
    parser.add_argument("--mock-audio", action="store_true",
                        help="deterministic non-AI mode: tone voice, text/click input only")
    parser.add_argument("--no-stt", action="store_true", help="skip loading the speech recognizer")
    parser.add_argument("--log-level", default="info")
    args = parser.parse_args()
    CONFIG.mock_audio = CONFIG.mock_audio or args.mock_audio
    CONFIG.no_stt = CONFIG.no_stt or args.no_stt
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(name)s %(levelname)s %(message)s")
    for noisy in ("pocket_tts", "huggingface_hub", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    import uvicorn

    log.info("Hilda the Séance Oracle on http://%s:%d (mock_audio=%s)", args.host, args.port, CONFIG.mock_audio)
    uvicorn.run(app, host=args.host, port=args.port, log_level=args.log_level, ws_max_size=4 * 1024 * 1024)


if __name__ == "__main__":
    main()
