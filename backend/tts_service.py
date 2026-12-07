"""Oracle voice: Kyutai Pocket TTS on CPU (female, EN + FR), cancellable streaming.

Verified against pocket-tts 4.0.1:

* `TTSModel.load_model(language="english" | "french")` -> one model per language, on CPU.
* Public weights ship without voice cloning, so the Oracle uses the predefined female voices
  `eponine` (EN) and `estelle` (FR): `model.get_state_for_audio_prompt("eponine")`.
* The voice state is cached with `export_model_state(state, "voices/oracle_en.safetensors")` and
  reloaded with `model.get_state_for_audio_prompt(Path("voices/oracle_en.safetensors"))`.
* `model.generate_audio_stream(state, text, stop=threading.Event())` yields 1920-sample float32
  tensors at 24 kHz; setting `stop` ends generation within ~1 frame (cooperative cancellation).

Device: `ORACLE_TTS_DEVICE=auto|cuda|cpu` (default auto = CUDA when available). Pocket TTS is
designed for CPU, but on a laptop in a power-saving profile with a browser open, the CPU path
measured ~0.47x real time while CUDA held ~1.6x under the same load (~530 MB VRAM per language),
so CUDA is preferred whenever it exists. The model is moved with `model.to("cuda")` (verified:
flow LM and Mimi both follow); the voice state is re-imported onto the model's device.

With `mock=True` (or if Pocket TTS cannot load) a deterministic, non-AI tone "voice" is streamed
instead so the game stays playable everywhere.
"""

from __future__ import annotations

import asyncio
import logging
import math
import os
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import AsyncIterator

import numpy as np

log = logging.getLogger("oracle.tts")

SAMPLE_RATE = 24_000
CHUNK = 1920  # 80 ms

# Female predefined Pocket TTS voices (see pocket_tts.default_parameters / utils._ORIGINS...).
VOICE_CONFIG = {
    "en": {"language": "english", "voice": os.environ.get("ORACLE_VOICE_EN", "eponine")},
    "fr": {"language": "french", "voice": os.environ.get("ORACLE_VOICE_FR", "estelle")},
}


def prepare_text(text: str) -> str:
    """Strip typography the models were not trained on; keep apostrophes inside words."""
    text = text.replace("&", " and ").replace("…", "...")
    text = re.sub(r"[«»“”\"]", "", text)
    text = re.sub(r"(?<!\w)'|'(?!\w)", "", text)  # quote-wrapping single quotes, not "don't"
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class StreamStats:
    audio_seconds: float = 0.0
    wall_seconds: float = 0.0
    interrupted: bool = False

    @property
    def rtf(self) -> float | None:
        """Real-Time Factor as audio_duration / wall_time (>1 means faster than real time)."""
        if self.wall_seconds <= 0 or self.audio_seconds <= 0:
            return None
        return self.audio_seconds / self.wall_seconds


@dataclass
class _LangModel:
    model: object
    state: dict
    lock: threading.Lock = field(default_factory=threading.Lock)


