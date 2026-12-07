// Hilda the Séance Oracle — vanilla JS client (ES module, zero build step).
// Talks to the FastAPI server over /ws/game. Binary frames = Oracle PCM (uint32 utt_id + int16 24 kHz).

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
const SR = 24000;

// ============================================================================ i18n
const devName = (d) => (/^cuda/.test(d || "") ? "GPU" : "CPU");
const I18N = {
  en: {
    subtitle: "A five-minute séance with Hilda to learn all about your future.", start: "Start Game", titleHint: "Headphones recommended",
    nameTitle: "Who sits at my table?", nameLabel: "Your name", langLabel: "Language of the séance", continue: "Continue",
    modeTitle: "How will you speak to me?", openMic: "Open Mic", closedMic: "Closed Mic",
    openMicDesc: "I listen whenever it is your turn and sense when your thought is finished. Press Space or the Speak button to cut me off.",
    closedMicDesc: "Hold Space or the Speak button while you talk; release when you are done.",
    micNote: "Your browser will ask for the microphone. You can also type or tap at any time.",
    micNoteNoStt: "Voice input is not available on this server: type, tap the chips, or click the cards. The Oracle still speaks.",
    back: "Back", begin: "Begin the séance", settings: "Settings", language: "Language", speakingMode: "Speaking mode",
    bgmUpload: "Background music (your own file)", bgmDefault: "Use the parlor drone", bgmVol: "Music volume",
    sfxVol: "Sound FX volume", voiceVol: "Oracle voice volume", typePlaceholder: "Type to the Oracle…", typeInterrupt: "Type to cut in…", stop: "Stop", restartGame: "Restart from the beginning", creditsTitle: "Credits", titleCredit: "Voice and listening powered by Kyutai's open models", copySummary: "Copy my reading", copied: "Your reading is copied.", copyFail: "Copy failed: select the text instead.", readingOf: "Reading of", gameTitle: "Hilda the Séance Oracle", capTheme: "What brings you to my table?", capDraw: "Pick from the fan", capAnswer: "Answer her, or use your own words", liveTitle: "Live at this table", send: "Send",
    next: "Next Step", holdSpace: "Hold Space or Click to talk", tapToCut: "Space: interrupt", parchment: "Parchment", verbatim: "Verbatim",
    notes: "Oracle Notes", researchTitle: "Under the Hood: Kyutai Research", rTab1: "Delayed Streams",
    rTab2: "Semantic VAD", rTab3: "Pocket TTS", replayTitle: "The curtain falls…",
    replayText: "The cards return to the deck. Will you sit again?",
    playAgain: "Play Again", both: "Both", left: "Left", center: "Center", right: "Right", interrupted: "Interrupted",
    themes: { love: "Love & Relationships", work: "Work & Money", inner: "Personal Growth & Introspection" },
    answers: ["Yes, absolutely.", "Maybe… I'm not sure.", "I'd rather not say.", "Honestly, it has been weighing on my heart."],
    steps: ["Setup", "Welcome", "Card I", "Card II", "Card III", "Conclusion", "Closing"],
    oracle: "Oracle", you: "You",
    statusVoice: (c) => `🎙 Voice on (${c.stt_device.split(" (")[0]}) · 🔊 ${c.tts ? `Oracle voice on ${devName(c.tts_device)}` : "tone voice"}`,
    statusText: (c) => `⌨ Text & click mode · 🔊 ${c.tts ? `Oracle voice on ${devName(c.tts_device)}` : c.mock_audio ? "non-AI tone voice" : "voice loading…"}`,
    loading: "The Oracle is waking up (loading voices)…", reconnect: "Connection lost — reconnecting…",
    restarted: "The séance restarts.", sttBusy: "The listening ear is busy with another guest — type or tap instead.",
    noMic: "Microphone unavailable — type or tap instead.", noVoice: "Voice input is not available here — type or tap instead.",
  },
  fr: {
    subtitle: "Une séance de cinq minutes avec Hilda pour tout savoir sur votre avenir.", start: "Commencer", titleHint: "Casque conseillé",
    nameTitle: "Qui s'assied à ma table ?", nameLabel: "Ton prénom", langLabel: "Langue de la séance", continue: "Continuer",
    modeTitle: "Comment vas-tu me parler ?", openMic: "Micro ouvert", closedMic: "Micro fermé",
    openMicDesc: "J'écoute dès que c'est ton tour et je sens quand ta pensée est terminée. Appuie sur Espace ou sur le bouton Parler pour me couper.",
    closedMicDesc: "Maintiens Espace ou le bouton Parler pendant que tu parles ; relâche quand tu as fini.",
    micNote: "Ton navigateur va demander le micro. Tu peux aussi écrire ou cliquer à tout moment.",
    micNoteNoStt: "La saisie vocale n'est pas disponible sur ce serveur : écris, touche les puces ou clique sur les cartes. L'Oracle parle toujours.",
    back: "Retour", begin: "Commencer la séance", settings: "Réglages", language: "Langue", speakingMode: "Mode de parole",
    bgmUpload: "Musique de fond (ton propre fichier)", bgmDefault: "Bourdon du salon", bgmVol: "Volume musique",
    sfxVol: "Volume effets", voiceVol: "Volume de l'Oracle", typePlaceholder: "Écris à l'Oracle…", typeInterrupt: "Écris pour l'interrompre…", stop: "Stop", restartGame: "Recommencer depuis le début", creditsTitle: "Crédits", titleCredit: "Voix et écoute propulsées par les modèles ouverts de Kyutai", copySummary: "Copier mon tirage", copied: "Ton tirage est copié.", copyFail: "Copie impossible : sélectionne le texte.", readingOf: "Tirage du", gameTitle: "Hilda the Séance Oracle", capTheme: "Qu'est-ce qui t'amène à ma table ?", capDraw: "Choisis dans l'éventail", capAnswer: "Réponds-lui, ou avec tes propres mots", liveTitle: "En direct à cette table", send: "Envoyer",
    next: "Étape suivante", holdSpace: "Maintiens Espace ou clique pour parler", tapToCut: "Espace : interrompre", parchment: "Parchemin",
    verbatim: "Verbatim", notes: "Notes de l'Oracle", researchTitle: "Sous le capot : la recherche Kyutai",
    rTab1: "Flux décalés", rTab2: "VAD sémantique", rTab3: "Pocket TTS", replayTitle: "Le rideau tombe…",
    replayText: "Les cartes retournent au paquet. Veux-tu te rasseoir ?",
    playAgain: "Rejouer", both: "Les deux", left: "Gauche", center: "Centre", right: "Droite", interrupted: "Interrompu",
    themes: { love: "Amour et relations", work: "Travail et argent", inner: "Développement personnel et introspection" },
    answers: ["Oui, absolument.", "Peut-être… je ne sais pas.", "Je préfère ne pas le dire.", "Franchement, ça me pèse sur le cœur."],
    steps: ["Préparation", "Accueil", "Lame I", "Lame II", "Lame III", "Conclusion", "Clôture"],
    oracle: "Oracle", you: "Toi",
    statusVoice: (c) => `🎙 Voix active (${c.stt_device.split(" (")[0]}) · 🔊 ${c.tts ? `voix de l'Oracle sur ${devName(c.tts_device)}` : "voix tonale"}`,
    statusText: (c) => `⌨ Mode texte & clic · 🔊 ${c.tts ? `voix de l'Oracle sur ${devName(c.tts_device)}` : c.mock_audio ? "voix tonale non-IA" : "voix en chargement…"}`,
    loading: "L'Oracle se réveille (chargement des voix)…", reconnect: "Connexion perdue — reconnexion…",
    restarted: "La séance recommence.", sttBusy: "L'oreille est occupée avec un autre invité — écris ou clique.",
    noMic: "Micro indisponible — écris ou clique.", noVoice: "La saisie vocale n'est pas disponible ici — écris ou clique.",
  },
};

