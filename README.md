---
title: Hilda the Séance Oracle
emoji: 🔮
colorFrom: green
colorTo: yellow
sdk: docker
app_port: 7860
pinned: false
license: mit
models:
  - kyutai/stt-1b-en_fr
  - kyutai/pocket-tts-without-voice-cloning
  - kyutai/tts-voices
short_description: A 5-minute bilingual voice tarot séance, 100% Kyutai models
---

# Hilda the Séance Oracle

A five-minute, bilingual (**Français / English**) voice consultation with a wry, *Tales from the Crypt*-style
female Oracle. Speak to her or type, draw three Major Arcana from the fan, answer her questions, and she
weaves your own words into a final reading.

**All AI comes from Kyutai, and nothing else:**

| Role | Model | Runs on |
|---|---|---|
| Player voice → text (FR/EN) + end-of-turn | [`kyutai/stt-1b-en_fr`](https://huggingface.co/kyutai/stt-1b-en_fr) via `moshi` | NVIDIA GPU, `torch.bfloat16` |
| Oracle voice (FR/EN, female) | [`pocket-tts`](https://huggingface.co/kyutai/pocket-tts) | NVIDIA GPU when available, else CPU |
| Readings, intents, card picks, stance, phrase echo | deterministic rule engine (`backend/oracle_engine.py`) | CPU, no ML |

There are no LLM calls and no third-party models (no Whisper, Silero, etc.). `--mock-audio` mode uses no
AI at all.

---

## Play it

- **Online:** https://chakoh-hilda-lobby.hf.space (Chrome or Edge recommended; allow the microphone).
  This free lobby wakes two GPU copies of the game (NVIDIA L4 and A10G) and sends you to the first one ready,
  so a busy GPU pool never blocks the game. Waking takes 1 to 5 minutes; see `lobby/`.
- **Locally, the simplest way (Linux + NVIDIA GPU, Docker with the NVIDIA Container Toolkit).** This is the exact
  image that runs the online Space:

  ```bash
  git clone https://github.com/Constantin-Paris/hilda-seance-oracle && cd hilda-seance-oracle
  docker build -t hilda .
  docker run --rm --gpus all -p 7860:7860 hilda
  # open http://localhost:7860 once the log says both models are ready (first boot downloads ~3 GB of weights)
  ```

  `localhost` counts as a secure origin, so the browser allows the microphone without HTTPS. Running on a remote
  GPU box? Forward the port (`ssh -L 7860:localhost:7860 <host>`) and open `http://localhost:7860` locally.
- **Without Docker:** see the quick start below. On Linux, prefix the run command with `NO_TORCH_COMPILE=1` to
  match the tested setup (it skips `torch.compile`, which needs a C compiler and adds warm-up time).

## Quick start (local)

Requirements: Python 3.11–3.14. An NVIDIA GPU is optional; without one you get voice output plus text/click input.

```bash
# 1. Install uv (or use pip, see below)
python -m pip install uv

# 2. Create the env and install everything (torch comes from the CUDA 12.8 index on Windows/Linux)
uv sync --extra ai --extra test

# 3. Run. Port = $PORT or 7860
uv run python -m backend.main
# open http://localhost:7860
```

With pip instead of uv:

```bash
python -m venv .venv && . .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install "torch>=2.5,<2.10" --index-url https://download.pytorch.org/whl/cu128   # or /whl/cpu
pip install fastapi "uvicorn[standard]" pydantic "numpy>=2,<2.3" moshi==0.2.13 "pocket-tts>=4.0.1,<5" \
    "sentencepiece>=0.2.1,<0.3" "safetensors>=0.4,<0.8" "huggingface_hub>=0.24,<1.0" websockets
python -m backend.main
```

### Options

| Flag / env var | Effect |
|---|---|
| `--mock-audio` / `ORACLE_MOCK_AUDIO=1` | Fully deterministic, non-AI mode: a tone "murmur" replaces the voice and input is text/click. Runs on any PC with only the core deps. |
| `--no-stt` / `ORACLE_NO_STT=1` | Keep the Pocket TTS voice and skip loading the speech recognizer. |
| `--host`, `--port` / `HOST`, `PORT` | Bind address (default `127.0.0.1`, port `7860`). |
| `ORACLE_TTS_DEVICE` | `auto` (default: GPU if CUDA is available), `cuda` or `cpu` for the Oracle's voice. |
| `ORACLE_VOICE_EN`, `ORACLE_VOICE_FR` | Predefined Pocket TTS voice (default `eponine` / `estelle`, both female; `anna` is the brighter alternative). Delete `voices/*.safetensors` after changing. |

First boot downloads the weights from Hugging Face (about 2.5 GB for STT and a few hundred MB for TTS) and
writes `voices/oracle_en.safetensors` / `voices/oracle_fr.safetensors`. Later boots load in seconds.
`GET /api/health` reports model readiness and capabilities.

### Verified environment notes

These were checked against the installed packages (see SPEC §14.3):

- `moshi==0.2.13` requires `torch<2.10`. The tested build is `torch 2.9.1+cu128` on an RTX 3070 Laptop GPU (8 GB), and STT uses about 2.6 GB of VRAM.
- `moshi` uses `torch.compile`, which needs Triton. Triton isn't available on Windows, so the server sets `NO_TORCH_COMPILE=1` automatically when it's missing.
- The public Pocket TTS weights don't include voice cloning, so the Oracle uses its built-in female voices.
- Pocket TTS is built for the CPU, but on a laptop in a power-saving profile with the game open in the browser, the CPU path measured about 0.45× real time (the voice can't keep up). On the RTX 3070 it holds 1.3–1.9× under the same conditions, using about 530 MB of VRAM per language, so the server uses the GPU whenever CUDA exists.
- The speech recognizer is loaded before the voice. It records CUDA graphs once during its warm-up, and that recording fails if Pocket TTS has already started work on the GPU. After warm-up it only replays them, so both models share the GPU safely.
- The released `stt-1b-en_fr` checkpoint has no dedicated pause-prediction head. End-of-turn is computed from the same model's delayed text stream instead, as explained in the in-game **?** drawer.

---

## How to play

1. **Start Game**, then enter your name and pick **Français / English**.
2. Choose **Open Mic** or **Closed Mic**:
   - Open Mic: she listens when it's your turn and waits until your thought is finished. The crystal's ring is amber while you think and turns emerald when your turn ends.
   - Closed Mic: hold **Space** or the **Speak** button while you talk.
3. Step 1: choose a theme (*Amour et relations / Love & Relationships*, *Travail et argent / Work & Money*, *Développement personnel et introspection / Personal Growth & Introspection*). The deck shuffles.
4. Steps 2–4: draw a card by clicking it or by saying *"je prends une carte à gauche / au centre / à droite"*, *"take the center card"*, *"draw on the right"*, or a card name. Then answer her question. You decide when to move on (*"suivant"*, *"étape suivante"*, *"next step"*, or **Next Step**).
5. Step 5: she gives the final conclusion herself. Step 6: the **Replay** modal appears (*"rejouer"*, *"play again"*).

**Barge-in:** press **Space** or **Speak** while she talks. Her audio stops immediately, the server
cancels generation, and the parchment marks the line **[Interrupted]**. Every voice action also has a
click or text equivalent.

---

## Art drop-in guide (`assets/`)

Drop files in and reload the page; no restart is needed. Any of `.png .jpg .jpeg .webp .gif .avif` works.

| Path | Ratio | Notes |
|---|---|---|
| `assets/oracle/oracle_1x1.png` (or any image in that folder) | **1:1** | Static Oracle portrait behind the crystal ball. Without one, an SVG hooded figure is used. |
| `assets/background/background.jpg` (or any image in that folder) | **16:9** (any wide ratio) | Full-screen table art, anchored to the bottom so the tabletop stays visible. Without one, the procedural low-poly table is drawn. |
| `assets/cards/back.png` | **9:16** | Card back for the fan. Without one, a woodcut CSS back is used. |
| `assets/cards/<file>` | **9:16** | Card faces, matched by arcana number: `major_NN_<anything>` (e.g. `major_07_chariot.jpg`), `NN_<anything>`, or the exact stems below. A missing face shows a clean placeholder with the card's numeral, sigil and name. |

The 14-card deck: `00_the_fool` · `01_the_magician` · `02_the_high_priestess` · `03_the_empress` ·
`06_the_lovers` · `07_the_chariot` · `08_strength` · `09_the_hermit` · `10_wheel_of_fortune` · `13_death` ·
`15_the_devil` · `16_the_tower` · `17_the_star` · `18_the_moon`

If your Oracle art paints its own crystal ball, line up the glowing dynamic crystal by editing
`--crystal-x / --crystal-y / --crystal-size` on `.oracle-stage` in `frontend/styles.css`. The defaults
(`50.15% / 70.1% / 33%`) were measured on the bundled portrait by fitting a circle to its glass.

---

## Deploy to Hugging Face Spaces (Docker)

The YAML frontmatter above (`sdk: docker`, `app_port: 7860`) makes this repo a valid Space as-is.

```bash
git remote add space https://huggingface.co/spaces/<you>/hilda-the-seance-oracle
git push space main
```

- The `Dockerfile` bundles `frontend/`, `backend/`, `assets/` and `voices/`, runs as UID 1000, and serves on `$PORT` (7860).
- **CPU Basic Space:** the Pocket TTS voice works and input is text/click, since there's no CUDA for STT. For a much smaller image, set the Space variable `TORCH_INDEX_URL=https://download.pytorch.org/whl/cpu`; Spaces pass variables as build args.
- **GPU Space (T4/L4…):** full voice input with `kyutai/stt-1b-en_fr` on CUDA.
- Spaces serve over HTTPS, which browsers require for microphone access. The client picks `wss://` automatically.
- Files over 10 MB must go through Git LFS on the Hub. The bundled voice caches (6–8 MB) and Oracle art (4 MB) are under that limit.

Local Docker:

```bash
docker build -t hilda .
docker run --rm -p 7860:7860 hilda                 # CPU
docker run --rm --gpus all -p 7860:7860 hilda      # NVIDIA
```

## GitHub

Push the repository as usual. `.venv/` is ignored. Keeping `voices/*.safetensors` saves the first-boot
voice computation, and they're regenerated if deleted. Reviewers without a GPU can use
`python -m backend.main --mock-audio`, or the CPU path (voice output plus text input).

---

## macOS browser compatibility

Tested design targets: Safari 16+, Chrome, Firefox and Edge on macOS.

- **Autoplay:** audio starts only after the **Start Game** click, and `webkitAudioContext` is used as a fallback.
- **Sample rates:** Safari often ignores requested sample rates (44.1 or 48 kHz). The mic is captured at the device rate and resampled to 24 kHz in JS. The Oracle's 24 kHz PCM is played through 24 kHz `AudioBuffer`s, which the browser resamples.
- **Mic capture:** uses `AudioWorklet`, with a `ScriptProcessorNode` fallback for older Safari. It requires `https://` or `http://localhost`.
- **Space key:** `preventDefault()` stops Safari from scrolling. The key is ignored while you type in a text field.
- **CSS:** `-webkit-backdrop-filter` and `-webkit-backface-visibility` are included, and no build step or polyfills are needed.
- **Running the server on a Mac:** there's no CUDA, so you get the Pocket TTS voice on CPU with text/click input, or `--mock-audio`.

---

## Tests

```bash
python tests/test_ws_flow.py --mode mock   # any machine, no models
python tests/test_ws_flow.py --mode ai     # real Pocket TTS + (with CUDA) spoken turns through Kyutai STT
```

The test starts the real server and plays the full journey in **French and English**:

- setup, theme with shuffle, gated advances, and three draws (spoken pick, click, and text position)
- answers, which are spoken via STT when available
- the Oracle-concluded final, `game_over`, and replay

It also checks:

- **barge-in:** the server cancels and nothing is streamed after the cut
- binary audio framing and placeholder card data
- that the Oracle never names the tech aloud

## Layout

```
backend/   main.py (FastAPI + /ws/game) · oracle_engine.py · tts_service.py · stt_service.py · schemas.py
frontend/  index.html · styles.css · app.js   (vanilla, served as-is)
assets/    oracle/ (1:1) · cards/ (9:16)
voices/    cached Oracle voice states (.safetensors)
tests/     test_ws_flow.py
```

## Credits & licences

Hilda listens and speaks only through Kyutai's openly released models. Thank you, Kyutai.

| Component | Author | Licence |
|---|---|---|
| Speech recognition: [`kyutai/stt-1b-en_fr`](https://huggingface.co/kyutai/stt-1b-en_fr) (Delayed Streams Modeling) | [Kyutai](https://kyutai.org) | [CC-BY 4.0](https://creativecommons.org/licenses/by/4.0/) |
| Voice synthesis: [`kyutai/pocket-tts-without-voice-cloning`](https://huggingface.co/kyutai/pocket-tts-without-voice-cloning) | Kyutai | CC-BY 4.0 |
| [`moshi`](https://github.com/kyutai-labs/moshi) Python package (STT inference) | Kyutai | MIT |
| [`pocket-tts`](https://github.com/kyutai-labs/pocket-tts) Python package (TTS inference) | Kyutai | MIT |
| English voice `eponine`: speaker p262 of the [CSTR VCTK Corpus](https://datashare.ed.ac.uk/handle/10283/3443), via [`kyutai/tts-voices`](https://huggingface.co/kyutai/tts-voices) | Centre for Speech Technology Research, University of Edinburgh | CC-BY 4.0 |
| French voice `estelle` (`unmute-prod-website/developpeuse-3.wav`), via `kyutai/tts-voices` | Kyutai | CC0 |

No model weights or voice recordings are modified; they are downloaded from Hugging Face at start-up.
The candle-drone music and sound effects are synthesized in the browser; fonts are system fonts.

Game code, writing and design: LaFayGames, under the [MIT licence](LICENSE). Made as a non-commercial demo.
