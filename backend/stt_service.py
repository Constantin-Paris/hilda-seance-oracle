"""Player's voice: Kyutai `kyutai/stt-1b-en_fr` streaming transcription (FR + EN) on CUDA.

Verified against moshi 0.2.13 / torch 2.9.1+cu128 (RTX 3070 Laptop, ~2.6 GB VRAM):

* `CheckpointInfo.from_hf_repo("kyutai/stt-1b-en_fr")` -> `get_mimi(device)`,
  `get_moshi(device, dtype=torch.bfloat16)`, `get_text_tokenizer()`.
* `LMGen(lm, temp=0, temp_text=0)` stepped once per 1920-sample (80 ms, 12.5 Hz) Mimi frame.
  `stt_config.audio_delay_seconds == 0.5`: text arrives half a second behind the audio, so a
  final utterance is flushed by feeding ~0.5 s of silence.
* moshi wraps hot paths in `torch.compile`, which needs Triton (absent on Windows): we set
  `NO_TORCH_COMPILE=1` (moshi's own switch) when Triton is not importable.

Semantic end-of-turn ("semantic VAD"): the released stt-1b-en_fr checkpoint has no `extra_heads`
weights. If a checkpoint provides them we read the pause head from `step_with_extra_heads`;
otherwise the end-of-turn probability is derived from the same model's delayed text stream
(softmax probability of its padding token, smoothed, gated by the punctuation it writes), never
from a raw silence timer alone and never from a third-party model.

When CUDA is unavailable (CPU-only Space, Mac, `--mock-audio`) the service reports itself as
unavailable and the game falls back to deterministic text / chip / click input.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import importlib.util
import logging
import os
import re
import threading
from dataclasses import dataclass
from typing import Callable

import numpy as np

log = logging.getLogger("oracle.stt")

HF_REPO = os.environ.get("ORACLE_STT_REPO", "kyutai/stt-1b-en_fr")
FRAME = 1920
SAMPLE_RATE = 24_000
END_THRESHOLD = 0.8


@dataclass
class STTEvent:
    kind: str  # "partial" | "vad" | "telemetry"
    text: str = ""
    p_end: float = 0.0
    speaking: bool = False
    end_of_turn: bool = False
    mimi_frames: int = 0
    text_tokens: int = 0


class STTService:
    def __init__(self, mock: bool = False) -> None:
        self.mock = mock
        self.ready = asyncio.Event()
        self.error: str | None = None
        self._loaded = False
        self.device = "none"
        self.vad_source = "none"
        self.text_delay_s = 0.5
        self._executor = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="stt")
        self._owner: object | None = None
        self._owner_lock = threading.Lock()
        # Model handles (set in _load_sync)
        self._torch = None
        self.mimi = self.lm = self.gen = self.tok = None
        self._has_heads = False
        self._p_pad = 1.0
        self.total_frames = 0
        self.total_tokens = 0

    @property
    def available(self) -> bool:
        return self._loaded and not self.mock

    # ------------------------------------------------------------------ loading
    async def load(self) -> None:
        try:
            if self.mock:
                log.info("STT: --mock-audio set; voice input disabled (text/click fallback).")
                return
            try:
                import torch
            except ImportError:
                self.error = "torch not installed"
                log.warning("STT: torch not installed; text/click fallback.")
                return
            if not torch.cuda.is_available():
                self.error = "CUDA not available"
                log.warning("STT: CUDA not available; text/click fallback.")
                return
            await asyncio.get_running_loop().run_in_executor(self._executor, self._load_sync)
        except Exception as exc:  # pragma: no cover - environment dependent
            self.error = f"{type(exc).__name__}: {exc}"
            self._loaded = False
            log.warning("STT unavailable (%s); text/click fallback.", self.error)
        finally:
            self.ready.set()

    def _load_sync(self) -> None:
        if importlib.util.find_spec("triton") is None:
            os.environ.setdefault("NO_TORCH_COMPILE", "1")
        import torch
        from moshi.models import LMGen, loaders

        info = loaders.CheckpointInfo.from_hf_repo(HF_REPO)
        self.text_delay_s = float(info.stt_config.get("audio_delay_seconds", 0.5))
        self.mimi = info.get_mimi(device="cuda")
        self.tok = info.get_text_tokenizer()
        self.lm = info.get_moshi(device="cuda", dtype=torch.bfloat16)
        self._has_heads = len(self.lm.extra_heads) > 2
        self._pad_ids = (self.lm.text_padding_token_id, self.lm.end_of_text_padding_id)

        def on_logits(logits: torch.Tensor) -> None:
            probs = torch.softmax(logits[0, 0, 0].float(), dim=-1)
            self._p_pad = float(probs[self._pad_ids[0]].item())

        self.gen = LMGen(self.lm, temp=0, temp_text=0.0, on_text_logits_hook=on_logits)
        self.mimi.streaming_forever(1)
        self.gen.streaming_forever(1)
        self._torch = torch
        # Warm-up (CUDA kernels / allocator) then reset the streaming state.
        for _ in range(8):
            self._step(np.zeros(FRAME, dtype=np.float32))
        self._reset_sync()
        self.device = f"cuda ({torch.cuda.get_device_name(0)}, bfloat16)"
        self.vad_source = ("dedicated pause head (extra_heads)" if self._has_heads
                           else "text-stream semantic end-of-turn (padding probability + punctuation)")
        self._loaded = True
        log.info("STT: %s ready on %s; end-of-turn source: %s", HF_REPO, self.device, self.vad_source)

    # ------------------------------------------------------------------ low level (stt thread)
    def _reset_sync(self) -> None:
        self.mimi.reset_streaming()
        self.gen.reset_streaming()

    def _step(self, frame: np.ndarray) -> tuple[str | None, float | None]:
        torch = self._torch
        with torch.no_grad():
            x = torch.from_numpy(frame).to("cuda")[None, None]
            codes = self.mimi.encode(x)
            head_p = None
            if self._has_heads:
                out = self.gen.step_with_extra_heads(codes)
                if out is None:
                    return None, None
                tokens, heads = out
                head_p = float(heads[2][0, 0, 0].item())
            else:
                tokens = self.gen.step(codes)
                if tokens is None:
                    return None, None
            tid = int(tokens[0, 0, 0].item())
        self.total_frames += 1
        if tid in self._pad_ids:
            return None, head_p
        self.total_tokens += 1
        return self.tok.id_to_piece(tid).replace("▁", " "), head_p

    # ------------------------------------------------------------------ ownership
    def acquire(self, owner: object) -> bool:
        """One live stream at a time (the streaming state lives on the shared model)."""
        with self._owner_lock:
            if self._owner is None or self._owner is owner:
                self._owner = owner
                return True
            return False

    def release(self, owner: object) -> None:
        with self._owner_lock:
            if self._owner is owner:
                self._owner = None

    def stream(self, owner: object, on_event: Callable[[STTEvent], None]) -> "STTStream":
        return STTStream(self, owner, on_event)


class STTStream:
    """One player utterance: feed PCM, receive partials + end-of-turn, then finalize."""

    def __init__(self, svc: STTService, owner: object, on_event: Callable[[STTEvent], None]) -> None:
        self.svc = svc
        self.owner = owner
        self.on_event = on_event
        self.loop = asyncio.get_running_loop()
        self.words: list[str] = []
        self._pending = np.zeros(0, dtype=np.float32)
        self._ema_pad = 0.0
        self._streak = 0
        self.p_end = 0.0
        self.end_of_turn = False
        self.closed = False
        self._futures: list[concurrent.futures.Future] = []
        self._reset_future = svc._executor.submit(svc._reset_sync)

    @property
    def text(self) -> str:
        return re.sub(r"\s+", " ", "".join(self.words)).strip()

    def _emit(self, ev: STTEvent) -> None:
        self.loop.call_soon_threadsafe(self.on_event, ev)

    def feed(self, pcm_int16: bytes) -> None:
        if self.closed:
            return
        samples = np.frombuffer(pcm_int16, dtype="<i2").astype(np.float32) / 32768.0
        self._pending = np.concatenate([self._pending, samples])
        while len(self._pending) >= FRAME:
            frame, self._pending = self._pending[:FRAME].copy(), self._pending[FRAME:]
            self._futures.append(self.svc._executor.submit(self._process, frame, True))
        self._futures = [f for f in self._futures if not f.done()]

    def _process(self, frame: np.ndarray, live: bool) -> None:
        word, head_p = self.svc._step(frame)
        if word:
            self.words.append(word)
            self._streak = 0
            self._emit(STTEvent("partial", text=self.text))
        elif self.words:
            self._streak += 1
        self._update_end(head_p)
        if live and self.svc.total_frames % 2 == 0:
            self._emit(STTEvent("vad", p_end=self.p_end, speaking=bool(self.words) and self._streak < 4,
                                end_of_turn=self.end_of_turn))
            self._emit(STTEvent("telemetry", mimi_frames=self.svc.total_frames,
                                text_tokens=self.svc.total_tokens))

    def _update_end(self, head_p: float | None) -> None:
        """Semantic end-of-turn probability (see module docstring)."""
        if not self.words:
            self.p_end = 0.0
            return
        if head_p is not None:  # checkpoint with a dedicated pause head
            p = head_p
        else:
            self._ema_pad = 0.7 * self._ema_pad + 0.3 * self.svc._p_pad
            text = self.text
            last = text[-1:]
            trailing = text.endswith(("...", "…"))  # the model heard a trailing-off, unfinished thought
            s = self._streak
            ramp = lambda a, b: min(1.0, max(0.0, (s - a) / max(1, b - a)))  # noqa: E731
            if last in ".?!" and not trailing:  # the model closed the sentence: likely finished,
                # but leave ~1.5 s of grace so a breath between two sentences is not cut off.
                p = self._ema_pad * ramp(6, 20)
            elif last in ",;:…" or trailing:  # mid-thought breath: hold on
                p = 0.6 * self._ema_pad * ramp(0, 10) + 0.4 * ramp(18, 32)
            else:
                p = 0.7 * self._ema_pad * ramp(0, 12) + 0.3 * ramp(16, 28)
        self.p_end = float(min(1.0, max(0.0, p)))
        if self.p_end >= END_THRESHOLD and not self.end_of_turn:
            self.end_of_turn = True

    async def finalize(self) -> str:
        """Flush the 0.5 s delayed text with silence and return the transcript."""
        if self.closed:
            return self.text
        self.closed = True
        tail = self._pending
        if len(tail):
            tail = np.concatenate([tail, np.zeros(FRAME - len(tail) % FRAME, dtype=np.float32)])
        n_flush = int((self.svc.text_delay_s + 0.3) * SAMPLE_RATE / FRAME) + 1
        frames = [tail[i:i + FRAME] for i in range(0, len(tail), FRAME)]
        frames += [np.zeros(FRAME, dtype=np.float32)] * n_flush
        futs = [self.svc._executor.submit(self._process, f, False) for f in frames]
        await asyncio.gather(*(asyncio.wrap_future(f) for f in futs))
        text = self.text
        self._emit(STTEvent("vad", p_end=1.0 if text else 0.0, speaking=False, end_of_turn=True))
        return text

    def abort(self) -> None:
        self.closed = True