const RESEARCH = {
  en: [
    `<h3>Delayed Streams Modeling — <code>kyutai/stt-1b-en_fr</code></h3>
     <p>Classic speech recognizers wait for you to finish, then transcribe the whole clip. Kyutai's speech-to-text model instead treats audio and text as two <b>parallel streams</b>. Your voice is turned into audio tokens by the <b>Mimi</b> codec at <b>12.5 frames per second</b> (one frame every 80 ms), and the model writes text tokens on a second stream that is deliberately <b>delayed by 0.5 s</b>.</p>
     ${diagramStreams("audio (Mimi, 12.5 Hz)", "text (+0.5 s)")}
     <p>That half-second of look-ahead lets it hear a little of what follows each word before committing to it, while still transcribing <i>as you speak</i>. In this game the 1-billion-parameter English/French model runs on an NVIDIA GPU in <code>bfloat16</code>; the live panel at the top of this drawer counts the audio frames and the delayed text tokens live.</p>`,
    `<h3>Semantic VAD vs. naive silence timers</h3>
     <p>A naive voice-activity detector ends your turn after a fixed silence (say 700 ms). Pause to think and you get cut off; talk fast and it lags. A <b>semantic</b> detector asks a different question: <i>does what you said sound finished?</i></p>
     ${diagramVad()}
     <p>Kyutai's STT models can expose a dedicated pause-prediction head. The released PyTorch checkpoint of <code>stt-1b-en_fr</code> used here does not ship those weights, so this game reads end-of-turn from the <b>same model's delayed text stream</b>: how confident it is that nothing more is coming (its padding probability) and whether it has closed the sentence with punctuation. Mid-thought, the crystal's outer ring glows <b style="color:#b8860b">amber</b> and holds through breaths; when the thought completes it locks <b style="color:#1c7f57">emerald</b>. A trailing "…" keeps it waiting.</p>`,
    `<h3>Pocket TTS — a ~100M-parameter voice, built for the CPU</h3>
     <p>The Oracle's voice is generated live by <b>Pocket TTS</b>, small enough to run on an ordinary processor. It produces continuous audio latents with a light sampling head (the installed package uses a single decoding step, <code>sampler_decode_steps=1</code>) and the Mimi codec turns them into sound <b>80 ms at a time</b>, so she starts talking before the sentence is fully synthesized. The spec calls this family <i>drifting-objective synthesis</i>.</p>
     ${diagramTts()}
     <p>Her voice prompt (the husky female <code>eponine</code> voice in English, <code>estelle</code> in French) is computed once and cached as <code>voices/oracle_en.safetensors</code> / <code>oracle_fr.safetensors</code>. Generation listens to a stop signal: when you barge in, the browser flushes its audio queue and the server stops generating within about one frame — no overlap. The ribbon shows the live <b>Real-Time Factor</b> (seconds of audio produced per second of CPU time).</p>`,
  ],
  fr: [
    `<h3>Modélisation à flux décalés — <code>kyutai/stt-1b-en_fr</code></h3>
     <p>Un transcripteur classique attend la fin de ta phrase pour tout transcrire. Le modèle de Kyutai traite l'audio et le texte comme deux <b>flux parallèles</b>. Ta voix est convertie en jetons audio par le codec <b>Mimi</b> à <b>12,5 trames par seconde</b> (une trame toutes les 80 ms), et le modèle écrit le texte sur un second flux volontairement <b>décalé de 0,5 s</b>.</p>
     ${diagramStreams("audio (Mimi, 12,5 Hz)", "texte (+0,5 s)")}
     <p>Cette demi-seconde d'avance lui permet d'entendre un peu de la suite avant de valider chaque mot, tout en transcrivant <i>pendant que tu parles</i>. Ici, le modèle anglais/français d'un milliard de paramètres tourne sur un GPU NVIDIA en <code>bfloat16</code> ; le panneau « En direct » en haut de ce tiroir compte en direct les trames audio et les jetons de texte décalés.</p>`,
    `<h3>VAD sémantique vs minuterie de silence</h3>
     <p>Un détecteur naïf termine ton tour après un silence fixe (disons 700 ms). Tu t'arrêtes pour réfléchir : coupé. Tu parles vite : ça traîne. Un détecteur <b>sémantique</b> se demande plutôt : <i>ce que tu as dit a-t-il l'air terminé ?</i></p>
     ${diagramVad()}
     <p>Les modèles STT de Kyutai peuvent exposer une tête dédiée à la prédiction de pause. Le point de contrôle PyTorch publié de <code>stt-1b-en_fr</code> utilisé ici ne contient pas ces poids : le jeu lit donc la fin de tour dans <b>le flux de texte décalé du même modèle</b> — sa confiance que rien d'autre n'arrive (probabilité de remplissage) et le fait qu'il ait refermé la phrase par une ponctuation. En pleine pensée, l'anneau de la boule brille <b style="color:#b8860b">ambre</b> et tient pendant les respirations ; quand la pensée se termine, il se fige en <b style="color:#1c7f57">émeraude</b>. Des points de suspension le font patienter.</p>`,
    `<h3>Pocket TTS — une voix de ~100 M de paramètres, pensée pour le CPU</h3>
     <p>La voix de l'Oracle est générée en direct par <b>Pocket TTS</b>, assez léger pour un processeur ordinaire. Il produit des latents audio continus avec une petite tête d'échantillonnage (le paquet installé utilise une seule étape de décodage, <code>sampler_decode_steps=1</code>) que le codec Mimi transforme en son <b>par tranches de 80 ms</b> : elle commence à parler avant que la phrase soit entièrement synthétisée. La spécification appelle cette famille la <i>synthèse à objectif dérivant</i>.</p>
     ${diagramTts()}
     <p>Son empreinte vocale (la voix féminine et voilée <code>eponine</code> en anglais, <code>estelle</code> en français) est calculée une fois puis mise en cache dans <code>voices/oracle_en.safetensors</code> / <code>oracle_fr.safetensors</code>. La génération écoute un signal d'arrêt : quand tu l'interromps, le navigateur vide sa file audio et le serveur cesse de générer en une trame environ — aucun chevauchement. Le ruban affiche le <b>facteur temps réel</b> (secondes d'audio produites par seconde de calcul).</p>`,
  ],
};

function diagramStreams(a, t) {
  const cells = (y, color, off, label) => Array.from({ length: 12 }, (_, i) =>
    `<rect x="${110 + i * 46 + off}" y="${y}" width="40" height="22" fill="${color}" opacity="${i * 46 + off < 520 ? 1 : 0}"/>`).join("") +
    `<text x="8" y="${y + 16}" fill="#e9dcb8" font-size="13" font-family="monospace">${label}</text>`;
  return `<svg class="diagram" viewBox="0 0 680 110">${cells(18, "#2fe39a", 0, a)}${cells(62, "#f5c97a", 23, t)}
    <path d="M110 52 L133 58" stroke="#e9dcb8" stroke-dasharray="3 3"/><text x="140" y="104" fill="#a9b59a" font-size="11" font-family="monospace">← 0.5 s look-ahead →</text></svg>`;
}
function diagramVad() {
  return `<svg class="diagram" viewBox="0 0 680 120"><text x="10" y="20" fill="#e9dcb8" font-size="12" font-family="monospace">"I want to change my …… job, and start over."</text>
    <path d="M10 70 Q60 30 110 60 T210 60 L300 62 Q340 40 390 60 T520 64 L670 64" fill="none" stroke="#2fe39a" stroke-width="2"/>
    <rect x="210" y="40" width="90" height="40" fill="#f5b942" opacity=".25"/><text x="214" y="96" fill="#f5b942" font-size="11" font-family="monospace">pause: hold (amber)</text>
    <rect x="530" y="40" width="70" height="40" fill="#2fe39a" opacity=".25"/><text x="520" y="96" fill="#2fe39a" font-size="11" font-family="monospace">finished: lock</text>
    <text x="10" y="114" fill="#d0213b" font-size="11" font-family="monospace">naive 700 ms timer would have cut here ↑ (x=250)</text></svg>`;
}
function diagramTts() {
  return `<svg class="diagram" viewBox="0 0 680 90">${Array.from({ length: 10 }, (_, i) =>
    `<rect x="${20 + i * 64}" y="20" width="56" height="26" fill="#2fe39a" opacity="${0.35 + i * 0.065}"/><text x="${26 + i * 64}" y="38" fill="#0b0f0a" font-size="11" font-family="monospace">80ms</text>`).join("")}
    <text x="20" y="72" fill="#e9dcb8" font-size="12" font-family="monospace">text → latents → Mimi decode → speaker (streams while generating; stop on barge-in)</text></svg>`;
}

const MOODS = {
  auspicious: ["#ffd34d", "#fff6d5"],
  romantic: ["#ff7eb6", "#fff0f6"],
  warning: ["#d0213b", "#4b0f6b"],
  arcane: ["#2fe39a", "#f5c97a"],
};

