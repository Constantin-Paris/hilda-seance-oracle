# SPEC.md — *Hilda the Séance Oracle* (100% Kyutai Bilingual Oracle Consultation)

## 1. Mission & Strict Constraints
Build a 5-minute playable web experience where the player sits across from an enigmatic **Oracle / Cartomancer** at a candlelit tarot table and has a spoken consultation in **French or English** (`lang: "fr" | "en"`). There is no dungeon crawling—the experience is a structured, interactive fortune-telling consultation driven by the player's choices and speech, with **zero external LLMs**.

### Non-Negotiable Rules
1. **100% Kyutai AI Only:** Every AI/ML capability in this project MUST come exclusively from Kyutai's open-source models:
   - **Speech-to-Text + Semantic VAD (FR & EN):** `kyutai/stt-1b-en_fr` (loaded via `moshi`, running on CUDA `torch.bfloat16` on an NVIDIA RTX 3070 Laptop GPU with 8 GB VRAM when available).
   - **Text-to-Speech (FR & EN):** `pocket-tts` (`100M` CPU streaming TTS) running on CPU with a **female voice** and cached `.safetensors` voice states for English and French.
   - **FORBIDDEN:** Zero calls to OpenAI, Anthropic, Gemini, OpenRouter, or any external LLM API. Zero third-party AI models (no Whisper, Silero VAD, Bark, Piper, spaCy ML, etc.). Any fallback mode (`--mock-audio` or text/click input) must be 100% deterministic/non-AI.
2. **Language & Stack Split (Zero Build Step):**
   - **Frontend (`frontend/`):** Pure **HTML5, CSS3, and Vanilla JavaScript** (ES modules). No Node.js, React, Vite, or Webpack build step—served directly as static files by FastAPI so it launches cleanly on any PC.
   - **Backend (`backend/`):** **Python 3.11+** with **FastAPI** and **Uvicorn** over WebSockets (`/ws/game`).
3. **Full Bilingual Voice & Text Support (`fr` & `en`):**
   - Both **voice input (STT)** and **voice output (TTS)** cover French and English.
   - The player can speak in French or English, and the Oracle responds in French or English according to the chosen session language (with bilingual intent/command recognition so voice commands work smoothly in both languages).
4. **Strict No-Overlap & Controlled Barge-In:**
   - The Oracle and the player never speak simultaneously (zero voice overlap).
   - While the Oracle is speaking (streaming Pocket TTS chunks), incoming microphone audio is gated/ignored by STT unless the player triggers an explicit interruption (`barge_in` via `Speak Button` or `Space`).
   - On `barge_in`, the frontend immediately flushes/stops all queued and playing PCM audio nodes (`stopOracleAudio()`), sends `barge_in` over WebSocket so the backend cancels ongoing TTS streaming for that line, marks the entry as `[Interrupted / Interrompu]` in the right-hand parchment Verbatim log, and immediately captures/transcribes the player's spoken response.
5. **Dual Input Parity (Voice + UI Clicks / Text):**
   - **Every action** in the game can be performed **either by voice or by clicking/typing in the UI**. Clear buttons, card slots, and a fallback text/chip bar ensure no player is ever blocked by microphone permissions or ambient noise.
6. **Cross-PC Portability:**
   - Runs cleanly on Windows/Linux/macOS. Uses CUDA for `stt-1b-en_fr` + CPU for `pocket-tts` when an NVIDIA GPU is present, and falls back gracefully to deterministic text/click + non-AI audio tone mode when CUDA is absent or `--mock-audio` is passed.

---

## 2. Verified Kyutai Model APIs & Bilingual Configuration
- **Pocket TTS (`backend/tts_service.py`):**
  - Load on CPU (`TTSModel.load_model()`), inspecting installed `pocket_tts` signatures and multilingual/French options so both `en` and `fr` synthesize reliably with a **female Oracle voice**.
  - Cache per-language voice states to disk (`voices/oracle_en.safetensors` and `voices/oracle_fr.safetensors`) via `get_state_for_audio_prompt(...)` and `export_model_state(...)` on first boot so subsequent turns stream with near-zero startup overhead.
  - Support cooperative cancellation (`cancel_event` / task cancellation) so `barge_in` aborts remaining chunk generation immediately.
  - Stream 24 kHz mono PCM chunks and compute live CPU Real-Time Factor (`audio_duration / wall_time`).
