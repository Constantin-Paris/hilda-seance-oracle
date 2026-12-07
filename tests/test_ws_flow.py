"""End-to-end WebSocket test for /ws/game: full consultation in French and English.

    python tests/test_ws_flow.py --mode mock   # deterministic, non-AI (any machine)
    python tests/test_ws_flow.py --mode ai     # real Pocket TTS (+ Kyutai STT voice turns if CUDA)

It starts the real server (`python -m backend.main`) on a free port and plays every step:
setup -> theme (shuffle) -> advance -> 3 draws (voice/click/position) + answers -> Oracle-concluded
final -> game_over -> replay. It also checks barge-in (server TTS cancel + interrupted flag, no
audio after the cut), binary audio framing, the 9:16 card placeholders, and that the Oracle never
names the tech. In AI mode with CUDA, answers are *spoken*: Pocket TTS renders the player's words
and they are streamed as microphone PCM through the real kyutai/stt-1b-en_fr pipeline.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import websockets

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from backend.oracle_engine import FORBIDDEN_SPOKEN_TERMS  # noqa: E402


class Client:
    def __init__(self, ws):
        self.ws = ws
        self.msgs: list[dict] = []
        self.audio: dict[int, int] = {}  # utt_id -> bytes received
        self.audio_after_cut: dict[int, int] = {}
        self.cut: set[int] = set()
        self.mark = 0  # messages caused by an action arrive after the action was sent
        self.consumed: set[int] = set()
        self._task = asyncio.create_task(self._reader())

    async def _reader(self):
        async for m in self.ws:
            if isinstance(m, bytes):
                (utt,) = struct.unpack("<I", m[:4])
                assert (len(m) - 4) % 2 == 0, "PCM payload must be int16"
                self.audio[utt] = self.audio.get(utt, 0) + len(m) - 4
                if utt in self.cut:
                    self.audio_after_cut[utt] = self.audio_after_cut.get(utt, 0) + 1
            else:
                self.msgs.append(json.loads(m))

    async def send(self, **msg):
        if msg["type"] not in ("playback_done", "mic_start", "mic_stop"):
            self.mark = len(self.msgs)
        await self.ws.send(json.dumps(msg))

    async def wait_for(self, pred, timeout=60.0, desc=""):
        """Wait for an unconsumed message received since the last action that matches pred."""
        t0 = time.monotonic()
        while time.monotonic() - t0 < timeout:
            for i in range(self.mark, len(self.msgs)):
                if i not in self.consumed and pred(self.msgs[i]):
                    self.consumed.add(i)
                    return self.msgs[i]
            await asyncio.sleep(0.02)
        said = [m["text"] for m in self.msgs if m["type"] in ("player_said", "oracle_say")][-3:]
        raise AssertionError(f"timeout waiting for {desc}; last msgs: {[m['type'] for m in self.msgs[-8:]]}; "
                             f"last lines: {said}")

    def typ(self, t, **kw):
        return lambda m: m["type"] == t and all(m.get(k) == v for k, v in kw.items())

    async def oracle_line(self, timeout=120.0, play=True):
        """Next oracle_say; wait until its audio ends, then report playback_done like the browser."""
        say = await self.wait_for(self.typ("oracle_say"), timeout, "oracle_say")
        end = await self.wait_for(self.typ("oracle_audio_end", utt_id=say["utt_id"]), timeout, "audio_end")
        if play:
            await self.send(type="playback_done", utt_id=say["utt_id"])
        return say, end


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def speech_pcm(tts_models, lang: str, text: str) -> bytes:
    model, state = tts_models[lang]
    audio = model.generate_audio(state, text).numpy()
    audio = np.concatenate([np.zeros(4800, np.float32), audio, np.zeros(int(0.6 * 24000), np.float32)])
    return (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()


async def speak_closed_mic(c: Client, pcm: bytes) -> dict:
    """Push-to-talk: mic_start, stream 40 ms packets in real time, mic_stop -> final transcript."""
    c.mark = len(c.msgs)  # speaking is the player's action
    await c.send(type="mic_start")
    for i in range(0, len(pcm), 1920):
        await c.ws.send(pcm[i:i + 1920])
        await asyncio.sleep(0.04)
    await c.send(type="mic_stop")
    return await c.wait_for(lambda m: m["type"] == "transcript" and m["final"], 30, "final transcript")


async def play_consultation(url: str, lang: str, caps_expect: str, tts_models=None) -> dict:
    report: dict = {"lang": lang, "says": []}
    async with websockets.connect(url, max_size=None) as ws:
        c = Client(ws)
        hello = await c.wait_for(c.typ("hello"), 10, "hello")
        caps = hello["capabilities"]
        report["caps"] = caps
        voice = bool(caps["stt"]) and tts_models is not None
        name = "Constantin"
        T = (lambda fr, en: fr if lang == "fr" else en)

        # ---- Setup modals -> Step 1 welcome
        await c.send(type="setup", player_name=name, lang=lang, speaking_mode="closed")
        st = await c.wait_for(c.typ("state"), 10, "state")
        assert st["step"] == 1 and st["awaiting"] == "theme" and st["player_name"] == name
        welcome, end = await c.oracle_line()
        assert name in welcome["text"] and end["audio_seconds"] > 0 and c.audio.get(welcome["utt_id"], 0) > 0
        report["says"].append(welcome["text"])
        report["first_rtf"] = end["rtf"]

        # ---- Barge-in during the theme line: server must cancel TTS and flag it interrupted
        await c.send(type="text_input", text=T("Travail et argent", "Work and money"))
        shuffle = await c.wait_for(c.typ("shuffle"), 10, "shuffle")
        assert shuffle["fan_size"] == 14
        say = await c.wait_for(c.typ("oracle_say"), 10, "theme line")
        report["says"].append(say["text"])
        st = await c.wait_for(c.typ("state"), 5, "state")
        assert st["theme"] == "work" and st["awaiting"] == "advance"
        assert not any(m["type"] == "oracle_interrupted" for m in c.msgs), "spurious interrupt of a finished line"
        while c.audio.get(say["utt_id"], 0) < 3840:  # let a couple of chunks arrive
            await asyncio.sleep(0.01)
        await c.send(type="barge_in", utt_id=say["utt_id"])
        intr = await c.wait_for(c.typ("oracle_interrupted", utt_id=say["utt_id"]), 5, "interrupted")
        # Count only audio sent after the server confirmed the cut: chunks already in flight over a real
        # network are expected (and dropped by the browser, which mutes the line the moment you interrupt).
        c.cut.add(say["utt_id"])
        end = await c.wait_for(c.typ("oracle_audio_end", utt_id=say["utt_id"]), 5, "audio_end after cut")
        assert end["interrupted"] is True
        await asyncio.sleep(0.3)
        report["chunks_after_cut"] = c.audio_after_cut.get(say["utt_id"], 0)
        assert report["chunks_after_cut"] <= 1, "audio kept flowing after barge-in"

        # ---- Player-gated advance -> Step 2 (the Oracle opens with the snap-jaw barge-in quip)
        await c.send(type="advance_step")
        say, _ = await c.oracle_line()
        report["says"].append(say["text"])
        assert T("mâchoire", "jaw") in say["text"], "barge-in quip missing"
        notes = [m["text"] for m in c.msgs if m["type"] == "oracle_note"]
        assert any(T("interromps", "interrupt") in n for n in notes)

        answers = [
            T("Je veux changer de cap, mais j'ai peur.", "I want to change my job and start over, I think."),
            T("Peut-être, je ne sais pas, partir loin.", "Maybe, I don't know, opening a little bakery."),
            T("Oui, je vais enfin parler à mon patron.", "Yes, I will finally talk to my boss."),
        ]
        picks = [
            ("voice", T("Je prends une carte au centre.", "Take the center card.")),
            ("click", 3),
            ("text", T("je prends une carte à droite", "draw on the right")),
        ]
        for step_i, ((kind, pick), answer) in enumerate(zip(picks, answers)):
            slot = step_i
            if kind == "click":
                await c.send(type="fan_pick", fan_index=pick)
            elif kind == "voice" and voice:
                tr = await speak_closed_mic(c, speech_pcm(tts_models, lang, pick))
                report.setdefault("voice_transcripts", []).append(tr["text"])
            else:
                await c.send(type="text_input", text=pick)
            drawn = await c.wait_for(c.typ("card_drawn", slot=slot), 30, f"card_drawn {slot}")
            card = drawn["card"]
            assert card["name"] and card["svg_sigil"].startswith("<g")
            assert card["asset_url"] is None or card["asset_url"].startswith("/assets/cards/")
            fan_len = 14 - slot  # the fan shrinks by one card per draw
            expected = {"voice": fan_len // 2, "click": pick, "text": fan_len - 1}[kind]  # center / index / right
            assert drawn["fan_index"] == expected, (kind, drawn["fan_index"], expected)
            reveal, _ = await c.oracle_line()
            report["says"].append(reveal["text"])
            assert card["name"] in reveal["text"]
            st = await c.wait_for(c.typ("state"), 5, "state")
            assert st["progress"] == slot + 1 and st["awaiting"] == "answer"

            # Answer: spoken (STT) when available, else typed
            if voice and step_i != 1:
                tr = await speak_closed_mic(c, speech_pcm(tts_models, lang, answer))
                report.setdefault("voice_transcripts", []).append(tr["text"])
                said = await c.wait_for(c.typ("player_said"), 30, "player_said (voice)")
                assert said["source"] == "voice"
            else:
                await c.send(type="text_input", text=answer)
                said = await c.wait_for(c.typ("player_said"), 10, "player_said")
            assert said["stance"] in ("bold", "hesitant", "guarded", "open")
            resp, _ = await c.oracle_line()
            report["says"].append(resp["text"])
            assert T("étape suivante", "next step") in resp["text"], resp["text"]  # reaction ends with the advance hint
            report.setdefault("stances", []).append(said["stance"])

            # Player-gated advance (voice command in FR/EN on the 2nd step)
            if step_i == 1:
                await c.send(type="text_input", text=T("étape suivante", "next step"))
            else:
                await c.send(type="advance_step")
            if step_i < 2:
                nxt, _ = await c.oracle_line()
                report["says"].append(nxt["text"])

        # ---- Step 5: Oracle-concluded final conclusion, then game_over (Step 6 replay modal)
        final, end = await c.oracle_line(timeout=180)
        report["says"].append(final["text"])
        assert final["final"] is True and not end["interrupted"]
        assert name in final["text"]
        go = await c.wait_for(c.typ("game_over"), 10, "game_over")
        assert go["utt_id"] == final["utt_id"]
        st = await c.wait_for(c.typ("state"), 5, "state")
        assert st["step"] == 5 and st["awaiting"] == "replay" and st["progress"] == 3

        # ---- Voice/text replay intent -> replay_ready; then replay restarts at Step 1
        await c.send(type="text_input", text=T("rejouer", "play again"))
        await c.wait_for(c.typ("replay_ready"), 5, "replay_ready")
        await c.send(type="replay", player_name=name, lang=lang, speaking_mode="open")
        st = await c.wait_for(lambda m: m["type"] == "state" and m["step"] == 1, 10, "replay state")
        assert st["progress"] == 0 and st["speaking_mode"] == "open"
        await c.oracle_line()

        # ---- Persona rule: never name the tech aloud
        for text in report["says"]:
            for term in FORBIDDEN_SPOKEN_TERMS:
                assert not re.search(rf"\b{re.escape(term)}", text.lower()), f"Oracle said {term!r}: {text}"
        report["notes"] = len([m for m in c.msgs if m["type"] == "oracle_note"])
        report["telemetry"] = [m for m in c.msgs if m["type"] == "telemetry"][-1]
        report["vad_events"] = len([m for m in c.msgs if m["type"] == "vad"])
        c._task.cancel()
    return report


def load_player_voice():
    """Pocket TTS models used only to *simulate the player's voice* for the STT pipeline."""
    from pocket_tts import TTSModel

    out = {}
    for lang, (lname, voice) in {"en": ("english", "alba"), "fr": ("french", "estelle")}.items():
        m = TTSModel.load_model(language=lname)
        cache = ROOT / "voices" / f"oracle_{lang}.safetensors"
        out[lang] = (m, m.get_state_for_audio_prompt(cache if cache.exists() else voice))
    return out