// ============================================================================ state
const S = {
  lang: (navigator.language || "en").toLowerCase().startsWith("fr") ? "fr" : "en",
  mode: "open", name: "", caps: null, ws: null, started: false, replayMode: false,
  step: 0, awaiting: "setup", progress: 0, fanSize: 14, slots: [null, null, null], theme: null,
  currentUtt: 0, oracleSpeaking: false, audioEndSeen: new Set(), doneSent: new Set(), finalUtt: null, gameOver: false,
  micStreaming: false, pttHeld: false, drawing: false, verbatim: new Map(),
};
const t = (key) => I18N[S.lang][key] ?? I18N.en[key] ?? key;

// ---- credits (the "?" drawer): models, code and voices used, with their licences
const CREDITS = {
  en: {
    items: [
      'Speech recognition: <a href="https://huggingface.co/kyutai/stt-1b-en_fr" target="_blank" rel="noopener">kyutai/stt-1b-en_fr</a>, Kyutai (CC-BY 4.0)',
      'Voice synthesis: <a href="https://huggingface.co/kyutai/pocket-tts-without-voice-cloning" target="_blank" rel="noopener">Pocket TTS</a>, Kyutai (CC-BY 4.0)',
      'Inference code: <code>moshi</code> and <code>pocket-tts</code>, Kyutai (MIT)',
      'English voice "eponine": speaker p262 of the <a href="https://datashare.ed.ac.uk/handle/10283/3443" target="_blank" rel="noopener">CSTR VCTK Corpus</a>, University of Edinburgh (CC-BY 4.0)',
      'French voice "estelle": Kyutai recording from <a href="https://huggingface.co/kyutai/tts-voices" target="_blank" rel="noopener">kyutai/tts-voices</a> (CC0)',
    ],
    footer: "Music and sound effects are synthesized in your browser. Game, writing and design: LaFayGames (MIT). A non-commercial demo.",
  },
  fr: {
    items: [
      'Reconnaissance vocale : <a href="https://huggingface.co/kyutai/stt-1b-en_fr" target="_blank" rel="noopener">kyutai/stt-1b-en_fr</a>, Kyutai (CC-BY 4.0)',
      'Synthèse vocale : <a href="https://huggingface.co/kyutai/pocket-tts-without-voice-cloning" target="_blank" rel="noopener">Pocket TTS</a>, Kyutai (CC-BY 4.0)',
      "Code d'inférence : <code>moshi</code> et <code>pocket-tts</code>, Kyutai (MIT)",
      'Voix anglaise « eponine » : locutrice p262 du <a href="https://datashare.ed.ac.uk/handle/10283/3443" target="_blank" rel="noopener">CSTR VCTK Corpus</a>, Université d\'Édimbourg (CC-BY 4.0)',
      'Voix française « estelle » : enregistrement Kyutai issu de <a href="https://huggingface.co/kyutai/tts-voices" target="_blank" rel="noopener">kyutai/tts-voices</a> (CC0)',
    ],
    footer: "Musique et effets sonores sont synthétisés dans ton navigateur. Jeu, textes et design : LaFayGames (MIT). Une démo non commerciale.",
  },
};
function renderCredits() {
  const c = CREDITS[S.lang] || CREDITS.en; const box = $("#credits-body"); if (!box) return;
  box.innerHTML = `<ul>${c.items.map((i) => `<li>${i}</li>`).join("")}</ul><p></p>`;
  box.querySelector("p").textContent = c.footer;
}

function applyI18n() {
  document.documentElement.lang = S.lang;
  $$("[data-i18n]").forEach((el) => { const v = t(el.dataset.i18n); if (typeof v === "string") el.textContent = v; });
  $$("[data-i18n-placeholder]").forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
  if (S.oracleSpeaking) $("#input-text").placeholder = t("typeInterrupt");
  $("#speak-hint").textContent = S.mode === "closed" ? t("holdSpace") : t("tapToCut");
  updateStatusChip();
  renderChips();
  renderResearch(currentResearchTab);
  renderCredits();
  $("#set-lang").value = S.lang;
  $("#set-mode").value = S.mode;
}

// ============================================================================ toast
let toastTimer = 0;
function toast(msg, ms = 3500) {
  const el = $("#toast");
  el.textContent = msg; el.hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { el.hidden = true; }, ms);
}

// ============================================================================ audio engine
const A = { ctx: null, voice: null, sfx: null, bgm: null, analyser: null, sources: [], playHead: 0, noise: null, drone: null, bgmEl: null, bgmSrc: null };

function initAudio() {
  if (A.ctx) { A.ctx.resume(); return; }
  const Ctx = window.AudioContext || window.webkitAudioContext;
  A.ctx = new Ctx();
  A.voice = A.ctx.createGain(); A.sfx = A.ctx.createGain(); A.bgm = A.ctx.createGain();
  A.analyser = A.ctx.createAnalyser(); A.analyser.fftSize = 512;
  A.voice.connect(A.analyser); A.analyser.connect(A.ctx.destination);
  A.sfx.connect(A.ctx.destination); A.bgm.connect(A.ctx.destination);
  A.voice.gain.value = +$("#vol-voice").value; A.sfx.gain.value = +$("#vol-sfx").value; A.bgm.gain.value = 0;
  const n = A.ctx.sampleRate; A.noise = A.ctx.createBuffer(1, n, n);
  const d = A.noise.getChannelData(0); let seed = 1234567;
  for (let i = 0; i < n; i++) { seed = (seed * 16807) % 2147483647; d[i] = (seed / 2147483647) * 2 - 1; }
  startDrone();
  fadeBgm(+$("#vol-bgm").value, 3);
  A.ctx.resume();
}

function fadeBgm(target, seconds) {
  const g = A.bgm.gain, now = A.ctx.currentTime;
  g.cancelScheduledValues(now); g.setValueAtTime(g.value, now); g.linearRampToValueAtTime(target, now + seconds);
}

function startDrone() {
  if (A.drone) return;
  const c = A.ctx, out = c.createGain(); out.gain.value = 0; out.connect(A.bgm);
  const lp = c.createBiquadFilter(); lp.type = "lowpass"; lp.frequency.value = 320; lp.Q.value = 4; lp.connect(out);
  const oscs = [[55, "sawtooth", 0.09], [82.41, "triangle", 0.12], [110.3, "sine", 0.05], [54.6, "sawtooth", 0.07]].map(([f, type, gain]) => {
    const o = c.createOscillator(), g = c.createGain(); o.type = type; o.frequency.value = f; g.gain.value = gain;
    o.connect(g); g.connect(lp); o.start(); return o;
  });
  const lfo = c.createOscillator(), lfoG = c.createGain(); lfo.frequency.value = 0.07; lfoG.gain.value = 140;
  lfo.connect(lfoG); lfoG.connect(lp.frequency); lfo.start();
  const wind = c.createBufferSource(); wind.buffer = A.noise; wind.loop = true;
  const bp = c.createBiquadFilter(); bp.type = "bandpass"; bp.frequency.value = 420; bp.Q.value = 0.8;
  const wg = c.createGain(); wg.gain.value = 0.035; wind.connect(bp); bp.connect(wg); wg.connect(out); wind.start();
  out.gain.linearRampToValueAtTime(1, c.currentTime + 2);
  A.drone = { out, nodes: [...oscs, lfo, wind] };
}
function stopDrone() {
  if (!A.drone) return;
  const { out, nodes } = A.drone, now = A.ctx.currentTime; A.drone = null;
  out.gain.setValueAtTime(out.gain.value, now); out.gain.linearRampToValueAtTime(0, now + 1.5);
  setTimeout(() => nodes.forEach((n) => { try { n.stop(); } catch { /* already stopped */ } }), 1700);
}
function useBgmFile(file) {
  if (!A.ctx) initAudio();
  if (!A.bgmEl) {
    A.bgmEl = new Audio(); A.bgmEl.loop = true; A.bgmEl.crossOrigin = "anonymous";
    A.bgmSrc = A.ctx.createMediaElementSource(A.bgmEl);
    A.bgmFileGain = A.ctx.createGain(); A.bgmSrc.connect(A.bgmFileGain); A.bgmFileGain.connect(A.bgm);
  }
  if (A.bgmEl.dataset.url) URL.revokeObjectURL(A.bgmEl.dataset.url);
  const url = URL.createObjectURL(file); A.bgmEl.dataset.url = url; A.bgmEl.src = url;
  const g = A.bgmFileGain.gain, now = A.ctx.currentTime;
  g.setValueAtTime(0, now); g.linearRampToValueAtTime(1, now + 2.5);
  A.bgmEl.play().catch(() => toast("BGM: " + file.name));
  stopDrone();
}
function useDrone() {
  if (!A.ctx) return;
  if (A.bgmEl) {
    const g = A.bgmFileGain.gain, now = A.ctx.currentTime;
    g.setValueAtTime(g.value, now); g.linearRampToValueAtTime(0, now + 1.5);
    setTimeout(() => A.bgmEl.pause(), 1600);
  }
  startDrone();
}