class TTSService:
    def __init__(self, voices_dir: Path, mock: bool = False) -> None:
        self.voices_dir = Path(voices_dir)
        self.mock = mock
        self.models: dict[str, _LangModel] = {}
        self.ready = asyncio.Event()
        self.error: str | None = None
        self.last_rtf: float | None = None
        self.torch_device: str = "cpu"

    # ------------------------------------------------------------------ loading
    @property
    def available(self) -> bool:
        return not self.mock and len(self.models) == 2

    @property
    def device(self) -> str:
        return self.torch_device if self.available else "none (non-AI tone fallback)"

    @staticmethod
    def _pick_device() -> str:
        want = os.environ.get("ORACLE_TTS_DEVICE", "auto").lower()
        if want == "cpu":
            return "cpu"
        import torch

        if torch.cuda.is_available():
            return "cuda"
        if want == "cuda":
            log.warning("TTS: ORACLE_TTS_DEVICE=cuda but CUDA is unavailable; using CPU.")
        return "cpu"

    async def load(self) -> None:
        if self.mock:
            log.info("TTS: --mock-audio set, using deterministic non-AI tone voice.")
            self.ready.set()
            return
        try:
            await asyncio.to_thread(self._load_sync)
        except Exception as exc:  # pragma: no cover - depends on environment
            self.error = f"{type(exc).__name__}: {exc}"
            log.warning("TTS: Pocket TTS unavailable (%s); falling back to non-AI tone voice.", self.error)
            self.models.clear()
            self.mock = True
        finally:
            self.ready.set()

    def _load_sync(self) -> None:
        from pocket_tts import TTSModel, export_model_state  # verified public API

        self.voices_dir.mkdir(parents=True, exist_ok=True)
        self.torch_device = self._pick_device()
        for lang, cfg in VOICE_CONFIG.items():
            t0 = time.monotonic()
            model = TTSModel.load_model(language=cfg["language"])
            cache = self.voices_dir / f"oracle_{lang}.safetensors"
            if cache.exists():
                state = model.get_state_for_audio_prompt(cache)
                src = f"cache {cache.name}"
            else:
                state = model.get_state_for_audio_prompt(cfg["voice"])
                try:
                    export_model_state(state, cache)
                    src = f"voice '{cfg['voice']}' -> exported {cache.name}"
                except OSError as exc:  # read-only filesystem: keep the in-memory state
                    src = f"voice '{cfg['voice']}' (cache not written: {exc})"
            if self.torch_device != "cpu":
                model = model.to(self.torch_device)
                state = (model.get_state_for_audio_prompt(cache) if cache.exists()
                         else _to_device(state, self.torch_device))
            # Warm-up so the first real line starts quickly.
            for _ in model.generate_audio_stream(state, "Hm." if lang == "en" else "Hum."):
                pass
            self.models[lang] = _LangModel(model, state)
            log.info("TTS: %s ready on %s in %.1fs (%s)", lang, self.torch_device, time.monotonic() - t0, src)

    # ------------------------------------------------------------------ streaming
    async def stream(self, text: str, lang: str, cancel: threading.Event,
                     stats: StreamStats) -> AsyncIterator[bytes]:
        """Yield int16 little-endian PCM chunks (24 kHz mono) until done or `cancel` is set."""
        await self.ready.wait()
        text = prepare_text(text)
        if not text:
            return
        if self.available and lang in self.models:
            gen = self._stream_pocket(text, lang, cancel, stats)
        else:
            gen = self._stream_mock(text, cancel, stats)
        async for chunk in gen:
            yield chunk
        stats.interrupted = cancel.is_set()
        if stats.rtf is not None and not stats.interrupted:  # a cut-short line measures mostly startup
            self.last_rtf = stats.rtf

    async def _stream_pocket(self, text: str, lang: str, cancel: threading.Event,
                             stats: StreamStats) -> AsyncIterator[bytes]:
        lm = self.models[lang]
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[bytes | BaseException | None] = asyncio.Queue()

        def worker() -> None:
            try:
                with lm.lock:  # Pocket TTS models are not thread-safe
                    t0 = time.monotonic()
                    for chunk in lm.model.generate_audio_stream(lm.state, text, stop=cancel):
                        if cancel.is_set():
                            break
                        pcm = (chunk.clamp(-1.0, 1.0) * 32767.0).to(dtype=_torch_int16()).cpu().numpy().tobytes()
                        stats.audio_seconds += chunk.shape[-1] / SAMPLE_RATE
                        stats.wall_seconds = time.monotonic() - t0
                        loop.call_soon_threadsafe(queue.put_nowait, pcm)
            except BaseException as exc:  # pragma: no cover
                loop.call_soon_threadsafe(queue.put_nowait, exc)
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        thread = threading.Thread(target=worker, name="pocket-tts", daemon=True)
        thread.start()
        finished = False
        try:
            while True:
                item = await queue.get()
                if item is None:
                    finished = True
                    break
                if isinstance(item, BaseException):
                    log.error("TTS stream error: %s", item)
                    continue
                if cancel.is_set():
                    continue  # drain quickly; nothing more is sent after a barge-in
                yield item
        finally:
            if not finished:  # consumer went away (task cancelled): stop the generator thread
                cancel.set()

    async def _stream_mock(self, text: str, cancel: threading.Event,
                           stats: StreamStats) -> AsyncIterator[bytes]:
        """Deterministic non-AI 'voice': syllable-shaped harmonic tones paced at ~4x real time."""
        t0 = time.monotonic()
        buf = mock_voice(text)
        for i in range(0, len(buf), CHUNK):
            if cancel.is_set():
                break
            piece = buf[i:i + CHUNK]
            stats.audio_seconds += len(piece) / SAMPLE_RATE
            stats.wall_seconds = time.monotonic() - t0
            yield piece.tobytes()
            await asyncio.sleep(CHUNK / SAMPLE_RATE / 4)


def _to_device(obj, device: str):
    """Recursively move the tensors of a Pocket TTS model state onto `device`."""
    import torch

    if isinstance(obj, torch.Tensor):
        return obj.to(device)
    if isinstance(obj, dict):
        return {k: _to_device(v, device) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return type(obj)(_to_device(v, device) for v in obj)
    return obj


def _torch_int16():
    import torch

    return torch.int16


def mock_voice(text: str) -> np.ndarray:
    """Render text as a deterministic murmur (no ML): one tone burst per vowel group."""
    out: list[np.ndarray] = []
    syl = int(0.13 * SAMPLE_RATE)
    t = np.arange(syl) / SAMPLE_RATE
    env = np.sin(np.pi * np.arange(syl) / syl) ** 1.5
    for token in re.findall(r"[\w'’-]+|[.,;:!?]", text):
        if token in ".!?":
            out.append(np.zeros(int(0.32 * SAMPLE_RATE)))
            continue
        if token in ",;:":
            out.append(np.zeros(int(0.16 * SAMPLE_RATE)))
            continue
        n_syl = max(1, len(re.findall(r"[aeiouyàâéèêëîïôùûü]+", token.lower())))
        base = 185 + (sum(map(ord, token)) % 7) * 9
        for k in range(n_syl):
            f0 = base * (1.0 + 0.06 * math.sin(k * 1.7))
            wave = (np.sin(2 * np.pi * f0 * t) + 0.45 * np.sin(4 * np.pi * f0 * t)
                    + 0.2 * np.sin(6 * np.pi * f0 * t))
            out.append(0.12 * env * wave)
        out.append(np.zeros(int(0.05 * SAMPLE_RATE)))
    audio = np.concatenate(out) if out else np.zeros(CHUNK)
    return (np.clip(audio, -1, 1) * 32767).astype("<i2")