async def run(mode: str) -> int:
    port = free_port()
    args = [sys.executable, "-m", "backend.main", "--port", str(port)]
    if mode == "mock":
        args.append("--mock-audio")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", HF_HUB_DISABLE_SYMLINKS_WARNING="1")
    log = open(ROOT / "tests" / f"server_{mode}.log", "w", encoding="utf-8")
    proc = subprocess.Popen(args, cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        url = f"ws://127.0.0.1:{port}/ws/game"
        for _ in range(200):
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                await asyncio.sleep(0.1)
        tts_models = load_player_voice() if mode == "ai" else None
        if mode == "ai":  # wait until the server finished loading both Kyutai models
            import urllib.request
            for _ in range(600):
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health") as r:
                    h = json.load(r)
                if h["tts_ready"] and h["stt_ready"]:
                    break
                await asyncio.sleep(0.5)
        failures = 0
        for lang in ("fr", "en"):
            t0 = time.monotonic()
            try:
                rep = await play_consultation(url, lang, mode, tts_models)
            except (AssertionError, websockets.ConnectionClosed) as exc:
                failures += 1
                import traceback
                print(f"[{mode}/{lang}] FAIL: {exc!r}")
                traceback.print_exc(limit=-2)
                continue
            caps = rep["caps"]
            print(f"[{mode}/{lang}] PASS in {time.monotonic() - t0:.1f}s | tts={caps['tts']} "
                  f"stt={caps['stt']} ({caps['stt_device']}) | first-line RTF={rep['first_rtf']} | "
                  f"chunks after barge-in={rep['chunks_after_cut']} | stances={rep['stances']} | "
                  f"notes={rep['notes']} | vad events={rep['vad_events']} | telemetry={rep['telemetry']}")
            for t in rep.get("voice_transcripts", []):
                print(f"    heard: {t!r}")
            print(f"    final: {rep['says'][-1][:220]}...")
        return failures
    finally:
        proc.terminate()
        try:
            proc.wait(10)
        except subprocess.TimeoutExpired:
            proc.kill()
        log.close()


def test_ws_flow_mock():  # pytest entry point (no models required)
    assert asyncio.run(run("mock")) == 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["mock", "ai"], default="mock")
    sys.exit(asyncio.run(run(ap.parse_args().mode)))