// ---- procedural SFX (Web Audio, zero AI)
function noiseBurst({ dur = 0.08, f0 = 2000, f1 = f0, q = 1, gain = 0.3, type = "bandpass", at = 0 }) {
  if (!A.ctx) return;
  const c = A.ctx, t0 = c.currentTime + at;
  const src = c.createBufferSource(); src.buffer = A.noise;
  const f = c.createBiquadFilter(); f.type = type; f.Q.value = q;
  f.frequency.setValueAtTime(f0, t0); f.frequency.exponentialRampToValueAtTime(Math.max(40, f1), t0 + dur);
  const g = c.createGain(); g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(gain, t0 + 0.005);
  g.gain.exponentialRampToValueAtTime(0.0008, t0 + dur);
  src.connect(f); f.connect(g); g.connect(A.sfx); src.start(t0, Math.random() * 0.5, dur + 0.05);
}
function tone(freq, dur, gain = 0.12, at = 0, type = "sine") {
  if (!A.ctx) return;
  const c = A.ctx, t0 = c.currentTime + at, o = c.createOscillator(), g = c.createGain();
  o.type = type; o.frequency.value = freq; g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(gain, t0 + 0.01);
  g.gain.exponentialRampToValueAtTime(0.0005, t0 + dur); o.connect(g); g.connect(A.sfx); o.start(t0); o.stop(t0 + dur + 0.05);
}
const SFX = {
  hover: () => noiseBurst({ dur: 0.03, f0: 5000, q: 2, gain: 0.05, type: "highpass" }),
  click: () => { tone(620, 0.06, 0.06); noiseBurst({ dur: 0.02, f0: 3000, gain: 0.08 }); },
  slide: () => noiseBurst({ dur: 0.32, f0: 700, f1: 2600, q: 0.8, gain: 0.22 }),
  flip: () => { noiseBurst({ dur: 0.05, f0: 2500, gain: 0.3 }); noiseBurst({ dur: 0.09, f0: 1400, gain: 0.2, at: 0.07 }); },
  chime: () => { tone(880, 1.2, 0.05); tone(1318.5, 1.4, 0.035, 0.05); tone(1760, 1.0, 0.02, 0.1); },
  shuffle: () => { for (let i = 0; i < 28; i++) noiseBurst({ dur: 0.025, f0: 2600 + (i % 5) * 300, q: 1.5, gain: 0.12, at: 0.45 + i * 0.055 + (i % 3) * 0.008 }); },
  deal: (n) => { for (let i = 0; i < n; i++) noiseBurst({ dur: 0.05, f0: 1800, f1: 900, gain: 0.07, at: i * 0.04 }); },
  cut: () => { noiseBurst({ dur: 0.06, f0: 300, gain: 0.25, type: "lowpass" }); tone(140, 0.12, 0.08, 0, "square"); },
};

// ---- Oracle voice: PCM queue with instant flush
function playPcm(utt, buf) {
  if (!A.ctx || utt !== S.currentUtt || !S.oracleSpeaking) return; // stale or cut: drop
  const pcm = new Int16Array(buf, 4);
  if (!pcm.length) return;
  const audio = A.ctx.createBuffer(1, pcm.length, SR); // browser resamples 24 kHz to the device rate
  const ch = audio.getChannelData(0);
  for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
  const src = A.ctx.createBufferSource(); src.buffer = audio; src.connect(A.voice);
  const startAt = Math.max(A.ctx.currentTime + 0.05, A.playHead);
  src.start(startAt); A.playHead = startAt + audio.duration;
  src.onended = () => { A.sources = A.sources.filter((s) => s !== src); checkPlaybackDone(utt); };
  A.sources.push(src);
}

function stopOracleAudio() {
  // Flush every queued/playing PCM node immediately (zero overlap).
  for (const s of A.sources) { s.onended = null; try { s.stop(); } catch { /* not started */ } s.disconnect(); }
  A.sources = []; A.playHead = 0;
  if (S.oracleSpeaking) {
    S.oracleSpeaking = false;
    markInterrupted(S.currentUtt);
    sendPlaybackDone(S.currentUtt);
  }
}

function checkPlaybackDone(utt) {
  if (utt === S.currentUtt && S.oracleSpeaking && S.audioEndSeen.has(utt) && A.sources.length === 0) {
    S.oracleSpeaking = false;
    sendPlaybackDone(utt);
    onOracleFinished(utt, false);
  }
}
function sendPlaybackDone(utt) {
  if (S.doneSent.has(utt)) return;
  S.doneSent.add(utt); send({ type: "playback_done", utt_id: utt });
}

function onOracleFinished(utt, interrupted) {
  setSpeaking(false);
  if (S.gameOver && utt === S.finalUtt) { setTimeout(showReplay, interrupted ? 300 : 900); return; }
  maybeOpenMic();
}

function bargeIn() {
  if (!S.oracleSpeaking) return false;
  const utt = S.currentUtt;
  stopOracleAudio();
  send({ type: "barge_in", utt_id: utt });
  SFX.cut();
  setSpeaking(false);
  if (S.gameOver && utt === S.finalUtt) setTimeout(showReplay, 400);
  return true;
}

// ============================================================================ microphone (Safari-safe)
const M = { stream: null, node: null, ratio: 1, t: 0, last: 0, out: new Int16Array(960), n: 0, failed: false };
const WORKLET = `class Tap extends AudioWorkletProcessor { process(inputs) { const c = inputs[0] && inputs[0][0]; if (c) this.port.postMessage(c.slice(0)); return true; } } registerProcessor("mic-tap", Tap);`;

async function ensureMic() {
  if (M.stream) return true;
  if (!navigator.mediaDevices?.getUserMedia) { M.failed = true; return false; }
  try {
    M.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
  } catch { M.failed = true; toast(t("noMic")); return false; }
  initAudio();
  const src = A.ctx.createMediaStreamSource(M.stream);
  const sink = A.ctx.createGain(); sink.gain.value = 0; sink.connect(A.ctx.destination);
  M.ratio = A.ctx.sampleRate / SR;
  try {
    const url = URL.createObjectURL(new Blob([WORKLET], { type: "application/javascript" }));
    await A.ctx.audioWorklet.addModule(url);
    M.node = new AudioWorkletNode(A.ctx, "mic-tap");
    M.node.port.onmessage = (e) => onMicSamples(e.data);
  } catch {
    M.node = A.ctx.createScriptProcessor(2048, 1, 1); // fallback for older Safari
    M.node.onaudioprocess = (e) => onMicSamples(e.inputBuffer.getChannelData(0).slice(0));
  }
  src.connect(M.node); M.node.connect(sink);
  return true;
}

function onMicSamples(f32) {
  if (!S.micStreaming || S.oracleSpeaking) { M.t = 0; M.n = 0; return; }
  // Linear resampler: device rate -> 24 kHz mono int16, sent in 40 ms packets.
  let t0 = M.t;
  while (t0 < f32.length - 1) {
    const i = Math.floor(t0), frac = t0 - i;
    const a = i < 0 ? M.last : f32[i], b = f32[i + 1];
    const v = Math.max(-1, Math.min(1, a + (b - a) * frac));
    M.out[M.n++] = v < 0 ? v * 32768 : v * 32767;
    if (M.n === M.out.length) { if (S.ws?.readyState === 1) S.ws.send(M.out.slice(0).buffer); M.n = 0; }
    t0 += M.ratio;
  }
  M.t = t0 - f32.length; M.last = f32[f32.length - 1];
}