- **Kyutai STT 1B (`backend/stt_service.py`):**
  - Load `kyutai/stt-1b-en_fr` on CUDA (`torch.bfloat16`) via `moshi.models.loaders`.
  - Stream incoming 24 kHz mono PCM frames (1920 samples / 80 ms per Mimi 12.5 Hz frame) during player listening windows to emit incremental FR/EN text tokens (offset by the model's 0.5s delayed stream) and semantic end-of-turn pause probability.

---

## 3. Cartomancy Consultation Engine (`backend/oracle_engine.py` — Zero External LLM)
- **14-Card Major Arcana Deck (`fr` + `en`):**
  - Each card includes `id`, `numeral`, `name_fr` / `name_en`, `asset_filename` (`9:16` image in `assets/cards/`), `svg_sigil` (fallback woodcut-style SVG art), `reading_mood` (`auspicious`, `romantic`, `warning`, `arcane`), `core_meaning_fr` / `core_meaning_en`, `shadow_aspect_fr` / `shadow_aspect_en`, and theme-specific readings for the **3 consultation themes**:
    1. *Amour et relations* / *Love & Relationships* (`love`)
    2. *Travail et argent* / *Work & Money* (`work`)
    3. *Développement personnel et introspection* / *Personal Growth & Introspection* (`inner`)
- **Bilingual Spoken Intent, Fan Selection & Phrase-Echo Parser:**
  - *Theme & Command Detection:* Recognizes theme selection, step-advance commands (*"suivant"*, *"étape suivante"*, *"continue"*, *"next"*, *"next step"*), and replay commands in both FR and EN.
  - *Interactive Fan Card Selection:* Parses directional voice picks (*"je prends une carte au centre"*, *"je prends une carte à gauche"*, *"je prends une carte à droite"*, *"pick one on the left"*, *"take the center card"*, *"draw on the right"*) as well as card names or direct card clicks.
  - *Stance & Emotional Tone Parser:* Rule-based lexical + negation parser in `fr` and `en` classifying player replies into `bold`, `hesitant`, `guarded`, or `open`.
  - *Live Phrase Echoing:* Extracts a salient noun/verb phrase from what the player actually said and weaves it directly into the Oracle's spoken response and final reading (e.g., FR: *« Tu parles de "changer de cap", {player_name}, et cette lame te répond... »* / EN: *"You speak of 'starting over,' {player_name}, and this card answers..."*).
- **Cross-Card Reading Memory:** Card II explicitly contrasts or reinforces Card I based on the player's answer; Card III acts as the turning point; Step 5 synthesizes the player's name, chosen theme, all 3 cards, and echoed answers into a cohesive final reading.

---

## 4. Setup Modals & 6-Step Player Journey (~5 Minutes Total, FR or EN)

### Pre-Game Title Screen & Setup Modals
1. **Title Screen:** Displays the game title (*Hilda the Séance Oracle*) and a prominent **"Start Game"** button (also triggerable by saying *"start game"* / *"commencer"* when mic is active).
2. **Setup Modals (Sequential on Game Start):**
   - **Player Name & Language Modal:** Player types their name (`player_name`, used by the Oracle throughout the entire session and shown in the bottom-left dock bubble) and selects **Français** (`fr`) or **English** (`en`).
   - **Speaking Mode Modal (`Open Mic` / `Closed Mic`):**
     - **Open Mic:** Microphone stays active during player listening windows; Kyutai STT + Semantic VAD detect speech and end-of-turn pauses while gating mic input during Oracle speech to prevent overlap (clicking `Speak Button` or pressing `Space` during Oracle speech still triggers immediate barge-in).
     - **Closed Mic (Push-to-Talk):** Player holds down **`Space`** OR holds down the **`Speak Button`** in the bottom-right of the dock to transmit voice, releasing to end the utterance.

### 6-Step Consultation Flow
1. **Step 1 — Welcome, Theme Selection & Deck Shuffle (~35s):**
   - The Oracle welcomes the player by name aloud in wry *Tales from the Crypt* style and presents the **3 themes** (*Amour et relations / Love & Relationships*, *Travail et argent / Work & Money*, *Développement personnel et introspection / Personal Growth & Introspection*).
   - Player chooses a theme **by voice or by clicking a theme card/button**.
   - Immediately upon theme selection, a **visible card shuffle animation** (*riffle/weave*) plays on the top deck before spreading the cards into a fan.
   - Player advances to Step 2 when ready (by voice or clicking **"Next Step / Continuer"**).
2. **Step 2 — Card I: What Is Present (~65s):**
   - Player draws Card 1 from the top fan (by clicking a card or speaking *"left / gauche"*, *"center / centre"*, *"right / droite"*).
   - Card 1 zooms toward the player with smooth parallax tweening and settles into **Slot 1**, floating gently in mid-air. **Progression Ball 1** fills with color.
   - The Oracle interprets Card 1 and asks a targeted probing question; player answers (voice or text/chip), then chooses when to advance to Step 3.
3. **Step 3 — Card II: What Moves Beneath (~65s):**
   - Player draws Card 2 from the fan; parallax tweening places it floating into **Slot 2**, and **Progression Ball 2** fills.
   - The Oracle connects Card 2 to Card 1 and the player's prior answer, then asks a deeper question; player responds, then chooses when to advance to Step 4.
4. **Step 4 — Card III: The Turning Point (~60s):**
   - Player draws Card 3 from the fan; parallax tweening places it floating into **Slot 3**, and **Progression Ball 3** fills.
   - The Oracle interprets this third omen and asks one last question to seal the spread; player responds, then chooses when to advance to Step 5.
5. **Step 5 — Final Conclusion (Concluded by the Oracle, ~45s):**
   - **Player-controlled advancement ends here:** Only the Final Conclusion is concluded by the Oracle itself.
   - All 3 floating cards illuminate side-by-side. The Oracle delivers a personalized spoken conclusion weaving together the player's name, theme, 3 cards, and spoken answers, then bids farewell.
6. **Step 6 — Closing & Replay Modal (~10s):**
   - As soon as the Oracle finishes speaking the Final Conclusion, a **Replay Modal** appears offering to **Play Again / Rejouer** (resetting the deck and allowing the player to keep or change name, language, speaking mode, and theme).

---

## 5. Oracle Persona, Female Voice & Crypt-Keeper Mechanics Lore
The Oracle is a **female voice**—wry, theatrical, macabre, and mischievously polite—speaking in the style of a **"Tales From the Crypt"** host. She treats fortune-telling like a dark cabaret act run out of a dusty parlor where strange parlor tricks and odd contraptions keep the séance humming.

### Core Rules of Her Delivery
1. **Female Voice & Cabaret-Macabre Tone:** Expressive, slightly sardonic, and dramatic—pausing for effect, sighing when mortals hesitate, and chuckling when fate flips an inconvenient card.
2. **Never Name the Tech or Research Explicitly:** She **never** says *"Kyutai," "Moshi," "Mimi," "Pocket TTS," "STT," "VAD," "drifting objective," "delayed streams," "CUDA," "tokens," "weights,"* or *"research paper."*
3. **Always Spin Mechanics Through "Tales From the Crypt" Lingo:** Whenever she hints at *how* she listens, senses pauses, weaves her voice, or gets cut off, she frames it as creepy séance folklore, parlor gadgets, grave-side habits, and backstage tricks—while subtly conveying the real engineering insight behind the curtain.

### How Real Research Insights Surface Through Crypt Lingo
| Real Engineering Behavior | What the Player Understands | "Tales From the Crypt" Lingo (No Tech Names) |
| :--- | :--- | :--- |
| **Delayed Streams Modeling (0.5s lookahead)** | She reads your words as they arrive with a tiny half-beat lag rather than waiting for your whole speech to finish. | *"Darling, my spectral ear catches your breath a heartbeat early while my quill scratches half a tick behind your tongue—no need to wait for the curtain call to start reading the room."* |
| **Semantic VAD (meaning + cadence over raw silence)** | She waits through natural thinking breaths and spots when your idea truly wraps up instead of chopping you off mid-thought. | *"Oh, catch your breath, sweetheart—I don't guillotine a sentence just because the parlor goes quiet for a second. I wait until the ghost of your thought actually finishes haunting the room."* |
| **Streaming CPU TTS (`Pocket TTS` style)** | Her voice is spun live on the fly in small pieces without needing a furnace-sized GPU rig. | *"No devilish furnace or room-sized contraption required, sugar—I stitch my voice together live on the cold iron, a few syllables at a time, straight from the grave."* |
| **Controlled Barge-In (no overlap)** | If you interrupt her, she snaps shut immediately so two voices never collide. | *"Ooh, someone's got a sharp tongue! Snap goes the jaw—better a clean bite than two corpses arguing in the dark."* |
| **Iterative Research / Tuning Behind Good Readings** | The reading feels sharp because the parlor's craft was tested and refined over many séances. | *"Do you think this crystal ball learned to read cold feet overnight? Hundreds of late-night séances, crooked decks, and stubborn mortals went into getting the timing just right."* |

### Bilingual Voice & Writing Direction (`FR` & `EN`)
- **English (`en`):** Punchy host-of-horrors banter (*"darling," "sweetheart," "mortal," "curtain," "graveyard shift," "cold iron"*), dry theatrical timing, and wickedly helpful observations tied to the drawn card and the player's own words.
- **French (`fr`):** Mordant, grand-guignol cabaret phrasing (*"mon chou," "petit mortel," "entre-deux," "rideau," "vieille ferraille," "séance"*), keeping the same ironic, macabre warmth without sounding stiff or academic.
- **Alignment with Right-Hand Parchment:** Her spoken *Tales from the Crypt* quips provide dramatic flavor and subtle clues; the **Oracle Notes** section in the lower-right parchment translates that same moment into plain, everyday language.
- **Brevity & Grit (playtest direction):** Every spoken line except the final reading is short and curt: one quip, one fact, one question. Only the final exposé may run long.
- **Magical Vocabulary, Always (playtest direction):** When she or her Notes describe how she works, technical nouns become sorcery: a computer is an *energy-charged grimoire*, audio chunks are *syllables brewed a few at a time*, the transcriber is an *enchanted ear*, the shuffle algorithm is *the spell*, an AI writer is *a chattering demon*. The meaning stays accurate and plain; only the lexicon is magical. The real technical names live only in the « ? » drawer.
- **Who Is She? (playtest direction):** Asked who she is, how she works, or whether she is an AI, she tells a cryptic, funny legend that is nonetheless accurate: she was conjured in a secret arcane/alchemy laboratory in Paris by mad scholars who give their spells away (open research), who taught her to listen and speak in the same breath (full-duplex), to press a voice into tiny runes twelve and a half times a second (the audio codec), and whose sorcerers also make one tongue speak another live (streaming translation). Then she returns to the séance where it stood.
- **Welcome Variety:** The opening greeting is drawn from several variants and never repeats twice in a row.
- **Hilda:** The Oracle's name is **Hilda**. She comes from Lorraine, from a witches' forest that is on no map; she introduces herself in the welcome and tells this lore (with the Paris laboratory legend) when asked her name, who she is or where she comes from.
- **Patience at the Draw:** If the player talks about anything else more than three times while a card is waiting to be drawn, Hilda loses her temper: she has better things to do, a queue of clients is waiting behind the curtain, and the player should stop playing the smart one and draw. Further dodges get a curt one-liner. The counter resets when a card is drawn.
- **End-of-Séance Parchment:** When the final reading ends, a parchment modal shows the three cards, the three progress balls in their mood colors, and a written, forward-looking recap signed by Hilda (never spoken). A button copies the recap with the date, time, theme and the three cards drawn. The modal also offers Play Again.
- **Restart:** Settings include "Restart from the beginning", which starts a new séance with the same name, language and speaking mode.

---

## 6. Right-Hand Oracle Parchment (Verbatim + "Oracle Notes") & Research UI
1. **Lower-Right Oracle Parchment (`Verbatim` + `Oracle Notes`):**
   - Styled as an illustrated parchment scroll with a quill and inkwell in the lower-right column, always readable throughout the session (with responsive drawer fallback on narrow viewports).
   - Houses two synchronized, clearly labeled views (accessible via tabs or split scroll sections inside the parchment):
     - **Verbatim Log:** Records every Oracle utterance in chronological order with step tags and an `[Interrupted / Interrompu]` badge if cut short via barge-in, alongside the full transcription of the player's spoken responses.
     - **Oracle Notes:** A permanent personal journal where the Oracle jots wry thoughts on how she is reading the player while translating the underlying Kyutai mechanisms into **simple, accessible explanations told in her magical vocabulary** (see Section 5, *Magical Vocabulary*) for the general public (e.g., reading words with a half-second streaming offset, sensing end-of-thought rather than counting raw silence, synthesizing voice chunks live on the CPU, cutting audio cleanly on interruption).
2. **Delayed Stream Alignment Ribbon:** Compact live telemetry strip showing `Mimi Audio Frames (12.5 Hz)`, `Delayed Text Tokens (+0.5s)`, and `Pocket TTS CPU Real-Time Factor (e.g., 3.9x Real-Time)`.
3. **"Under the Hood: Kyutai Research" Drawer (`?` button):** Bilingual (`FR`/`EN`) 3-tab modal triggered from the top-left utility bar explaining:
   - *Tab 1: Delayed Streams Modeling (`stt-1b-en_fr`)*
   - *Tab 2: Semantic VAD vs. Naive Silence Timers*
   - *Tab 3: Pocket TTS (`100M` CPU Drifting-Objective Synthesis)*

---

## 7. Visual & Art Direction
- **Core Style:** Low-poly 3D tabletop aesthetic combined with gritty pixel-art woodcut textures (inspired by dark folk-horror tabletop indie games and traditional woodcut printmaking).
- **Composition & Framing:** High-angle tabletop perspective with strong foreground depth and a heavy vignette framing the play area.
- **3D Card Movements & Parallax:** High-quality parallax depth so drawn cards zoom smoothly toward the player's gaze with crisp tweening before settling into their slots, where they remain gently floating in mid-air at all times.
- **Lighting & Atmosphere:** Moody chiaroscuro lighting with warm candlelit pools, deep shadows, subtle eerie haze, and light film grain.
- **Texture & Linework:** Tactile lo-fi surface textures paired with crisp pixel/woodcut linework.
- **Color Palette:**
  - **Base Tones:** Nocturnal mossy greens, weathered ochre, and deep blacks.
  - **Accents:** Glowing emerald and warm candlelit orange highlights.
- **Claude's Visual Scope:** Build all UI and scene visuals directly in code (HTML5, CSS3, and inline SVG), including the candlelit tarot table, modals, card fan layout, 3D card flip/shuffle animations, right-hand Oracle Parchment, and Kyutai research drawer.
- **External Art Assets, Aspect Ratios & Automatic Fallback:** Wire local file slots/paths in `assets/` for externally created artwork stored on disk first and later transferred to the hosting environment, with **automatic woodcut-style SVG/CSS placeholders** if image files are not yet present on disk:
  - **Oracle 2D Visual (`assets/oracle/`):** **1:1 aspect ratio** (`aspect-ratio: 1 / 1`).
  - **Tarot Cards (`assets/cards/`):** **9:16 aspect ratio** (`aspect-ratio: 9 / 16`) for card backs and all 14 Major Arcana card faces.

---

## 8. Audio & Sound Design
- **Tactile Card SFX:** Crisp foley effects (implemented cleanly via procedural Web Audio synthesis and/or local audio assets with zero external AI) for every card interaction:
  - Hovering / sliding across the tabletop surface.
  - Drawing and flipping cards.
  - Shuffling and dealing sequences.
- **Custom Background Music (BGM):**
  - Support user-provided audio tracks via a local file picker (`<input type="file" accept="audio/*">`) in the Settings menu with seamless looping and smooth fade-in/fade-out transitions, plus a built-in Web Audio dark-parlor ambient drone fallback when no track is uploaded.
- **Audio Settings & Mix Controls:**
  - Dedicated sliders inside the Settings menu controlling independent volume levels for:
    1. **BGM Volume** (Background music)
    2. **Sound FX Volume** (Card movements, shuffles, UI clicks)
    3. **Oracle Voice Volume** (Spoken narration / voice lines)

---

## 9. The Oracle & Dynamic Crystal Ball Lighting System
- **Character Presentation:** The Oracle is rendered as a static, non-moving `1:1` portrait/sprite seated behind a translucent, glowing crystal ball in the upper-right focal plane.
- **Unified Illumination & Semantic VAD Feedback:**
  - **Speech Cadence & Semantic VAD Aura:** When the Oracle speaks, the crystal ball emits animated shifting light patterns, internal mist/caustics, and colored ambient glow cast onto the Oracle's face, hands, and nearby table edges, modulating with speech cadence. When the player speaks, an outer Semantic VAD ring and inner mist pulse warm amber mid-thought (holding steady through natural breaths) and lock emerald when end-of-turn is detected.
  - **Mood-Reactive Color Hues ("Reading Flavor"):** The crystal ball's core glow shifts dynamically based on the thematic/emotional tone of the current card interpretation:
    - **Auspicious / Positive:** Warm gold, luminous yellow, and soft white.
    - **Romantic / Love / Heart Matters:** Soft white and glowing rose pink.
    - **Ominous / Warning / Shadow:** Deep dark purple and scarlet red.
    - **Arcane / Contemplative (Default / Neutral):** Glowing emerald and pale amber.

---

## 10. Main Tabletop UI Layout & Interactive Elements

The main gameplay screen organizes the consultation around a central card table, a curved bottom status & voice dock, top-left utility controls, and a right-hand column housing the Oracle portrait, dynamic crystal ball, and parchment log.

### Spatial Layout Overview
- **Top-Left (`Settings Icon` & `?` Research Button):** `Settings Icon` toggles the Settings menu (Language, Speaking Mode, Custom BGM upload, and BGM/SFX/Voice volume sliders); adjacent `?` icon toggles the *"Under the Hood: Kyutai Research"* drawer.
- **Top-Center (`Tarot Deck`):** A wide, curved fan of tarot cards spread along the upper edge of the table.
- **Center (`Player's Cards` & Action Controls):** Three card slots (`1`, `2`, `3`) arranged in a gentle arc on the table to hold drawn cards, with a compact fallback text input, quick-choice chips, and **"Next Step / Continuer"** button tucked cleanly between the slots and the bottom dock.
- **Bottom Dock (`Player's Name`, `Progression Bar`, `Speak Button`):** A curved bottom bar containing the player's name bubble on the left, the 3-step progression indicator in the center, and the microphone `Speak Button` on the right.
- **Right Column (`Oracle Visual`, `Dynamic Crystal Ball`, `Oracle Parchment`):** Stacked along the right side of the screen, with the static `1:1` Oracle portrait and dynamic crystal ball in the upper-right and the `Oracle Parchment` (Verbatim + Oracle Notes) below.

### Interactive & Visual Components
- **Tarot Deck:** Dynamic interactive fan displayed at the top of the table. Plays a visible riffle/weave shuffle animation when a theme is selected. When prompted to draw a card, the player can either click directly on a card in the deck or speak a directional command (such as *"je prends une carte au centre"*, *"je prends une carte à gauche"*, *"je prends une carte à droite"* in French, or *"pick one on the left"*, *"take the center card"*, *"draw on the right"* in English).
- **Player's Cards:** Holds up to three drawn cards (`slots 1, 2, 3`, `9:16` aspect ratio). When a card is drawn, a dynamic parallax motion with smooth tweening brings it closer to the player's view before settling smoothly into its target slot. Once placed, drawn cards remain gently floating in mid-air at all times.
- **Player's Name:** A clean pill/bubble in the bottom-left of the dock displaying the player's name entered at the start of the session.
- **Progression Bar:** Tracks consultation progress across the **3 card phases** using three connected circular nodes ("billes") in the bottom dock. Each node fills completely with its active color once that card phase is completed.
- **Speak Button:** Located on the right side of the bottom dock with a microphone icon.
  - **Closed Mic & Open Mic Support:** In `Closed Mic`, holding down the button transmits voice input and releasing ends the turn. In `Open Mic`, the mic listens automatically during player turns via Semantic VAD.
  - **Zero-Overlap Barge-In:** Clicking/pressing `Speak Button` while the Oracle is speaking immediately cuts the Oracle's voice (flushing the browser PCM queue and cancelling server TTS) without vocal overlap.
  - **Transcript Logging:** Even when interrupted, the full transcription of the player's response is recorded in the right-hand parchment log.
  - **Keyboard Parity:** Pressing and holding the **`Space`** key during gameplay performs the exact same function as pressing/holding the `Speak Button` (ignored while typing inside a text input).
- **Oracle Visual:** A static **1:1 aspect ratio** 2D artwork positioned behind the crystal ball at all times; it does not move.
- **Dynamic Crystal Ball:** Positioned in front of the Oracle in the upper-right area, governed by **Section 9 (`The Oracle & Dynamic Crystal Ball Lighting System`)**.
- **Oracle Parchment (`Parchment Log`):** Positioned in the lower-right area with an illustrated scroll and quill/inkwell aesthetic, housing both **Verbatim** and **Oracle Notes** as defined in **Section 6 (`Right-Hand Oracle Parchment (Verbatim + "Oracle Notes") & Research UI`)**.
- **Settings Icon:** Positioned in the top-left corner; clicking it opens or closes the Settings menu.

---

## 11. Directory Structure
```text
tarot-kyutai/
├── SPEC.md
├── README.md
├── pyproject.toml
├── voices/                   # Cached .safetensors female voice states for EN and FR
├── assets/                   # Local art assets (transferred to host when deploying)
│   ├── oracle/               # 1:1 aspect ratio Oracle 2D visual(s) (with automatic SVG fallback)
│   └── cards/                # 9:16 aspect ratio tarot card artwork (back + 14 cards, with SVG fallback)
├── backend/
│   ├── main.py               # FastAPI static server + WebSocket /ws/game + barge-in cancellation + --mock-audio
│   ├── stt_service.py        # Kyutai stt-1b-en_fr CUDA streaming wrapper (FR/EN) + semantic VAD + non-AI fallback
│   ├── tts_service.py        # Kyutai Pocket TTS CPU female voice wrapper (FR/EN) + cancellable stream + .safetensors cache
│   ├── oracle_engine.py      # 14-card deck (FR/EN), 3 themes, fan selection parser, step-gate controls, Oracle Notes & final conclusion
│   └── schemas.py            # Pydantic schemas for setup modals, speaking_mode, theme, fan_pick, advance_step, barge_in, oracle_note, replay
└── frontend/
    ├── index.html            # Title screen, Setup & Settings modals, tabletop layout, Oracle Parchment, Research Drawer, Replay modal
    ├── styles.css            # Low-poly/woodcut candlelit table, shuffle & parallax card tweens, floating cards, 1:1 oracle, 9:16 cards, parchment
    └── app.js                # Vanilla JS WebSocket client, SPACE & Speak Button hold/barge-in, Open/Closed Mic, PCM flush, audio mixer & SFX
```

---

## 13. Local Storage, Missing Card Fallback & Hosting for Kyutai
- **Local Project & Art Storage:** Keep the project locally in `tarot-kyutai/` with `assets/oracle/` (`1:1` Oracle artwork) and `assets/cards/` (`9:16` tarot card artwork), served statically via `/assets` so files can be dropped in locally and later transferred to the hosting environment.
- **Missing Card Visual Fallback:** If no visual asset file is found for a card in `assets/cards/`, render a clean card placeholder that simply displays the card's name (along with its numeral/position if helpful) so gameplay never breaks while art assets are incomplete.
- **Sharing & Hosting for the Kyutai Team:**
  - **GitHub:** Host the source code, `SPEC.md`, and `README.md` with clear local instructions for running on a GPU machine (`kyutai/stt-1b-en_fr` on CUDA + `pocket-tts` on CPU) as well as running on any non-GPU PC via deterministic fallback / `--mock-audio`.
  - **Hugging Face (Space / Hub):** Use Hugging Face for hosting/sharing a playable demo if deploying remotely (remembering that browser microphone access requires `localhost` or `https://`), paired with a short demo video backup in case a reviewer tests without a mic or GPU.
---

## 14. Hugging Face Spaces Deployment (`Dockerfile`, Port `7860`) & macOS Browser Compatibility

### 14.1 Hugging Face Spaces (Docker SDK)
- **Single `Dockerfile` at the repo root** (Space SDK: `docker`), based on `python:3.12-slim`, that:
  - Installs the project from `pyproject.toml` (FastAPI, Uvicorn, `pocket-tts`, `moshi`, `torch`) with no frontend build step.
  - Copies and serves **`frontend/`, `backend/`, `assets/`, and `voices/`** exactly as laid out in Section 11.
  - Runs as the non-root user `user` (UID `1000`) required by Spaces, with `HOME=/home/user` and `HF_HOME` pointing to a writable cache so model weights and `voices/*.safetensors` can be written at runtime.
  - Exposes and listens on **port `7860`**, read from the **`PORT` environment variable** (`backend/main.py` defaults to `7860`, so local runs and Spaces use the same port), binding to `0.0.0.0`.
- **Hardware behavior on Spaces:**
  - **CPU Basic Space (default):** `pocket-tts` streams the female Oracle voice on CPU; `kyutai/stt-1b-en_fr` is skipped (no CUDA) and voice *input* falls back to the deterministic text/chip/click bar (Rule 1.6). Nothing breaks.
  - **GPU Space (e.g. NVIDIA T4/L4):** `kyutai/stt-1b-en_fr` loads on CUDA in `torch.bfloat16` and full voice input is enabled.
- **README frontmatter:** `README.md` begins with Spaces YAML frontmatter (`sdk: docker`, `app_port: 7860`) so the repository can be pushed to a Space unchanged.
- **HTTPS & microphone:** Spaces serve over `https://`, satisfying the browser secure-context requirement for `getUserMedia`. The WebSocket URL is derived from `location` (`wss://` on HTTPS, `ws://` on `http://localhost`).

### 14.2 macOS Browser Compatibility (Safari, Chrome, Firefox, Edge on macOS)
- **Autoplay policy:** The Web Audio `AudioContext` is created/resumed only inside a user gesture (the **"Start Game"** click), using `window.AudioContext || window.webkitAudioContext`.
- **Sample rate independence:** Safari ignores requested `AudioContext` sample rates on many devices (often 44.1/48 kHz). The frontend captures microphone audio at the device rate and **resamples to 24 kHz mono in JavaScript** before sending; Oracle PCM (24 kHz) is played through `AudioBuffer`s created at 24 kHz, which the browser resamples natively.
- **Microphone capture:** `AudioWorklet` is preferred (Safari 14.1+); a `ScriptProcessorNode` fallback is used if `audioWorklet` is unavailable. Mic access requires `https://` or `localhost`.
- **Keyboard parity:** `Space` hold-to-talk uses `KeyboardEvent.code === "Space"` with `preventDefault()` (avoids page scrolling in Safari) and is ignored while focus is in a text input.
- **CSS:** `aspect-ratio`, `backdrop-filter` (with `-webkit-backdrop-filter`), `inset`, CSS variables and 3D transforms (`perspective`, `transform-style: preserve-3d`, `-webkit-backface-visibility`) are used with Safari-compatible prefixes; no build step or polyfills are required.
- **Server on a Mac:** Apple Silicon/Intel Macs have no CUDA, so a local Mac server runs `pocket-tts` on CPU with STT in deterministic fallback mode (text/chips/clicks), or fully non-AI with `--mock-audio`.

### 14.3 Verified Runtime Findings (installed `pocket-tts 4.0.1`, `moshi 0.2.13`, `torch 2.9.1+cu128`)
- **Pocket TTS:** English and French are **separate models** (`TTSModel.load_model(language="english")` / `language="french"`). The public weights ship without voice cloning, so the Oracle uses the **predefined female voices** `eponine` (EN, chosen for a lower, huskier timbre) and `estelle` (FR), loaded with `get_state_for_audio_prompt("<voice>")`, exported with `export_model_state(state, "voices/oracle_<lang>.safetensors")` and reloaded with `get_state_for_audio_prompt(Path(".../oracle_<lang>.safetensors"))`. Cancellation is native: `generate_audio_stream(state, text, stop=threading.Event())`. Chunks are 1920-sample `float32` tensors at 24 kHz.
- **Kyutai STT (`kyutai/stt-1b-en_fr`):** loaded with `moshi.models.loaders.CheckpointInfo.from_hf_repo(...)` → `get_mimi(device)`, `get_moshi(device, dtype=torch.bfloat16)`, `get_text_tokenizer()`, `LMGen(lm, temp=0, temp_text=0)`; `stt_config = {"audio_delay_seconds": 0.5, "audio_silence_prefix_seconds": 0.0}`; ~2.6 GB VRAM. `moshi` uses `torch.compile`, which needs Triton (unavailable on Windows): the service sets `NO_TORCH_COMPILE=1` when Triton is absent.
- **Semantic end-of-turn:** the released `stt-1b-en_fr` PyTorch checkpoint contains **no `extra_heads` (VAD) weights**. The service therefore uses `LMGen.step_with_extra_heads` and the dedicated pause head **when a checkpoint provides it**, and otherwise derives the semantic end-of-turn probability from the same Kyutai model's delayed text stream (text-logit probability of its padding tokens, smoothed over frames, boosted after terminal punctuation it emits)—never from a raw silence timer and never from a third-party model.

- **Pocket TTS device (revised):** the brief places Pocket TTS on the CPU. Measured live on the target laptop (Ryzen 7 5800H, Windows "Silent" power plan, game open in Chrome), the CPU path ran at about 0.42–0.47× real time, too slow to stream, while CUDA held 1.3–1.9× (about 530 MB VRAM per language). The server therefore runs Pocket TTS on CUDA when available (`ORACLE_TTS_DEVICE=auto|cuda|cpu`) and falls back to the CPU otherwise. Model loading is sequential, STT first: moshi records its CUDA graphs once during warm-up, which fails if Pocket TTS has already used the GPU.