const LISTENABLE = new Set(["theme", "draw", "answer", "advance", "replay"]);
function startStreaming() {
  if (S.micStreaming) return;
  S.micStreaming = true; M.n = 0; M.t = 0;
  send({ type: "mic_start" });
  $("#btn-speak").classList.add("listening"); $("#crystal").classList.add("listening");
  $("#crystal").classList.remove("locked"); $("#btn-speak").classList.remove("locked");
}
function stopStreaming(finalize) {
  if (!S.micStreaming) return;
  if (finalize && M.n > 0 && S.ws?.readyState === 1) S.ws.send(M.out.slice(0, M.n).buffer);
  S.micStreaming = false; M.n = 0;
  if (finalize) send({ type: "mic_stop" });
  $("#btn-speak").classList.remove("listening", "locked"); $("#crystal").classList.remove("listening", "locked");
}
async function maybeOpenMic() {
  if (S.mode !== "open" || !S.caps?.stt || S.oracleSpeaking || S.micStreaming || !LISTENABLE.has(S.awaiting) || S.drawing) return;
  if (!M.stream && !(await ensureMic())) return;
  if (!S.oracleSpeaking) startStreaming();
}

// Speak button / Space: identical behavior.
async function pttDown() {
  if ($("#game").hidden || (anyModalOpen() && $("#modal-replay").hidden)) return;
  S.pttHeld = true; $("#btn-speak").classList.add("pressed");
  const cut = bargeIn();
  if (!S.caps?.stt) { if (!cut) toast(t("noVoice")); $("#input-text").focus(); return; }
  if (!M.stream && !(await ensureMic())) return;
  if (S.mode === "closed") { if (S.pttHeld) startStreaming(); }
  else if (cut || !S.micStreaming) maybeOpenMic();
}
function pttUp() {
  if (!S.pttHeld) return;
  S.pttHeld = false; $("#btn-speak").classList.remove("pressed");
  if (S.mode === "closed") stopStreaming(true);
}

// ============================================================================ websocket
let reconnectDelay = 800;
function connect() {
  const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/game`;
  const ws = new WebSocket(url); ws.binaryType = "arraybuffer"; S.ws = ws;
  ws.onopen = () => {
    reconnectDelay = 800;
    if (S.started && S.name) { send({ type: "setup", player_name: S.name, lang: S.lang, speaking_mode: S.mode }); resetTable(); toast(t("restarted")); }
  };
  ws.onmessage = (ev) => {
    if (ev.data instanceof ArrayBuffer) { playPcm(new DataView(ev.data).getUint32(0, true), ev.data); return; }
    let msg; try { msg = JSON.parse(ev.data); } catch { return; }
    (HANDLERS[msg.type] || (() => {}))(msg);
  };
  ws.onclose = () => {
    if (S.ws !== ws) return;
    stopOracleAudio(); stopStreaming(false);
    if (S.started) toast(t("reconnect"));
    setTimeout(connect, reconnectDelay); reconnectDelay = Math.min(8000, reconnectDelay * 2);
  };
}
function send(obj) { if (S.ws?.readyState === 1) S.ws.send(JSON.stringify(obj)); }

const HANDLERS = {
  hello(m) {
    S.caps = m.capabilities;
    updateStatusChip();
    $("#mode-note").textContent = S.caps.stt ? t("micNote") : t("micNoteNoStt");
    setOracleImage(m.oracle_image); setCardBack(m.card_back); setBackground(m.background);
    maybeOpenMic();
  },
  state(m) {
    Object.assign(S, { step: m.step, awaiting: m.awaiting, theme: m.theme, progress: m.progress, fanSize: m.fan_size, themeOptions: m.theme_options || [], suggestions: m.suggestions || [] });
    if (m.lang !== S.lang) { S.lang = m.lang; applyI18n(); }
    m.slots.forEach((c, i) => { if (c && !S.slots[i] && !S.drawing) placeCard(i, c); });
    renderProgress(); renderChips();
    $("#btn-next").disabled = !(m.awaiting === "advance" || m.awaiting === "answer");
    $("#fan").classList.toggle("awaiting-draw", m.awaiting === "draw");
    $("#fan").classList.toggle("locked", m.awaiting !== "draw");
    if ($("#fan").children.length !== m.fan_size && !S.drawing && !S.shuffling) renderFan(m.fan_size);
    $("#slots").classList.toggle("illuminate", m.step >= 5);
    maybeOpenMic();
  },
  oracle_say(m) {
    if (S.oracleSpeaking) stopOracleAudio();
    if (S.micStreaming && !S.pttHeld) stopStreaming(false); // server gates the mic while she speaks
    S.currentUtt = m.utt_id; S.oracleSpeaking = true; A.playHead = 0;
    if (m.final) S.finalUtt = m.utt_id;
    setMood(m.mood); setSpeaking(true);
    addVerbatim({ who: "oracle", step: m.step, text: m.text, utt: m.utt_id });
  },
  oracle_audio_end(m) {
    S.audioEndSeen.add(m.utt_id);
    if (m.rtf) $("#tl-rtf").textContent = `${m.rtf.toFixed(1)}x Real-Time`;
    checkPlaybackDone(m.utt_id);
  },
  oracle_interrupted(m) {
    markInterrupted(m.utt_id);
    if (m.utt_id === S.currentUtt && S.oracleSpeaking) { stopOracleAudio(); onOracleFinished(m.utt_id, true); }
  },
  oracle_note(m) { addNote(m.step, m.text); },
  shuffle(m) { shuffleFan(m.fan_size); },
  card_drawn(m) { drawCard(m.slot, m.fan_index, m.card); },
  transcript(m) {
    const live = $("#live-transcript");
    if (m.final) {
      live.hidden = true; live.textContent = "";
      S.micStreaming = false;
      $("#btn-speak").classList.remove("listening", "locked"); $("#crystal").classList.remove("listening", "locked");
      if (!m.text) setTimeout(maybeOpenMic, 350);
    } else { live.hidden = false; live.textContent = `🎙 ${m.text}…`; }
  },
  player_said(m) { addVerbatim({ who: "player", step: m.step, text: m.text, source: m.source }); },
  vad(m) {
    const root = document.documentElement.style;
    root.setProperty("--vad-p", m.p_end.toFixed(3));
    const locked = m.end_of_turn;
    root.setProperty("--vad-color", locked ? "#2fe39a" : "#f5b942");
    $("#crystal").classList.toggle("locked", locked); $("#btn-speak").classList.toggle("locked", locked);
  },
  telemetry(m) {
    $("#tl-frames").textContent = m.mimi_frames;
    $("#tl-tokens").textContent = m.text_tokens;
    if (m.tts_rtf) $("#tl-rtf").textContent = `${m.tts_rtf.toFixed(1)}x Real-Time`;
    else if (S.caps && !S.caps.tts) $("#tl-rtf").textContent = "— (tone voice)";
  },
  game_over(m) { S.gameOver = true; S.finalUtt = m.utt_id; S.summary = { text: m.summary || "", theme: m.theme_label || "", at: new Date() }; renderSummary(); if (!S.oracleSpeaking && S.doneSent.has(m.utt_id)) showReplay(); },
  replay_ready() { stopStreaming(false); openReplaySetup(); },
  error(m) { if (m.message === "stt_busy") toast(t("sttBusy")); },
  pong() {},
};

// ============================================================================ visuals
function updateStatusChip() {
  const c = S.caps; const chip = $("#status-chip");
  if (!c) { chip.textContent = t("loading"); return; }
  chip.textContent = c.stt ? t("statusVoice")(c) : t("statusText")(c);
}
function setOracleImage(url) {
  const img = $("#oracle-img");
  if (!url) { img.hidden = true; $("#oracle-fallback").hidden = false; return; }
  img.onload = () => { img.hidden = false; $("#oracle-fallback").hidden = true; $("#oracle-stage").classList.add("has-art"); };
  img.onerror = () => { img.hidden = true; $("#oracle-fallback").hidden = false; $("#oracle-stage").classList.remove("has-art"); };
  if (img.getAttribute("src") !== url) img.src = url;
}
let cardBackUrl = null;
function setBackground(url) {
  const art = $("#table-art"); if (!art) return;
  if (!url) { document.body.classList.remove("has-bg-art"); art.style.backgroundImage = ""; return; }
  const img = new Image();  // swap only once loaded, so the low-poly table never flashes to black
  img.onload = () => { art.style.backgroundImage = `url("${url}")`; document.body.classList.add("has-bg-art"); };
  img.src = url;
}
function setCardBack(url) { cardBackUrl = url; $$(".back").forEach(styleBack); }
function styleBack(el) {
  if (cardBackUrl) { el.classList.add("has-art"); el.style.backgroundImage = `url("${cardBackUrl}")`; }
  else { el.classList.remove("has-art"); el.style.backgroundImage = ""; }
}
function makeBack() { const b = document.createElement("span"); b.className = "back"; styleBack(b); return b; }

function setMood(mood) {
  const [a, b] = MOODS[mood] || MOODS.arcane;
  const root = document.documentElement.style;
  root.setProperty("--mood-a", a); root.setProperty("--mood-b", b);
  $("#crystal").dataset.mood = mood;
}
function setSpeaking(on) {
  $("#crystal").classList.toggle("speaking", on);
  const stop = $("#btn-stop");
  stop.classList.toggle("show", on); stop.setAttribute("aria-hidden", String(!on)); stop.tabIndex = on ? 0 : -1;
  // The text field stays live while she speaks: sending cuts her off and she answers what you wrote.
  $("#input-text").placeholder = t(on ? "typeInterrupt" : "typePlaceholder");
}

// cadence -> crystal energy
let energy = 0;
function animate() {
  if (A.analyser) {
    const buf = new Float32Array(A.analyser.fftSize); A.analyser.getFloatTimeDomainData(buf);
    let sum = 0; for (let i = 0; i < buf.length; i++) sum += buf[i] * buf[i];
    const rms = Math.sqrt(sum / buf.length), target = Math.min(1, rms * 7);
    energy += (target - energy) * (target > energy ? 0.45 : 0.08);
    document.documentElement.style.setProperty("--energy", energy.toFixed(3));
  }
  requestAnimationFrame(animate);
}

// ---- low-poly table (deterministic triangles)
function drawLowPoly() {
  const svg = $("#lowpoly"), W = 1600, H = 1000, cols = 16, rows = 10;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  let seed = 7; const rnd = () => ((seed = (seed * 9301 + 49297) % 233280) / 233280);
  const pts = [];
  for (let r = 0; r <= rows; r++) for (let c = 0; c <= cols; c++) {
    const edge = r === 0 || c === 0 || r === rows || c === cols;
    pts.push([c * W / cols + (edge ? 0 : (rnd() - 0.5) * 70), r * H / rows + (edge ? 0 : (rnd() - 0.5) * 60)]);
  }
  const palette = ["#0e160d", "#122012", "#172416", "#1c2c19", "#22351f", "#2a3a22", "#2f3b1f", "#3a3a1c"];
  let html = "";
  for (let r = 0; r < rows; r++) for (let c = 0; c < cols; c++) {
    const i = r * (cols + 1) + c, a = pts[i], b = pts[i + 1], d = pts[i + cols + 1], e = pts[i + cols + 2];
    const cx = (c + 0.5) / cols - 0.38, cy = (r + 0.5) / rows - 0.55, dist = Math.sqrt(cx * cx * 1.4 + cy * cy);
    for (const tri of [[a, b, e], [a, e, d]]) {
      const shade = Math.max(0, Math.min(palette.length - 1, Math.floor((1 - dist * 1.25) * palette.length + rnd() * 2 - 1)));
      html += `<polygon points="${tri.map((p) => p.join(",")).join(" ")}" fill="${palette[shade]}" stroke="#0a0f09" stroke-width="1.2" stroke-opacity=".55"/>`;
    }
  }
  svg.innerHTML = html;
}

// ---- fan
function renderFan(n, { delayed = false } = {}) {
  const fan = $("#fan"); fan.innerHTML = "";
  const spread = n > 1 ? Math.min(7.5, 78 / (n - 1)) : 0;
  for (let i = 0; i < n; i++) {
    const btn = document.createElement("button");
    btn.className = "fan-card"; btn.type = "button";
    btn.style.setProperty("--angle", `${(i - (n - 1) / 2) * spread}deg`);
    btn.style.setProperty("--i", i);
    if (delayed) btn.style.setProperty("--delay", `${i * 45}ms`);
    btn.setAttribute("aria-label", `${t("left")}…${t("right")} #${i + 1}`);
    btn.appendChild(makeBack());
    btn.addEventListener("mouseenter", () => { if (S.awaiting === "draw") SFX.hover(); });
    btn.addEventListener("click", () => {
      if (S.awaiting !== "draw" || S.drawing) return;
      uiAction(() => send({ type: "fan_pick", fan_index: i }));
    });
    fan.appendChild(btn);
  }
}

function shuffleFan(n) {
  S.shuffling = true;
  const fan = $("#fan");
  if (fan.children.length !== n) renderFan(n);
  fan.classList.add("collapsed");
  SFX.shuffle();
  setTimeout(() => fan.classList.add("riffle"), 420);
  setTimeout(() => {
    fan.classList.remove("riffle");
    renderFan(n, { delayed: true });
    fan.classList.add("collapsed");
    requestAnimationFrame(() => requestAnimationFrame(() => { fan.classList.remove("collapsed"); SFX.deal(n); }));
    setTimeout(() => { S.shuffling = false; }, 900);
  }, 420 + 1850);
}

// ---- card faces (9:16 art or named placeholder)
function cardFace(card) {
  const face = document.createElement("div");
  face.className = "card-face";
  face.title = card.name;
  const placeholder = () => {
    face.innerHTML = "";
    const ph = document.createElement("div"); ph.className = "placeholder";
    ph.innerHTML = `<span class="numeral">${card.numeral}</span><svg viewBox="0 0 100 100" aria-hidden="true">${card.svg_sigil}</svg><span class="card-name"></span>`;
    ph.querySelector(".card-name").textContent = card.name;
    face.appendChild(ph);
  };
  if (card.asset_url) {
    const img = new Image(); img.alt = card.name; img.src = card.asset_url;
    img.onerror = placeholder; face.appendChild(img);
  } else placeholder();
  return face;
}

function placeCard(slot, card) {
  const el = $(`.slot[data-slot="${slot}"]`);
  el.querySelector(".floater")?.remove(); el.querySelector(".shadow")?.remove();
  const floater = document.createElement("div"); floater.className = "floater"; floater.style.setProperty("--slot", slot);
  floater.appendChild(cardFace(card));
  const shadow = document.createElement("div"); shadow.className = "shadow"; shadow.style.setProperty("--slot", slot);
  el.append(floater, shadow);
  el.classList.add("filled", "glow"); el.style.setProperty("--slot-mood", (MOODS[card.reading_mood] || MOODS.arcane)[0]);
  setTimeout(() => el.classList.remove("glow"), 2600);
  S.slots[slot] = card;
}

function drawCard(slot, fanIndex, card) {
  const fanCard = $("#fan").children[fanIndex];
  const slotEl = $(`.slot[data-slot="${slot}"]`);
  const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
  S.slots[slot] = null;
  if (!fanCard || reduced || !slotEl.animate) { fanCard?.remove(); placeCard(slot, card); SFX.flip(); return; }
  S.drawing = true;
  const from = fanCard.getBoundingClientRect(), to = slotEl.getBoundingClientRect();
  fanCard.style.visibility = "hidden";
  const fly = document.createElement("div"); fly.className = "flying-card";
  Object.assign(fly.style, { left: `${to.left}px`, top: `${to.top}px`, width: `${to.width}px`, height: `${to.height}px` });
  const flip = document.createElement("div"); flip.className = "flip";
  flip.append(makeBack(), cardFace(card)); fly.appendChild(flip); document.body.appendChild(fly);
  const s0 = from.width / to.width;
  const dx0 = from.left + from.width / 2 - (to.left + to.width / 2), dy0 = from.top + from.height / 2 - (to.top + to.height / 2);
  const midX = innerWidth * 0.38 - (to.left + to.width / 2), midY = innerHeight * 0.46 - (to.top + to.height / 2);
  SFX.slide();
  const anim = fly.animate([
    { transform: `translate(${dx0}px, ${dy0}px) perspective(1000px) rotateY(0deg) rotateZ(0deg) scale(${s0})`, offset: 0 },
    { transform: `translate(${midX}px, ${midY - 30}px) perspective(1000px) rotateY(90deg) rotateZ(-4deg) scale(1.55)`, offset: 0.32 },
    { transform: `translate(${midX}px, ${midY}px) perspective(1000px) rotateY(180deg) rotateZ(0deg) scale(1.75)`, offset: 0.55 },
    { transform: `translate(${midX * 0.2}px, ${midY * 0.2}px) perspective(1000px) rotateY(180deg) rotateZ(1deg) scale(1.12)`, offset: 0.85 },
    { transform: "translate(0, 0) perspective(1000px) rotateY(180deg) rotateZ(0deg) scale(1)", offset: 1 },
  ], { duration: 1900, easing: "cubic-bezier(.25,.75,.25,1)", fill: "forwards" });
  setTimeout(SFX.flip, 560); setTimeout(SFX.chime, 1000);
  anim.onfinish = () => {
    fly.remove(); placeCard(slot, card); S.drawing = false;
    fanCard.remove();
    const n = $("#fan").children.length; renderFan(n);
    renderProgress(); maybeOpenMic();
  };
}

function renderProgress() {
  $$(".progress .ball").forEach((b, i) => { // table balls only (the summary parchment has its own)
    const card = S.slots[i];
    b.classList.toggle("filled", !!card);
    b.style.setProperty("--ball-color", card ? (MOODS[card.reading_mood] || MOODS.arcane)[0] : "");
    b.classList.toggle("current", S.step === i + 2 && !card);
  });
}

// ---- chips / quick choices (UI parity for every voice action)
function renderChips() {
  const box = $("#chips"); if (!box) return; box.innerHTML = "";
  const add = (label, fn, cls = "") => {
    const b = document.createElement("button"); b.type = "button"; b.className = `chip ${cls}`; b.textContent = label;
    b.addEventListener("click", () => uiAction(fn)); box.appendChild(b);
  };
  const L = I18N[S.lang];
  const cap = $("#chips-caption");
  if (cap) cap.textContent = S.awaiting === "theme" ? L.capTheme : S.awaiting === "draw" ? L.capDraw
    : (S.awaiting === "answer" && (S.suggestions || []).length) ? L.capAnswer : "";
  if (S.awaiting === "theme" || (S.awaiting === "advance" && S.step === 1)) {
    const opts = S.awaiting === "theme" ? (S.themeOptions || []) : [];
    const order = [...opts, ...["love", "work", "inner"].filter((k) => !opts.includes(k))];
    if (opts.length >= 2) add(L.both, () => sendText(L.both), "theme");
    for (const k of order) add(L.themes[k], () => send({ type: "theme", theme: k }), "theme");
  } else if (S.awaiting === "draw") {
    for (const p of ["left", "center", "right"]) add(L[p], () => send({ type: "fan_pick", position: p }));
  } else if (S.awaiting === "answer") {
    // Replies written for the question she just asked (server-side), generic ones as a fallback.
    const replies = (S.suggestions || []).length ? S.suggestions : L.answers;
    for (const a of replies) add(a, () => sendText(a));
  }
  // No "Play Again" on the board: it lives only on the end-of-seance parchment.
}

function uiAction(fn) {
  // Any click while she talks cuts her off cleanly first (the server also cancels its stream).
  if (S.oracleSpeaking) { stopOracleAudio(); setSpeaking(false); }
  if (S.micStreaming && S.mode === "open") stopStreaming(false);
  SFX.click(); fn();
}
function sendText(text) { send({ type: "text_input", text }); }

// ---- parchment
function stepTag(step) { return I18N[S.lang].steps[step] ?? `#${step}`; }
function addVerbatim({ who, step, text, utt, source }) {
  const li = document.createElement("li"); li.className = who;
  const tag = document.createElement("span"); tag.className = "tag";
  tag.textContent = `${stepTag(step)} · ${who === "oracle" ? t("oracle") : `${S.name || t("you")}${source === "voice" ? " 🎙" : " ⌨"}`}`;
  const body = document.createElement("span"); body.textContent = text;
  li.append(tag, body); $("#log-verbatim").appendChild(li);
  if (utt) S.verbatim.set(utt, li);
  scrollLog("#panel-verbatim");
}
function markInterrupted(utt) {
  const li = S.verbatim.get(utt);
  if (!li || li.querySelector(".badge")) return;
  const b = document.createElement("span"); b.className = "badge"; b.textContent = `[${t("interrupted")}]`;
  li.querySelector(".tag").appendChild(b);
}
function addNote(step, text) {
  const li = document.createElement("li");
  const tag = document.createElement("span"); tag.className = "tag"; tag.textContent = stepTag(step);
  const body = document.createElement("span"); body.textContent = text;
  li.append(tag, body); $("#log-notes").appendChild(li);
  scrollLog("#panel-notes");
  const tab = $('.tab[data-tab="notes"]'); if (!tab.classList.contains("active")) tab.textContent = `${t("notes")} •`;
}
function scrollLog(sel) { const p = $(sel); p.scrollTop = p.scrollHeight; }

// ---- research drawer
let currentResearchTab = 0;
function renderResearch(i) {
  currentResearchTab = i;
  $("#research-body").innerHTML = RESEARCH[S.lang][i];
  $$("[data-rtab]").forEach((b) => b.classList.toggle("active", +b.dataset.rtab === i));
}

// ============================================================================ flow: title -> modals -> game -> replay
function anyModalOpen() { return $$(".modal").some((m) => !m.hidden); }
function showModal(id) { $$(".modal").forEach((m) => { m.hidden = m.id !== id; }); const first = $(`#${id} input, #${id} button`); first?.focus(); }
function hideModals() { $$(".modal").forEach((m) => { m.hidden = true; }); }

function resetTable() {
  S.slots = [null, null, null]; S.progress = 0; S.gameOver = false; S.finalUtt = null; S.drawing = false;
  $$(".slot").forEach((s) => { s.classList.remove("filled", "glow"); s.querySelector(".floater")?.remove(); s.querySelector(".shadow")?.remove(); });
  $("#slots").classList.remove("illuminate");
  renderFan(14); renderProgress();
  clearParchment();
}

function clearParchment() {
  $("#log-verbatim").replaceChildren(); $("#log-notes").replaceChildren();
  S.verbatim.clear();
  $('.tab[data-tab="notes"]').textContent = t("notes");
  $("#panel-verbatim").scrollTop = 0; $("#panel-notes").scrollTop = 0;
}

function openReplaySetup() {
  S.replayMode = true;
  $("#input-name").value = S.name;
  $$('input[name="lang"]').forEach((r) => { r.checked = r.value === S.lang; });
  $$('input[name="mode"]').forEach((r) => { r.checked = r.value === S.mode; });
  showModal("modal-name");
}
// ---- end-of-seance parchment: the three cards, their balls, Hilda's recap, and a copy button
function renderSummary() {
  const sum = S.summary; if (!sum) return;
  const locale = S.lang === "fr" ? "fr-FR" : "en-GB";
  const when = sum.at.toLocaleString(locale, { dateStyle: "full", timeStyle: "short" });
  $("#summary-meta").textContent = [sum.theme, when].filter(Boolean).join(" · ");
  const cards = $("#summary-cards"); cards.replaceChildren();
  const balls = $("#summary-balls"); balls.replaceChildren();
  S.slots.forEach((card, i) => {
    if (i) { const r = document.createElement("span"); r.className = "rail"; balls.appendChild(r); }
    const b = document.createElement("span"); b.className = "ball"; balls.appendChild(b);
    if (!card) return;
    b.classList.add("filled"); b.style.setProperty("--ball-color", (MOODS[card.reading_mood] || MOODS.arcane)[0]);
    const fig = document.createElement("figure"); const face = document.createElement("div"); face.className = "face";
    face.appendChild(cardFace(card));
    const cap = document.createElement("figcaption"); cap.textContent = `${card.numeral} · ${card.name}`;
    fig.append(face, cap); cards.appendChild(fig);
  });
  $("#summary-text").textContent = sum.text;
}

function summaryClipboardText() {
  const sum = S.summary; const locale = S.lang === "fr" ? "fr-FR" : "en-GB";
  const when = sum.at.toLocaleString(locale, { dateStyle: "full", timeStyle: "short" });
  const cards = S.slots.filter(Boolean).map((c, i) => `${["I", "II", "III"][i]}. ${c.name} (${c.numeral})`);
  return [`${t("gameTitle")} — ${t("readingOf")} ${when}`, sum.theme, "", ...cards, "", sum.text, "", "— Hilda"]
    .filter((l, i, a) => l !== "" || a[i - 1] !== "").join("\n");
}

async function copySummary() {
  const text = summaryClipboardText();
  try { await navigator.clipboard.writeText(text); toast(t("copied")); }
  catch {
    const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select();
    const ok = document.execCommand("copy"); ta.remove(); toast(t(ok ? "copied" : "copyFail"));
  }
}

function restartGame() {
  stopOracleAudio(); hideModals();
  $("#settings-panel").hidden = true; $("#btn-settings").setAttribute("aria-expanded", "false");
  S.summary = null; resetTable();
  send({ type: "setup", player_name: S.name, lang: S.lang, speaking_mode: S.mode });
  toast(t("restarted"));
}

function showReplay() {
  if (!$("#modal-replay").hidden || !S.gameOver) return;
  showModal("modal-replay");
  maybeOpenMic(); // "play again" / "rejouer" by voice still works while the modal is up
}

function bindUI() {
  $("#btn-start").addEventListener("click", () => {
    initAudio(); SFX.click();
    if (!S.ws) connect();
    $("#title-screen").hidden = true;
    $("#input-name").value = S.name;
    $$('input[name="lang"]').forEach((r) => { r.checked = r.value === S.lang; });
    showModal("modal-name");
  });
  $$('input[name="lang"]').forEach((r) => r.addEventListener("change", () => { S.lang = r.value; applyI18n(); }));

  $("#form-name").addEventListener("submit", (e) => {
    e.preventDefault();
    const name = $("#input-name").value.trim(); if (!name) return;
    S.name = name; S.lang = $('input[name="lang"]:checked').value; applyI18n(); SFX.click();
    $("#mode-note").textContent = S.caps && !S.caps.stt ? t("micNoteNoStt") : t("micNote");
    showModal("modal-mode");
  });
  $("#btn-mode-back").addEventListener("click", () => showModal("modal-name"));
  $("#form-mode").addEventListener("submit", async (e) => {
    e.preventDefault();
    S.mode = $('input[name="mode"]:checked').value; SFX.click();
    hideModals();
    $("#game").hidden = false; $("#name-bubble").textContent = S.name; applyI18n();
    if (S.caps?.stt || !S.caps) ensureMic(); // inside the user gesture (Safari)
    if (S.replayMode) {
      resetTable(); send({ type: "replay", player_name: S.name, lang: S.lang, speaking_mode: S.mode });
    } else {
      resetTable(); send({ type: "setup", player_name: S.name, lang: S.lang, speaking_mode: S.mode });
    }
    S.started = true; S.replayMode = false;
  });

  $("#btn-replay").addEventListener("click", () => { SFX.click(); openReplaySetup(); });
  $("#btn-copy-summary").addEventListener("click", () => { SFX.click(); copySummary(); });
  $("#btn-restart").addEventListener("click", () => { SFX.click(); if (S.started && S.name) restartGame(); });

  // settings
  $("#btn-settings").addEventListener("click", () => {
    const p = $("#settings-panel"); p.hidden = !p.hidden; $("#btn-settings").setAttribute("aria-expanded", String(!p.hidden)); SFX.click();
  });
  $("#set-lang").addEventListener("change", (e) => { S.lang = e.target.value; applyI18n(); send({ type: "settings", lang: S.lang }); });
  $("#set-mode").addEventListener("change", (e) => {
    const prev = S.mode; S.mode = e.target.value; applyI18n(); send({ type: "settings", speaking_mode: S.mode });
    if (prev === "open" && S.mode === "closed") stopStreaming(true);
    if (S.mode === "open") maybeOpenMic();
  });
  $("#set-bgm-file").addEventListener("change", (e) => { const f = e.target.files?.[0]; if (f) useBgmFile(f); });
  $("#btn-bgm-default").addEventListener("click", useDrone);
  $("#vol-bgm").addEventListener("input", (e) => { if (A.ctx) A.bgm.gain.setTargetAtTime(+e.target.value, A.ctx.currentTime, 0.05); });
  $("#vol-sfx").addEventListener("input", (e) => { if (A.ctx) A.sfx.gain.setTargetAtTime(+e.target.value, A.ctx.currentTime, 0.05); SFX.click(); });
  $("#vol-voice").addEventListener("input", (e) => { if (A.ctx) A.voice.gain.setTargetAtTime(+e.target.value, A.ctx.currentTime, 0.05); });

  // research drawer
  $("#btn-research").addEventListener("click", () => { renderResearch(currentResearchTab); $("#research-drawer").hidden = false; SFX.click(); });
  $("#btn-research-close").addEventListener("click", () => { $("#research-drawer").hidden = true; });
  $("#research-drawer").addEventListener("click", (e) => { if (e.target.id === "research-drawer") e.target.hidden = true; });
  $$("[data-rtab]").forEach((b) => b.addEventListener("click", () => renderResearch(+b.dataset.rtab)));

  // parchment tabs + mobile drawer
  $$(".tab[data-tab]").forEach((b) => b.addEventListener("click", () => {
    $$(".tab[data-tab]").forEach((x) => { const on = x === b; x.classList.toggle("active", on); x.setAttribute("aria-selected", String(on)); });
    $("#panel-verbatim").hidden = b.dataset.tab !== "verbatim"; $("#panel-notes").hidden = b.dataset.tab !== "notes";
    $("#panel-verbatim").classList.toggle("active", b.dataset.tab === "verbatim"); $("#panel-notes").classList.toggle("active", b.dataset.tab === "notes");
    if (b.dataset.tab === "notes") b.textContent = t("notes");
  }));
  $("#btn-parchment").addEventListener("click", () => {
    const p = $("#parchment"); p.classList.toggle("open"); $("#btn-parchment").setAttribute("aria-expanded", String(p.classList.contains("open")));
  });

  // text + next
  $("#form-text").addEventListener("submit", (e) => {
    e.preventDefault();
    const v = $("#input-text").value.trim(); if (!v) return;
    $("#input-text").value = ""; uiAction(() => sendText(v));
  });
  $("#btn-next").addEventListener("click", () => uiAction(() => send({ type: "advance_step" })));
  $("#btn-stop").addEventListener("click", () => { if (bargeIn()) $("#input-text").focus(); });

  // speak button (pointer) + Space (keyboard parity)
  const speak = $("#btn-speak");
  speak.addEventListener("pointerdown", (e) => { e.preventDefault(); speak.setPointerCapture?.(e.pointerId); pttDown(); });
  speak.addEventListener("pointerup", pttUp); speak.addEventListener("pointercancel", pttUp);
  speak.addEventListener("contextmenu", (e) => e.preventDefault());
  const typing = (el) => el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable);
  addEventListener("keydown", (e) => {
    if (e.code !== "Space" || typing(document.activeElement) || $("#game").hidden || anyModalOpen()) return;
    e.preventDefault();
    if (document.activeElement?.tagName === "BUTTON") document.activeElement.blur(); // no accidental click on keyup
    if (!e.repeat) pttDown();
  });
  addEventListener("keyup", (e) => {
    if (e.code !== "Space" || typing(document.activeElement)) return;
    e.preventDefault(); pttUp();
  });
  addEventListener("keydown", (e) => {
    if (e.key === "Escape") { $("#research-drawer").hidden = true; $("#settings-panel").hidden = true; }
  });

  // parallax depth on the floating cards
  const stage = $(".table-area");
  stage.addEventListener("pointermove", (e) => {
    const r = stage.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width - 0.5, y = (e.clientY - r.top) / r.height - 0.5;
    $("#slots").style.setProperty("--tilt-y", `${x * 14}deg`); $("#slots").style.setProperty("--tilt-x", `${8 - y * 10}deg`);
  });
  stage.addEventListener("pointerleave", () => { $("#slots").style.setProperty("--tilt-y", "0deg"); $("#slots").style.setProperty("--tilt-x", "8deg"); });

  // keep the socket alive behind proxies (Spaces)
  setInterval(() => send({ type: "ping" }), 25000);
}

// ============================================================================ boot
drawLowPoly();
renderFan(14);
bindUI();
applyI18n();
requestAnimationFrame(animate);
fetch("/api/manifest").then((r) => r.json()).then((m) => { setOracleImage(m.oracle_image); setCardBack(m.card_back); setBackground(m.background); }).catch(() => {});
