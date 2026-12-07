"""Deterministic cartomancy engine (zero external LLM, zero ML).

Everything the Oracle says is assembled from fixed bilingual templates, the drawn cards, the
chosen theme, and rule-based parses of what the player said (intent, fan pick, stance, echo).
The engine is pure Python: `Consultation` consumes player events and returns a list of
effects (`Say`, `Note`, `Shuffle`, `Drawn`, ...) that `main.py` turns into WebSocket messages
and Oracle speech.
"""

from __future__ import annotations

import random
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Literal

Lang = Literal["fr", "en"]
Theme = Literal["love", "work", "inner"]
Mood = Literal["auspicious", "romantic", "warning", "arcane"]
Stance = Literal["bold", "hesitant", "guarded", "open"]
Position = Literal["left", "center", "right"]

# Words the Oracle must never say aloud (SPEC Section 5, rule 2). Checked by the test-suite.
FORBIDDEN_SPOKEN_TERMS = (
    "kyutai", "moshi", "mimi", "pocket tts", "pocket-tts", "stt", "vad", "drifting objective",
    "delayed stream", "cuda", "token", "weights", "research paper",
)


# ============================================================================ deck
@dataclass(frozen=True)
class Card:
    id: str
    numeral: str
    name_fr: str
    name_en: str
    asset_filename: str  # 9:16 art in assets/cards/ (any of .png/.jpg/.jpeg/.webp with this stem)
    svg_sigil: str  # inner SVG markup for a 0 0 100 100 viewBox (woodcut fallback art)
    reading_mood: Mood
    core_meaning_fr: str
    core_meaning_en: str
    shadow_aspect_fr: str
    shadow_aspect_en: str
    readings: dict[str, dict[str, str]]  # theme -> lang -> reading

    def name(self, lang: Lang) -> str:
        return self.name_fr if lang == "fr" else self.name_en

    def core(self, lang: Lang) -> str:
        return self.core_meaning_fr if lang == "fr" else self.core_meaning_en

    def shadow(self, lang: Lang) -> str:
        return self.shadow_aspect_fr if lang == "fr" else self.shadow_aspect_en

    def reading(self, theme: Theme, lang: Lang) -> str:
        return self.readings[theme][lang]


def _r(love_fr: str, love_en: str, work_fr: str, work_en: str, inner_fr: str, inner_en: str):
    return {
        "love": {"fr": love_fr, "en": love_en},
        "work": {"fr": work_fr, "en": work_en},
        "inner": {"fr": inner_fr, "en": inner_en},
    }


_S = 'fill="none" stroke="currentColor" stroke-width="4" stroke-linecap="round" stroke-linejoin="round"'

DECK: tuple[Card, ...] = (
    Card(
        "fool", "0", "Le Mat", "The Fool", "00_the_fool.png",
        f'<g {_S}><circle cx="50" cy="28" r="10"/><path d="M50 38 L50 66 M50 66 L36 88 M50 66 L64 88 M30 50 L70 46"/><path d="M14 92 L86 92" stroke-dasharray="4 6"/></g>',
        "auspicious",
        "un saut dans l'inconnu, un départ neuf et une sainte insouciance",
        "a leap into the unknown, a fresh start and a holy recklessness",
        "une naïveté qui marche droit vers la falaise",
        "a naivety that strolls straight off the cliff",
        _r(
            "En amour, cette lame te pousse à oser le premier pas, sans garantie, juste pour le frisson.",
            "In love, this card dares you to take the first step with no guarantees, just for the thrill.",
            "Côté travail, c'est une envie de tout recommencer ailleurs, sac sur l'épaule et poches vides.",
            "At work, it is the urge to start over somewhere else, pack on your shoulder and pockets empty.",
            "En toi, c'est l'enfant qui veut sauter dans la flaque, et qui a parfaitement raison.",
            "Within you, it is the child who wants to jump in the puddle, and is perfectly right to.",
        ),
    ),
    Card(
        "magician", "I", "Le Bateleur", "The Magician", "01_the_magician.png",
        f'<g {_S}><path d="M28 30 C28 18 46 18 50 30 C54 42 72 42 72 30 C72 18 54 18 50 30 C46 42 28 42 28 30 Z"/><path d="M50 48 L50 86 M30 62 L70 62"/><circle cx="50" cy="48" r="3"/></g>',
        "arcane",
        "le talent, la volonté, et tous les outils déjà posés sur ta table",
        "skill, will, and every tool already laid out on your table",
        "des tours de passe-passe et des promesses sans rien dans la manche",
        "parlor tricks and promises with nothing up the sleeve",
        _r(
            "En amour, tu as déjà tout ce qu'il faut pour séduire, encore faut-il cesser de jongler et choisir.",
            "In love, you already have every charm you need, if you stop juggling and actually choose.",
            "Au travail, tes compétences suffisent, mon chou, il ne manque que le geste qui les met en scène.",
            "At work, your skills are enough, darling, all that is missing is the gesture that puts them on stage.",
            "En toi, la volonté est un muscle, et cette lame te rappelle que tu ne l'as pas encore fait travailler.",
            "Within you, will is a muscle, and this card reminds you that you have barely used it.",
        ),
    ),
    Card(
        "high_priestess", "II", "La Papesse", "The High Priestess", "02_the_high_priestess.png",
        f'<g {_S}><path d="M22 90 L22 24 M78 90 L78 24"/><path d="M40 30 A12 12 0 1 0 60 30 A9 9 0 1 1 40 30 Z"/><rect x="38" y="52" width="24" height="30" rx="3"/></g>',
        "arcane",
        "les secrets, l'intuition, ce savoir silencieux sous les mots",
        "secrets, intuition, the quiet knowing beneath the words",
        "un silence qui durcit jusqu'à devenir un mur",
        "a silence that hardens until it becomes a wall",
        _r(
            "En amour, quelque chose n'a pas été dit, et ton intuition le sait déjà très bien.",
            "In love, something has gone unsaid, and your intuition already knows exactly what.",
            "Au travail, garde tes plans dans ta poche encore un peu, ce que tu sais vaut de l'or tant que c'est caché.",
            "At work, keep your plans in your pocket a little longer, what you know is gold while it stays hidden.",
            "En toi, une petite voix chuchote depuis des semaines, il serait temps de lui tirer une chaise.",
            "Within you, a small voice has been whispering for weeks, it is time to pull up a chair for it.",
        ),
    ),
    Card(
        "empress", "III", "L'Impératrice", "The Empress", "03_the_empress.png",
        f'<g {_S}><path d="M30 34 L38 18 L50 30 L62 18 L70 34 Z"/><circle cx="50" cy="56" r="16"/><path d="M50 72 L50 92 M40 84 L60 84"/></g>',
        "romantic",
        "l'abondance, la chaleur, tout ce qui pousse parce qu'on en prend soin",
        "abundance, warmth, everything that grows because it is tended",
        "l'étouffement, donner jusqu'à ce qu'il ne reste plus rien",
        "smothering, giving until there is nothing left",
        _r(
            "En amour, c'est une saison fertile, la tendresse que tu sèmes revient en bouquets.",
            "In love, it is a fertile season, the tenderness you plant comes back in bouquets.",
            "Au travail, un projet que tu as patiemment nourri est prêt à donner ses fruits.",
            "At work, a project you have patiently fed is ready to bear fruit.",
            "En toi, il est temps de te traiter comme un jardin, et non comme une corvée.",
            "Within you, it is time to treat yourself like a garden, not like a chore.",
        ),
    ),
    Card(
        "lovers", "VI", "L'Amoureux", "The Lovers", "06_the_lovers.png",
        f'<g {_S}><path d="M50 82 C20 62 22 34 38 34 C46 34 50 42 50 46 C50 42 54 34 62 34 C78 34 80 62 50 82 Z"/><path d="M50 12 L50 26 M43 19 L57 19"/></g>',
        "romantic",
        "un choix du cœur, une union, des valeurs qui se montrent enfin",
        "a choice of the heart, a union, values finally made visible",
        "l'indécision, un cœur fendu en deux",
        "indecision, a heart split right down the middle",
        _r(
            "En amour, deux chemins se présentent et tu ne pourras pas danser sur les deux à la fois.",
            "In love, two paths open before you, and you cannot waltz down both at once.",
            "Au travail, un partenariat ou un choix de valeurs se joue, choisis ce qui te ressemble.",
            "At work, a partnership or a choice of values is at stake, pick what truly looks like you.",
            "En toi, la vraie question n'est pas qui aimer, mais ce que tu refuses de trahir.",
            "Within you, the real question is not whom to love, but what you refuse to betray.",
        ),
    ),
    Card(
        "chariot", "VII", "Le Chariot", "The Chariot", "07_the_chariot.png",
        f'<g {_S}><rect x="28" y="34" width="44" height="30" rx="2"/><circle cx="34" cy="74" r="10"/><circle cx="66" cy="74" r="10"/><path d="M40 34 L50 16 L60 34"/></g>',
        "auspicious",
        "l'élan, la victoire par la volonté, les rênes bien en main",
        "momentum, victory through will, the reins held firmly",
        "foncer sans regarder, ou deux chevaux qui tirent chacun de leur côté",
        "charging ahead blind, or two horses pulling in opposite directions",
        _r(
            "En amour, ça avance enfin, à condition que vous teniez les rênes tous les deux.",
            "In love, things are finally moving, as long as you both hold the reins.",
            "Au travail, c'est le moment de foncer, ta détermination ouvre la route devant toi.",
            "At work, now is the moment to charge, your determination clears the road ahead.",
            "En toi, tu sais exactement où tu vas, il te reste à accepter la vitesse.",
            "Within you, you know exactly where you are going, now accept the speed.",
        ),
    ),
    Card(
        "strength", "VIII", "La Force", "Strength", "08_strength.png",
        f'<g {_S}><path d="M26 30 C26 18 46 18 50 30 C54 42 74 42 74 30 C74 18 54 18 50 30 C46 42 26 42 26 30 Z"/><circle cx="50" cy="66" r="18"/><path d="M42 62 L46 66 M58 62 L54 66 M44 74 Q50 78 56 74"/></g>',
        "auspicious",
        "un courage tranquille, apprivoiser la bête avec patience",
        "gentle courage, taming the beast with patience",
        "le doute de soi déguisé en lion",
        "self-doubt wearing a lion's mask",
        _r(
            "En amour, la douceur sera plus forte que n'importe quel ultimatum.",
            "In love, gentleness will prove stronger than any ultimatum.",
            "Au travail, ta patience est ton arme secrète, garde la tête froide face aux fauves.",
            "At work, patience is your secret weapon, keep a cool head among the beasts.",
            "En toi, la bête que tu crains n'attend qu'une main tendue pour se coucher.",
            "Within you, the beast you fear is only waiting for an open hand to lie down.",
        ),
    ),
    Card(
        "hermit", "IX", "L'Hermite", "The Hermit", "09_the_hermit.png",
        f'<g {_S}><path d="M50 14 L50 90"/><path d="M38 40 L62 40 L58 60 L42 60 Z"/><path d="M50 46 L50 54" stroke-width="6"/><path d="M30 90 L70 90"/></g>',
        "arcane",
        "la solitude, la lumière intérieure, la lente recherche de la vérité",
        "solitude, an inner light, the slow search for truth",
        "un isolement qui oublie de rentrer à la maison",
        "an isolation that forgets to come home",
        _r(
            "En amour, un temps de recul te montrera ce que tu cherches vraiment chez l'autre.",
            "In love, a step back will show you what you are truly seeking in another.",
            "Au travail, ralentis, étudie, la réponse viendra de ta propre lanterne et non du bruit des autres.",
            "At work, slow down and study, the answer will come from your own lantern, not from other people's noise.",
            "En toi, le silence n'est pas vide, c'est une pièce où tu ne t'es pas encore assis.",
            "Within you, silence is not empty, it is a room you have not sat down in yet.",
        ),
    ),
    Card(
        "wheel", "X", "La Roue de Fortune", "The Wheel of Fortune", "10_wheel_of_fortune.png",
        f'<g {_S}><circle cx="50" cy="50" r="32"/><circle cx="50" cy="50" r="8"/><path d="M50 18 L50 82 M18 50 L82 50 M27 27 L73 73 M73 27 L27 73"/></g>',
        "arcane",
        "les cycles, la chance qui tourne, ce qui descend finit par remonter",
        "cycles, luck turning, what goes down comes back up",
        "s'accrocher à la roue pendant qu'elle tourne",
        "clinging to the wheel while it turns",
        _r(
            "En amour, une vieille histoire revient faire un tour, ou un nouveau chapitre tourne la page.",
            "In love, an old story comes back for one more spin, or a new chapter turns the page.",
            "Au travail, la chance tourne en ta faveur, saisis la poignée quand elle passe devant toi.",
            "At work, luck is turning your way, grab the handle as it swings past.",
            "En toi, tu répètes un cycle connu, et cette fois tu peux choisir d'en sortir.",
            "Within you, you are repeating a familiar loop, and this time you can choose to step off.",
        ),
    ),
    Card(
        "death", "XIII", "L'Arcane sans nom", "Death", "13_death.png",
        f'<g {_S}><path d="M36 20 C36 8 64 8 64 20 L64 34 L36 34 Z"/><circle cx="44" cy="24" r="3"/><circle cx="56" cy="24" r="3"/><path d="M24 90 L60 40 M60 40 C70 44 80 54 82 66"/></g>',
        "warning",
        "une fin qui fait place nette, une transformation",
        "an ending that clears the ground, a transformation",
        "refuser d'enterrer ce qui est déjà mort",
        "refusing to bury what is already dead",
        _r(
            "En amour, quelque chose doit finir pour que quelque chose de vrai commence.",
            "In love, something has to end so that something true can begin.",
            "Au travail, un chapitre se clôt, ne le retiens pas par la manche.",
            "At work, a chapter is closing, do not hold it back by the sleeve.",
            "En toi, une vieille peau tombe, ça gratte, et c'est très bon signe.",
            "Within you, an old skin is shedding, it itches, and that is a very good sign.",
        ),
    ),
    Card(
        "devil", "XV", "Le Diable", "The Devil", "15_the_devil.png",
        f'<g {_S}><path d="M34 34 L26 14 L42 28 M66 34 L74 14 L58 28"/><circle cx="50" cy="44" r="16"/><path d="M36 76 L64 76 M40 70 L40 92 M60 70 L60 92"/><path d="M44 42 L46 44 M56 42 L54 44"/></g>',
        "warning",
        "les attaches, la tentation, des chaînes que tu pourrais retirer",
        "attachments, temptation, chains you could slip off",
        "aimer ses chaînes au point de les polir",
        "loving your chains so much you polish them",
        _r(
            "En amour, une passion te tient plus que tu ne la tiens, regarde bien qui tient la laisse.",
            "In love, a passion is holding you more than you hold it, check who is holding the leash.",
            "Au travail, l'argent facile ou une habitude toxique te coûte plus cher qu'il n'y paraît.",
            "At work, easy money or a toxic habit is costing you more than it seems.",
            "En toi, une dépendance murmure qu'elle te protège, c'est un menteur très poli.",
            "Within you, a dependency whispers that it protects you, it is a very polite liar.",
        ),
    ),
    Card(
        "tower", "XVI", "La Maison Dieu", "The Tower", "16_the_tower.png",
        f'<g {_S}><path d="M36 90 L36 34 L64 34 L64 90"/><path d="M32 34 L36 24 L64 24 L68 34"/><path d="M70 8 L56 26 L64 28 L50 46"/><path d="M44 50 L44 58 M56 64 L56 72"/></g>',
        "warning",
        "le bouleversement soudain, la foudre qui libère",
        "sudden upheaval, the lightning that sets you free",
        "rebâtir la même tour fissurée par pur entêtement",
        "rebuilding the same cracked tower out of sheer stubbornness",
        _r(
            "En amour, une vérité éclate, et ce qui reste debout après l'orage est solide.",
            "In love, a truth bursts open, and whatever still stands after the storm is solid.",
            "Au travail, un plan s'effondre, ce qui te paraît un désastre est un déblaiement.",
            "At work, a plan collapses, what feels like a disaster is a clearing of rubble.",
            "En toi, une certitude se fissure, laisse entrer la lumière par la brèche.",
            "Within you, a certainty is cracking, let the light in through the breach.",
        ),
    ),
    Card(
        "star", "XVII", "L'Étoile", "The Star", "17_the_star.png",
        f'<g {_S}><path d="M50 12 L58 38 L86 38 L63 54 L72 82 L50 65 L28 82 L37 54 L14 38 L42 38 Z"/><path d="M30 92 Q50 84 70 92"/></g>',
        "auspicious",
        "l'espoir, la guérison, un renouveau tranquille après la tempête",
        "hope, healing, a quiet renewal after the storm",
        "attendre un miracle au lieu de tendre la main",
        "waiting for a miracle instead of reaching out a hand",
        _r(
            "En amour, une douceur revient, et ton cœur recommence à faire confiance.",
            "In love, a sweetness returns, and your heart starts trusting again.",
            "Au travail, une perspective lumineuse se dessine, garde le cap sur ta petite étoile.",
            "At work, a bright prospect is taking shape, keep your course on your little star.",
            "En toi, la guérison est déjà en route, laisse-la faire son travail sans la presser.",
            "Within you, the healing is already on its way, let it work without rushing it.",
        ),
    ),
    Card(
        "moon", "XVIII", "La Lune", "The Moon", "18_the_moon.png",
        f'<g {_S}><path d="M62 18 A30 30 0 1 0 62 82 A24 24 0 1 1 62 18 Z"/><path d="M20 92 Q30 84 40 92 Q50 100 60 92 Q70 84 80 92"/></g>',
        "warning",
        "l'illusion, les peurs nocturnes, les rêves qui brouillent la route",
        "illusion, night fears, dreams that blur the road",
        "prendre ses angoisses pour des prophéties",
        "mistaking your anxieties for prophecies",
        _r(
            "En amour, tout n'est pas ce qu'il paraît, attends la lumière du jour avant de juger.",
            "In love, not everything is what it seems, wait for daylight before you judge.",
            "Au travail, le brouillard cache les détails, relis les contrats et méfie-toi des promesses floues.",
            "At work, fog hides the details, reread the contracts and beware of vague promises.",
            "En toi, tes peurs parlent fort la nuit, mais elles ne sont pas des oracles, moi si.",
            "Within you, your fears talk loudly at night, but they are not oracles, I am.",
        ),
    ),
)

CARDS_BY_ID = {c.id: c for c in DECK}
assert len(DECK) == 14

THEMES: dict[str, dict[str, str]] = {
    "love": {"fr": "Amour et relations", "en": "Love & Relationships"},
    "work": {"fr": "Travail et argent", "en": "Work & Money"},
    "inner": {"fr": "Développement personnel et introspection", "en": "Personal Growth & Introspection"},
}


def spoken_theme(theme: str, lang: Lang) -> str:
    """Theme label as it should be read aloud ('&' is spelled out)."""
    return THEMES[theme][lang].replace(" & ", " and ")


# ============================================================================ text utilities
def normalize(text: str) -> str:
    """Lowercase, strip accents, map apostrophes, keep letters/digits/spaces only."""
    text = text.lower().replace("’", "'").replace("‘", "'")
    text = "".join(c for c in unicodedata.normalize("NFD", text) if unicodedata.category(c) != "Mn")
    text = re.sub(r"[^a-z0-9' ]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def _has_any(norm: str, phrases: tuple[str, ...] | list[str]) -> bool:
    padded = f" {norm} "
    return any(f" {p} " in padded for p in phrases)


def _count(norm: str, phrases) -> int:
    padded = f" {norm} "
    return sum(padded.count(f" {p} ") for p in phrases)


# ---------------------------------------------------------------- intents
# Word-start patterns on normalized (accent-free, lowercase) text, FR + EN. A theme scores one point
# per distinct pattern found; explicit theme names score extra so a direct choice always wins.
THEME_PATTERNS: dict[str, tuple[str, ...]] = {
    "love": (
        r"amour\w*", r"amoureu\w*", r"relation\w*", r"couple\w*", r"coeur\w*", r"sentiment\w*",
        r"femme\w*", r"mari", r"maris", r"epou\w*", r"conjoint\w*", r"copain\w*", r"copine\w*",
        r"petit ami", r"petite amie", r"compagne\w*", r"compagnon\w*", r"partenaire\w*", r"ex",
        r"rupture\w*", r"separ\w*", r"divorc\w*", r"mariage\w*", r"marier", r"fiance\w*", r"seduc\w*",
        r"celibat\w*", r"tromp\w*", r"jaloux", r"jalousie", r"famille\w*", r"enfant\w*", r"ami", r"amie",
        r"amis", r"amies", r"amitie\w*",
        r"love\w*", r"relationship\w*", r"romance", r"romantic", r"heart\w*", r"wife", r"husband",
        r"spouse", r"partner\w*", r"girlfriend\w*", r"boyfriend\w*", r"dating", r"marriage", r"married",
        r"divorce\w*", r"breakup", r"break up", r"crush", r"family", r"kids", r"children", r"friend\w*",
    ),
    "work": (
        r"travail\w*",r"boulot\w*", r"bosse\w*", r"bosser", r"job\w*", r"carriere\w*",
        r"metier\w*", r"emploi\w*", r"chomage", r"patron\w*", r"chef", r"collegue\w*", r"entreprise\w*",
        r"bureau\w*", r"argent", r"salaire\w*", r"paie", r"financ\w*", r"dette\w*", r"credit\w*",
        r"budget\w*", r"client\w*", r"promotion\w*", r"licenci\w*", r"demission\w*", r"heures sup\w*",
        r"work\w*", r"career\w*", r"boss\w*", r"colleague\w*", r"coworker\w*", r"office", r"company",
        r"money", r"salary", r"debt\w*", r"business\w*", r"promotion", r"fired", r"overtime",
        r"deadline\w*", r"employ\w*",
    ),
    "inner": (
        r"developpement", r"personnel\w*", r"introspect\w*", r"moi meme", r"interieur\w*",
        r"spiritu\w*", r"croissance", r"confiance", r"estime", r"angoiss\w*", r"anxi\w*", r"peur\w*",
        r"doute\w*", r"epuis\w*", r"burn out", r"burnout", r"equilibre\w*", r"bonheur", r"heureu\w*",
        r"ame", r"identite", r"sens de ma vie", r"qui je suis",
        r"growth", r"personal", r"inner", r"myself", r"self\w*", r"spiritual\w*", r"soul", r"confidence",
        r"anxiety", r"anxious", r"fear\w*", r"purpose", r"meaning", r"balance", r"happiness", r"happy",
        r"exhausted", r"doubt\w*", r"who i am",
    ),
}
THEME_EXPLICIT: dict[str, tuple[str, ...]] = {
    "love": (r"amour et relations?", r"love (?:and|&) relationships?"),
    "work": (r"travail et argent", r"work (?:and|&) money"),
    "inner": (r"developpement personnel", r"introspection", r"personal growth", r"voyage interieur",
              r"journey inward"),
}
BOTH_PATTERNS = (
    r"les deux", r"tous les deux", r"un peu des deux", r"les trois", r"tout a la fois", r"both",
    r"both of them", r"a bit of both", r"all of them", r"all three",
)


def _theme_hits(text: str) -> dict[str, list[int]]:
    """Start offsets of the distinct words matching each theme (overlapping patterns count once)."""
    norm = normalize(text)
    hits: dict[str, list[int]] = {}
    for theme, pats in THEME_PATTERNS.items():
        starts = {m.start() for p in pats for m in re.finditer(rf"\b{p}\b", norm)}
        explicit = {m.start() for p in THEME_EXPLICIT[theme] for m in re.finditer(rf"\b{p}\b", norm)}
        hits[theme] = sorted(starts) + sorted(explicit) * 3  # explicit theme names weigh 4x
    return hits


def theme_scores(text: str) -> dict[str, int]:
    return {t: len(h) for t, h in _theme_hits(text).items()}


def ranked_themes(text: str) -> list[str]:
    """Themes the text touches: most words first; ties go to what the player mentioned first."""
    hits = _theme_hits(text)
    found = [t for t in hits if hits[t]]
    return sorted(found, key=lambda t: (-len(hits[t]), min(hits[t])))


def is_both(text: str) -> bool:
    norm = normalize(text)
    return any(re.search(rf"\b{p}\b", norm) for p in BOTH_PATTERNS)

# Regexes on normalized text. Plurals and near-misses matter: speech often comes back as
# "étapes suivantes", "l'étape suivante", "next steps", "go ahead"...
ADVANCE_PATTERNS = (
    r"(?:l')?etapes? suivantes?", r"(?:la |les )?(?:cartes?|lames?) suivantes?", r"suivante?s?",
    r"prochaines? (?:etapes?|cartes?|lames?)", r"continu(?:e|er|ons|ez)", r"on continue", r"passons",
    r"on passe(?: a la suite)?", r"passe(?:r)? a la suite", r"la suite", r"allez", r"vas y", r"on y va",
    r"allons y", r"c'est parti", r"avan(?:ce|cer|cons|cez)", r"on avance",
    r"next(?: steps?| cards?| one)?", r"go on", r"go ahead", r"move on", r"carry on",
    r"let'?s (?:continue|go|move on)", r"keep going", r"proceed",
)
_ADVANCE_RE = re.compile(r"\b(?:" + "|".join(ADVANCE_PATTERNS) + r")\b")
# Words that may surround an advance command without making it a real answer.
_ADVANCE_FILLER = {
    "ok", "okay", "please", "s'il", "te", "plait", "vous", "the", "a", "step", "steps", "etape", "etapes",
    "on", "lets", "let's", "yes", "oui", "bon", "alors", "et", "and", "now", "maintenant", "d'accord",
    "vas", "y", "go", "l'", "la", "les", "a", "to", "we", "can", "now", "allez", "hop", "voila", "then",
    "puis", "ensuite", "je", "veux", "want", "i", "passer", "move",
}
REPLAY_PHRASES = (
    "rejouer", "recommencer", "encore une fois", "une autre partie", "on recommence", "nouvelle partie",
    "play again", "replay", "again", "new game", "start over", "one more",
)
START_PHRASES = ("start game", "start the game", "start", "commencer", "commence", "on commence", "demarrer")

POSITION_WORDS: dict[str, tuple[str, ...]] = {
    "left": ("gauche", "left", "leftmost"),
    "center": ("centre", "center", "centre one", "middle", "milieu", "central", "centrale"),
    "right": ("droite", "right", "rightmost"),
}


def parse_theme(text: str) -> str | None:
    ranked = ranked_themes(text)
    return ranked[0] if ranked else None


def is_advance(text: str) -> bool:
    return _ADVANCE_RE.search(normalize(text)) is not None


def is_bare_advance(text: str) -> bool:
    """True when the utterance is essentially only an advance command (not a real answer)."""
    norm = normalize(text)
    if not is_advance(norm):
        return False
    rest = _ADVANCE_RE.sub(" ", norm)
    return all(w in _ADVANCE_FILLER for w in rest.split())


# ---------------------------------------------------------------- questions about the Oracle herself
_SELF_PATTERNS = (
    r"who are you", r"what are you", r"who is this", r"how do you (?:work|function|speak|talk|hear|listen|know|do (?:it|that))",
    r"where (?:does|do) your (?:voice|power|powers|gift) come from", r"where do you come from",
    r"who (?:made|created|built|trained|programmed) you", r"are you (?:an? )?(?:ai|robot|bot|real|human|machine|computer|program|chatbot|witch)",
    r"tell me about (?:yourself|you)", r"how can you (?:speak|talk|hear|see the future)", r"what powers you",
    r"qui es tu", r"t'es qui", r"tu es qui", r"qui etes vous", r"qu'es tu", r"c'est qui",
    r"comment (?:tu )?(?:fonctionnes? tu|marches? tu|parles? tu|entends? tu|fais tu)",
    r"comment tu (?:fonctionnes|marches|parles|entends|fais|vois)", r"comment ca marche",
    r"d'ou (?:vient|viennent) (?:ta|tes) (?:voix|puissance|pouvoirs?|don)", r"d'ou viens tu", r"tu viens d'ou",
    r"qui t'a (?:cree|creee|fabrique|fabriquee|construit|construite|fait|faite|entraine|entrainee|programme|programmee)",
    r"(?:es tu|tu es|t'es) (?:une? )?(?:ia|intelligence artificielle|robot|machine|ordinateur|programme|vraie|humaine|sorciere)",
    r"parle moi de toi", r"qu'est ce qui te (?:fait marcher|donne ta voix|donne tes pouvoirs)",
    r"comment tu t'appelles", r"comment t'appelles tu", r"c'est quoi ton (?:nom|prenom)", r"quel est ton nom",
    r"what(?:'s| is) your name", r"who is hilda", r"qui est hilda", r"tu viens d'ou", r"where are you from",
)
_SELF_RE = re.compile(r"\b(?:" + "|".join(_SELF_PATTERNS) + r")\b")


def is_about_oracle(text: str) -> bool:
    """The player asks who/what the Oracle is or how she works."""
    return _SELF_RE.search(normalize(text).replace("-", " ")) is not None


def is_replay(text: str) -> bool:
    return _has_any(normalize(text), REPLAY_PHRASES)


def is_start(text: str) -> bool:
    return _has_any(normalize(text), START_PHRASES)


def parse_position(text: str) -> str | None:
    """'je prends une carte à gauche' / 'take the center card' / 'draw on the right' -> position."""
    norm = re.sub(r"\b(all right|alright|that'?s right|you'?re right|right now|right away)\b", " ",
                  normalize(text))
    hits: list[tuple[int, str]] = []
    for pos, words in POSITION_WORDS.items():
        for w in words:
            hits += [(m.start(), pos) for m in re.finditer(rf"\b{re.escape(w)}\b", norm)]
    if not hits:
        return None
    return max(hits)[1]  # the last direction mentioned wins ("not left... the right one")


def parse_card_name(text: str, candidates: list[Card]) -> Card | None:
    norm = f" {normalize(text)} "
    for card in candidates:
        for name in (card.name_fr, card.name_en):
            n = normalize(name)
            core = re.sub(r"^(the|le|la|l') ?", "", n)
            if f" {n} " in norm or (len(core) > 3 and f" {core} " in norm):
                return card
    return None


# ---------------------------------------------------------------- stance
_NEGATORS = {"not", "don't", "dont", "never", "no", "ne", "pas", "jamais", "n'", "isn't", "aren't", "won't"}
_STANCE_LEXICON: dict[str, tuple[str, ...]] = {
    "hesitant": (
        "maybe", "perhaps", "i don't know", "i dont know", "not sure", "unsure", "i guess", "kind of",
        "sort of", "possibly", "hmm", "i suppose", "confused", "lost", "not ready", "i think so",
        "peut etre", "je ne sais pas", "je sais pas", "chais pas", "pas sur", "pas sure", "bof", "euh",
        "j'hesite", "je suppose", "un peu", "perdu", "perdue", "pas pret", "pas prete", "aucune idee",
        "no idea",
    ),
    "guarded": (
        "rather not", "i'd prefer not", "prefer not", "none of your business", "private", "nothing",
        "i won't", "i don't want", "i dont want", "skip", "pass", "not telling", "no comment", "nope",
        "pas envie", "je prefere pas", "je prefere ne pas", "rien", "c'est prive", "je ne veux pas",
        "je veux pas", "ca ne te regarde pas", "sans commentaire", "non",
    ),
    "bold": (
        "yes", "absolutely", "definitely", "certainly", "of course", "sure", "i will", "i'm ready",
        "ready", "let's go", "bring it", "i can", "i must", "i'm going to", "for sure", "no doubt",
        "not afraid", "oui", "absolument", "carrement", "bien sur", "evidemment", "je vais",
        "je suis pret", "je suis prete", "allons y", "je peux", "je dois", "certain", "certaine",
        "pas peur", "sans hesiter", "clairement",
    ),
    "open": (
        "i feel", "i've been", "honestly", "to be honest", "the truth is", "i realize", "i admit",
        "i miss", "i love", "my heart", "afraid", "scared", "hurt", "i wish", "lonely", "i need",
        "je ressens", "je me sens", "honnetement", "franchement", "a vrai dire", "j'avoue",
        "je realise", "me manque", "j'aime", "mon coeur", "j'ai peur", "blesse", "blessee",
        "j'aimerais", "seul", "seule", "j'ai besoin",
    ),
}


def classify_stance(text: str) -> str:
    """Rule-based lexical + negation stance parser -> bold | hesitant | guarded | open."""
    norm = normalize(text)
    scores = {k: 0.0 for k in _STANCE_LEXICON}
    masked = f" {norm} "
    # Longest phrases first; mask each hit so "je ne sais pas" doesn't also count as negated bits.
    phrases = sorted(((p, k) for k, ps in _STANCE_LEXICON.items() for p in ps), key=lambda x: -len(x[0]))
    for phrase, kind in phrases:
        needle = f" {phrase} "
        while needle in masked:
            idx = masked.find(needle)
            before = masked[:idx].split()[-3:]
            negated = any(w in _NEGATORS for w in before) and kind in ("bold", "open")
            if negated:
                scores["hesitant" if kind == "bold" else "guarded"] += 1
            else:
                scores[kind] += 1
            masked = masked[:idx] + " " + "#" * len(phrase) + " " + masked[idx + len(needle):]
    words = norm.split()
    if len(words) >= 14:
        scores["open"] += 1
    if len(words) <= 2 and not any(scores.values()):
        return "guarded"
    best = max(scores.values())
    if best == 0:
        return "open"
    for kind in ("guarded", "hesitant", "bold", "open"):  # tie-break order
        if scores[kind] == best:
            return kind
    return "open"


# ---------------------------------------------------------------- phrase echo
_STOP_EN = set(
    "a an the and or but so to of in on at for with my your his her their our me you i it is am are "
    "was were be been being that this these those there here just really very well like um uh hmm "
    "oh yeah okay ok do does did have has had would could should will can about from into than then "
    "because if when what which who maybe perhaps think guess some any all more most much".split()
)
_STOP_FR = set(
    "le la les un une des de du d' l' et ou mais donc or ni car a au aux en dans sur pour par avec "
    "mon ma mes ton ta tes son sa ses notre votre leur je j' tu il elle on nous vous ils elles me m' "
    "te t' se s' ce c' ca cela ceci qui que qu' quoi est suis es sont etre ai as a avons ont avoir "
    "ne n' pas plus tres bien euh ben bah bon alors voila genre enfin peut etre comme si quand tout "
    "tous toute toutes y".split()
)
_POSSESSIVES = {"my", "ma", "mon", "mes", "your", "ton", "ta", "tes", "our", "notre", "nos"}
_CUES_EN = (
    r"i (?:really )?want to", r"i'?m going to", r"i'?m gonna", r"i will", r"i'?ll", r"i'?d like to", r"i need to", r"i'?m trying to", r"i hope to",
    r"i wish i could", r"i'?m afraid of", r"i'?m scared of", r"i fear", r"i'?m feeling", r"i feel",
    r"i keep", r"i miss", r"i'?ve been", r"thinking about", r"worried about", r"i'?m struggling to",
    r"i struggle (?:to|with)", r"it'?s hard (?:for me )?to", r"i can'?t", r"about", r"i'?m",
)
_CUES_FR = (
    r"je (?:veux|voudrais)", r"je vais", r"je compte", r"j'ai envie de", r"je souhaite", r"j'aimerais", r"il faut que je", r"j'ai besoin de", r"j'ai peur de",
    r"j'ai peur que", r"je me sens", r"je ressens", r"je pense (?:a|à)", r"je reve de", r"je rêve de",
    r"(?:ça|ca) me manque", r"je n'arrive pas (?:a|à)", r"j'ai (?:du )?mal (?:a|à)",
    r"j'ai de plus en plus de mal (?:a|à)", r"je suis", r"parler de", r"de",
)
_BREAKS = re.compile(
    r"[,.;:!?…]|\.\.\.|\b(?:but|because|and then|so that|since|when|while|so much|mais|parce que|puisque|"
    r"alors que|et puis|donc|depuis|quand|pendant que|tellement|tant)\b", re.I
)
_FILLERS = re.compile(
    r"\b(?:um+|uh+|hmm+|euh+|ben|bah|like|you know|genre|tu vois|peut-être|peut-etre|peut être|maybe|perhaps|"
    r"je (?:ne )?sais pas|i don'?t know|i guess|honestly|franchement|honnêtement|"
    r"(?:i'?m |i am )?not sure|je (?:ne )?suis pas s[uû]re?|pas s[uû]re?)\b[,]?\s*", re.I)


def extract_echo(text: str, lang: Lang) -> str | None:
    """Pick a salient short phrase from what the player actually said (kept in their wording)."""
    clean = _FILLERS.sub("", text.replace("’", "'")).strip()
    clean = re.sub(r"\s+", " ", clean)
    if not clean or is_bare_advance(clean):
        return None
    lowered = clean.lower()
    stop = _STOP_FR | _STOP_EN
    cues = (_CUES_FR + _CUES_EN) if lang == "fr" else (_CUES_EN + _CUES_FR)
    for cue in cues:
        m = re.search(rf"(?:^|\b){cue}\s+(.+)", lowered)
        if not m:
            continue
        tail = _BREAKS.split(clean[m.start(1):], maxsplit=1)[0].strip()
        words = tail.split()[:7]
        while words and normalize(words[-1]) in stop:
            words.pop()
        if words and any(normalize(w) not in stop for w in words):
            return " ".join(words).strip(" '\"«»")
    # Fallback: the densest 2-4 word window of content words.
    words = [w for w in re.split(r"\s+", _BREAKS.sub(" | ", clean)) if w]
    best, best_score = None, 0.0
    for size in (4, 3, 2, 1):
        for i in range(len(words) - size + 1):
            win = words[i:i + size]
            lead_ok = normalize(win[0]) not in stop or (size > 1 and normalize(win[0]) in _POSSESSIVES)
            if "|" in win or not lead_ok or normalize(win[-1]) in stop:
                continue
            content = [w for w in win if normalize(w) not in stop]
            score = len(content) + sum(len(w) for w in content) / 20
            if score > best_score:
                best, best_score = " ".join(win), score
    return best.strip(" '\"«»") if best else None


# ============================================================================ effects
@dataclass
class Say:
    text: str
    mood: Mood
    final: bool = False


@dataclass
class Note:
    text: str


@dataclass
class Shuffle:
    fan_size: int


@dataclass
class Drawn:
    slot: int
    fan_index: int
    card: Card


@dataclass
class PlayerSaid:
    text: str
    source: Literal["voice", "text"]
    stance: Stance | None


@dataclass
@dataclass
class GameOver:
    summary: str = ""  # written, forward-looking recap for the end-of-seance parchment
    theme_label: str = ""


@dataclass
class ReplayRequested:
    pass


Effect = Say | Note | Shuffle | Drawn | PlayerSaid | GameOver | ReplayRequested


# ============================================================================ Oracle lines
def _t(lang: Lang, fr: str, en: str) -> str:
    return fr if lang == "fr" else en


STEP_LABEL = {
    2: {"fr": "Première lame : ce qui est là", "en": "First card: what is here"},
    3: {"fr": "Deuxième lame : ce qui grouille dessous", "en": "Second card: what crawls beneath"},
    4: {"fr": "Troisième lame : le point de bascule", "en": "Third card: the turning point"},
}

QUESTIONS: dict[int, dict[str, dict[str, str]]] = {
    2: {
        "love": {"fr": "Dis-moi, {name} : qui hante tes pensées ?",
                 "en": "Tell me, {name}: who haunts your thoughts?"},
        "work": {"fr": "Qu'est-ce qui te pèse le plus au travail, {name} ?",
                 "en": "What weighs on you most at work, {name}?"},
        "inner": {"fr": "Quelle part de toi réclame de l'attention, {name} ?",
                  "en": "Which part of you is begging for attention, {name}?"},
    },
    3: {
        "love": {"fr": "Sous la surface, {name} : qu'est-ce qui te fait peur dans cette histoire ?",
                 "en": "Beneath it all, {name}: what scares you in this story?"},
        "work": {"fr": "Et si l'argent n'était pas un problème, {name}, que ferais-tu ?",
                 "en": "And if money were no object, {name}, what would you do?"},
        "inner": {"fr": "Sous la surface, {name} : quelle habitude refuses-tu de lâcher ?",
                  "en": "Beneath it all, {name}: which habit won't you let go of?"},
    },
    4: {
        "love": {"fr": "Dernière question, pour sceller : quel premier pas vas-tu faire ?",
                 "en": "Last question, to seal it: what first step will you take?"},
        "work": {"fr": "Dernière question, pour sceller : quelle décision repousses-tu depuis trop longtemps ?",
                 "en": "Last question, to seal it: which decision have you dodged too long?"},
        "inner": {"fr": "Dernière question, pour sceller : que voudrais-tu te dire dans un an ?",
                  "en": "Last question, to seal it: what would you tell yourself a year from now?"},
    },
}

# Quick replies offered as chips under each question: one per stance (bold, open, hesitant,
# guarded), written to answer *that* question, so a click still gives a meaningful echo.
SUGGESTIONS: dict[int, dict[str, dict[str, tuple[str, ...]]]] = {
    2: {
        "love": {
            "fr": ("Ma moitié. Je vais me battre pour notre couple.", "Honnêtement, je pense à mon ex tous les soirs.",
                   "Peut-être quelqu'un de nouveau… je ne sais pas.", "Je préfère ne pas le dire."),
            "en": ("My partner. I will fight for our love.", "Honestly, I keep thinking about my ex.",
                   "Maybe someone new… I'm not sure.", "I'd rather not say."),
        },
        "work": {
            "fr": ("Je vais décrocher cette promotion.", "Franchement, je me sens invisible au travail.",
                   "Peut-être l'argent… je ne sais pas.", "Rien qui mérite d'être dit."),
            "en": ("I will get that promotion.", "Honestly, I feel invisible at work.",
                   "Maybe the money… I don't know.", "Nothing worth telling."),
        },
        "inner": {
            "fr": ("Mon ambition. Je vais écrire ce livre.", "Franchement, mon corps : je suis à bout de forces.",
                   "Peut-être ma confiance… je ne sais pas.", "Je préfère ne pas le dire."),
            "en": ("My ambition. I will write that book.", "Honestly, my body: I feel exhausted.",
                   "Maybe my confidence… I'm not sure.", "I'd rather not say."),
        },
    },
    3: {
        "love": {
            "fr": ("Je n'ai pas peur. Je vais affronter la vérité.", "J'ai peur de me retrouver sans personne.",
                   "Peut-être de me perdre… je ne sais pas.", "Je préfère ne pas creuser là."),
            "en": ("I'm not afraid. I will face the truth.", "I'm afraid of ending up alone.",
                   "Maybe losing myself… I don't know.", "I'd rather not dig there."),
        },
        "work": {
            "fr": ("Sans hésiter, je vais créer ma propre boîte.", "Franchement, j'aimerais ouvrir mon propre atelier.",
                   "Peut-être voyager… je ne sais pas.", "Ça, c'est privé."),
            "en": ("Definitely: I will start my own business.", "Honestly, I'd like to open my own workshop.",
                   "Maybe travel… I'm not sure.", "That's private."),
        },
        "inner": {
            "fr": ("Je vais arrêter de douter de moi.", "Franchement, traîner sur mon téléphone la nuit.",
                   "Peut-être la procrastination… je suppose.", "Je préfère ne pas l'avouer."),
            "en": ("I'm ready to stop doubting myself.", "Honestly, scrolling on my phone all night.",
                   "Maybe procrastinating… I guess.", "I'd rather not admit it."),
        },
    },
    4: {
        "love": {
            "fr": ("Je vais enfin dire ce que je ressens.", "Franchement, j'ai besoin d'écouter davantage.",
                   "Peut-être l'appeler… je ne sais pas.", "Sans commentaire."),
            "en": ("I will finally say what I feel.", "Honestly, I need to listen to them more.",
                   "Maybe call them… I'm not sure.", "No comment."),
        },
        "work": {
            "fr": ("Je vais demander une augmentation.", "Franchement, quitter un poste qui me vide.",
                   "Peut-être changer d'équipe… je ne sais pas.", "Sans commentaire."),
            "en": ("I'm going to ask for a raise.", "Honestly, leaving a job that drains me.",
                   "Maybe changing teams… I don't know.", "No comment."),
        },
        "inner": {
            "fr": ("Je vais me dire bravo d'avoir osé, évidemment.", "J'aimerais me dire que j'ai pris soin de moi.",
                   "Peut-être que ça en valait la peine… je l'espère.", "Je préfère ne pas le dire."),
            "en": ("Absolutely: I will be proud I dared.", "Honestly: be gentler with yourself.",
                   "Maybe that it was worth it… I hope.", "I'd prefer not to say."),
        },
    },
}

STANCE_REACTIONS: dict[str, dict[str, str]] = {
    "bold": {"fr": "Du cran. Des bottes, pas des chaussons.", "en": "Nerve. Boots, not slippers."},
    "hesitant": {"fr": "Tu traînes sur le seuil. Le doute aussi se lit.", "en": "Dithering on the threshold. Doubt reads too."},
    "guarded": {"fr": "Tu caches ton jeu. Les cartes ont vu quand même.", "en": "Cards to your chest. They saw anyway."},
    "open": {"fr": "Ton cœur, à nu sur ma table. Je le manierai doucement.", "en": "Your heart, bare on my table. I'll handle it gently."},
}

# Spoken lore: how she works, told as sorcery. Never names the tech (SPEC Section 5).
LORE = {
    "voice": {
        "fr": "Moi, c'est Hilda. Ma voix n'est pas en conserve, mon chou : je la brasse en direct dans un humble "
              "grimoire, quelques syllabes à la fois.",
        "en": "I'm Hilda. My voice isn't canned, darling: I brew it live in a humble grimoire, a few syllables at a "
              "time.",
    },
    "delay": {
        "fr": "Mon oreille de spectre attrape ton souffle un battement en avance ; ma plume suit une demi-mesure derrière.",
        "en": "My spectral ear catches your breath a beat early; my quill trails half a beat behind.",
    },
    "pause": {
        "fr": "Je ne guillotine pas une phrase au premier silence. J'attends que le fantôme ait fini.",
        "en": "I don't guillotine a sentence at the first silence. I wait for the ghost to finish.",
    },
    "bargein": {
        "fr": "Ooh, la langue affûtée ! Clac, la mâchoire se ferme.",
        "en": "Ooh, sharp tongue! Snap goes the jaw.",
    },
    "tuning": {
        "fr": "Cette boule n'a pas appris le rythme en une nuit. Des centaines de séances y sont passées.",
        "en": "This ball didn't learn its timing overnight. Hundreds of séances went into it.",
    },
}

# Oracle Notes (parchment): the same mechanisms, explained plainly but in her magical vocabulary
# (user direction: tech nouns become grimoires, runes, spells...). The "?" drawer keeps the real tech.
NOTES = {
    "welcome": {
        "fr": "Ma voix n'est pas enregistrée à l'avance : elle est fabriquée en direct dans un grimoire chargé "
              "d'énergie tout ordinaire, par petits morceaux, si bien que je commence à parler avant que la phrase "
              "entière soit prête.",
        "en": "My voice isn't pre-recorded: it is generated live on an ordinary energy-charged grimoire, in small "
              "pieces, so I can start speaking before the whole sentence is ready.",
    },
    "shuffle": {
        "fr": "Le mélange est un tour de scène, mais le sort tire vraiment l'ordre des lames au hasard pour cette "
              "séance. Rien n'avance tant que tu ne l'as pas décidé : c'est toi qui passes à l'étape suivante.",
        "en": "The shuffle is stagecraft, but the spell really does draw the card order at random for this séance. "
              "Nothing moves on until you decide: you choose when to go to the next step.",
    },
    "delay": {
        "fr": "Mon oreille enchantée note tes mots pendant que tu parles, avec une demi-seconde de retard voulue : "
              "entendre un soupçon de la suite m'aide à choisir chaque mot plus sûrement.",
        "en": "My enchanted ear writes down your words while you are still speaking, with a deliberate half-second "
              "lag: hearing a sliver of what comes next helps me choose each word more surely.",
    },
    "pause": {
        "fr": "Je ne coupe pas la parole au premier silence : je devine si ta pensée est achevée d'après ce que tu "
              "dis, pas seulement d'après le temps qui passe.",
        "en": "I don't cut in at the first silence: I divine whether your thought is finished from what you are "
              "saying, not just from how long it has been quiet.",
    },
    "bargein": {
        "fr": "Quand tu m'interromps, je me tais aussitôt : les syllabes déjà en route sont jetées au feu et le "
              "sort de ma voix est rompu, pour que nos voix ne se chevauchent jamais.",
        "en": "When you interrupt me, I fall silent at once: the syllables already on their way are thrown in the "
              "fire and my voice spell is broken, so our voices never overlap.",
    },
    "tuning": {
        "fr": "Écouter et parler aussi naturellement demande des nuits de répétitions : le rythme, les silences et "
              "les interruptions ont été accordés au fil de nombreuses séances d'essai.",
        "en": "Listening and speaking this naturally takes nights of rehearsal: timing, silences and interruptions "
              "were tuned over many trial séances.",
    },
    "final": {
        "fr": "Cette lecture suit un rituel fixe : tes trois lames, ton thème et les mots que tu as prononcés. "
              "Aucun démon bavard ne l'a écrite à ma place.",
        "en": "This reading follows a fixed ritual: your three cards, your theme, and the words you actually said. "
              "No chattering demon wrote it for me.",
    },
    "self": {
        "fr": "La vraie histoire de mon laboratoire secret est rangée dans le tiroir « ? », en haut à gauche.",
        "en": "The true story of my secret laboratory is tucked in the « ? » drawer, top left.",
    },
}

# What she says when asked who she is / how she works: cryptic, funny, and accurate (an open
# research lab in Paris; full-duplex listening and speaking; a codec that turns voice into 12.5
# compact codes per second; live speech translation; small streaming voices). No tech names.
SELF_LINES = (
    {
        "fr": "Moi ? Hilda. Née en Lorraine, dans une forêt de sorcières qu'aucune carte n'ose dessiner. Ma voix, "
              "elle, vient de Paris : un laboratoire d'arcanes secret, des savants fous qui offrent leurs sortilèges à "
              "quiconque les demande. Ils m'ont appris à écouter et parler dans le même souffle, à presser une voix "
              "en runes minuscules, douze et demie par seconde. D'où la voix de l'avenir.",
        "en": "Me? Hilda. Born in Lorraine, in a witches' forest no map dares to draw. My voice, though, comes from "
              "Paris: a secret arcane laboratory, mad scholars who hand their spells to anyone who asks. They taught "
              "me to listen and speak in the same breath, to press a voice into tiny runes, twelve and a half a "
              "second. Hence the voice of the future.",
    },
    {
        "fr": "Hilda, pour te servir. Ma forêt lorraine m'a donné le flair ; un labo d'alchimie caché à Paris, plein "
              "de savants fous qui refusent de garder leurs secrets, m'a donné le reste. Une oreille qui entend "
              "pendant que tu parles encore, une gorge qui parle avant que la phrase soit finie. Assez menue pour "
              "tenir dans un humble grimoire. Ne le répète à personne.",
        "en": "Hilda, at your service. My Lorraine forest gave me the nose; a hidden alchemy lab in Paris, crawling "
              "with mad scientists who refuse to keep secrets, gave me the rest. An ear that hears while you're "
              "still talking, a throat that speaks before the sentence is done. Small enough to live in a humble "
              "grimoire. Tell no one.",
    },
    {
        "fr": "Dans ma forêt, en Lorraine, on lit l'avenir dans les champignons, et on n'en revient pas toujours. Les "
              "sorciers de Paris, eux, font parler une langue dans une autre, en direct, sans attendre la fin de la "
              "phrase. Moi, je lis ton avenir. Chacun son vice.",
        "en": "In my forest, in Lorraine, we read the future in mushrooms, and not everyone comes back. The Paris "
              "sorcerers make one tongue speak another, live, without waiting for the sentence to end. Me, I read "
              "your future. Everyone has a vice.",
    },
)

# Opening lines: one is drawn per séance (never the same twice in a row).
WELCOMES = (
    ("Tiens, tiens. {name}. Ferme la porte, le courant d'air réveille les morts.",
     "Well, well. {name}. Shut the door, the draft wakes the dead."),
    ("Ah, du sang frais. Assieds-toi, {name}, la chaise ne fait que grincer.",
     "Ah, fresh blood. Sit, {name}. The chair only creaks."),
    ("{name}. Les bougies m'avaient dit que tu viendrais. Elles mentent, d'habitude.",
     "{name}. The candles said you'd come. They usually lie."),
    ("Gare aux toiles d'araignée, {name}. Elles mordent.",
     "Mind the cobwebs, {name}. They bite."),
    ("Encore une âme égarée. Bienvenue dans mon salon, {name}.",
     "Another lost soul. Welcome to my parlor, {name}."),
    ("Essuie tes pieds, {name}. On vient de laver le sang.",
     "Wipe your feet, {name}. We just mopped up the blood."),
)
# How the seance works, told a different way each time: three cards, a question between each, a glimpse ahead.
RITUALS = (
    ("Moi, c'est Hilda. Voici le marché : tu tires trois lames, une à la fois. Entre chacune, je te pose une question, "
     "et tu réponds franchement. Au bout, je soulève un coin du rideau sur ton avenir.",
     "I'm Hilda. Here's the deal: you draw three cards, one at a time. Between each, I ask you a question, and you "
     "answer honestly. At the end, I lift a corner of the curtain on your future."),
    ("Moi, c'est Hilda. Trois cartes, trois questions, et un aperçu de ce qui t'attend. Tu tires, je demande, tu "
     "réponds. Simple. Enfin, presque.",
     "I'm Hilda. Three cards, three questions, and a peek at what's coming for you. You draw, I ask, you answer. "
     "Simple. Mostly."),
    ("Moi, c'est Hilda. Ce soir, tu vas tirer trois lames dans l'éventail. Après chacune, une question, rien qu'une. "
     "Et quand la troisième tombe, ton avenir montre le bout de son nez.",
     "I'm Hilda. Tonight you'll draw three cards from the fan. After each one, a question, just one. And when the "
     "third falls, your future shows its face."),
    ("Moi, c'est Hilda. Les règles de la maison : trois tirages, et entre chaque tirage je fouille un peu avec mes "
     "questions. À la fin, tu repars avec un aperçu de ton avenir. Et avec ton âme, promis.",
     "I'm Hilda. House rules: three draws, and between each one I poke around with my questions. At the end, you "
     "leave with a glimpse of your future. And with your soul, I promise."),
    ("Moi, c'est Hilda. On va faire ça proprement : une carte, une question ; une carte, une question ; une carte, "
     "une question. Puis je te dis ce que l'avenir te réserve.",
     "I'm Hilda. We'll do this properly: a card, a question; a card, a question; a card, a question. Then I tell "
     "you what the future holds."),
)
_last_ritual: list[int] = [-1]

WELCOME_ASKS = (
    ("Alors, qu'est-ce qui te ronge : {themes} ?", "So, what gnaws at you: {themes}?"),
    ("Choisis ton poison : {themes}.", "Pick your poison: {themes}."),
    ("Qu'est-ce qui t'amène si bas : {themes} ?", "What drags you down here: {themes}?"),
)
_last_welcome: list[int] = [-1]


def _stance_note(lang: Lang, stance: str, text: str, echo: str | None) -> str:
    label = {
        "bold": ("assuré", "bold"), "hesitant": ("hésitant", "hesitant"),
        "guarded": ("réservé", "guarded"), "open": ("ouvert", "open"),
    }[stance]
    if lang == "fr":
        s = f"J'ai lu ta réponse comme « {label[0]} » d'après les mots que tu as choisis"
        return s + (f", et j'en ai retenu « {echo} »." if echo else ".")
    s = f"I read your answer as '{label[1]}' from the words you chose"
    return s + (f", and I kept the phrase '{echo}'." if echo else ".")


# ============================================================================ consultation state
@dataclass
class Consultation:
    player_name: str
    lang: Lang = "en"
    speaking_mode: Literal["open", "closed"] = "open"
    seed: int | None = None

    step: int = 1
    awaiting: str = "theme"
    theme: Theme | None = None
    fan: list[str] = field(default_factory=list)
    slots: list[Card | None] = field(default_factory=lambda: [None, None, None])
    answers: list[str | None] = field(default_factory=lambda: [None, None, None])
    echoes: list[str | None] = field(default_factory=lambda: [None, None, None])
    stances: list[str | None] = field(default_factory=lambda: [None, None, None])
    secondary_theme: Theme | None = None  # a second concern kept "in the shadow of each card"
    theme_options: list[str] = field(default_factory=list)  # branches offered for a mixed concern
    concern: str | None = None  # the player's own words about why they came
    _nudges: int = 0
    _self_told: int = 0
    _draw_stray: int = 0  # off-topic turns while she waits for a card
    _concern_acked: bool = False
    _barge_pending: bool = False
    _lore_used: set[str] = field(default_factory=set)
    _rng: random.Random = field(init=False)

    def __post_init__(self) -> None:
        self.player_name = re.sub(r"[^\w '\-À-ÿ]", "", self.player_name).strip()[:40] or "Stranger"
        self._rng = random.Random(self.seed)
        self.fan = [c.id for c in DECK]

    # ------------------------------------------------------------------ helpers
    def t(self, fr: str, en: str) -> str:
        return _t(self.lang, fr, en)

    @property
    def progress(self) -> int:
        return sum(1 for s in self.slots if s is not None)

    def _lore(self, key: str) -> str:
        if key in self._lore_used:
            return ""
        self._lore_used.add(key)
        return LORE[key][self.lang]

    def _note(self, key: str) -> Note:
        return Note(NOTES[key][self.lang])

    def _take_barge_prefix(self, effects: list[Effect]) -> str:
        if not self._barge_pending:
            return ""
        self._barge_pending = False
        if "bargein" not in self._lore_used:
            effects.append(self._note("bargein"))
        return self._lore("bargein") or self.t("Soit. À toi.", "Fine. Your turn.")

    @staticmethod
    def _join(*parts: str) -> str:
        return " ".join(p.strip() for p in parts if p and p.strip())

    def current_card(self) -> Card | None:
        idx = self.step - 2
        return self.slots[idx] if 0 <= idx < 3 else None

    def fan_cards(self) -> list[Card]:
        return [CARDS_BY_ID[i] for i in self.fan]

    # ------------------------------------------------------------------ public events
    def start(self) -> list[Effect]:
        self.step, self.awaiting = 1, "theme"
        name = self.player_name
        a, b, c = (spoken_theme(t, self.lang) for t in ("love", "work", "inner"))
        themes = self.t(f"{a}, {b}, ou {c}", f"{a}, {b}, or {c}")
        choices = [i for i in range(len(WELCOMES)) if i != _last_welcome[0]]
        idx = self._rng.choice(choices)
        _last_welcome[0] = idx
        hello = self.t(*WELCOMES[idx]).format(name=name)
        r_idx = self._rng.choice([i for i in range(len(RITUALS)) if i != _last_ritual[0]])
        _last_ritual[0] = r_idx
        ritual = self.t(*RITUALS[r_idx])
        ask = self.t(*self._rng.choice(WELCOME_ASKS)).format(themes=themes)
        # The spoken welcome explains the seance; how her voice works stays in the parchment note.
        text = self._join(hello, ritual, ask)
        return [Say(text, "arcane"), self._note("welcome")]

    def choose_theme(self, theme: str, secondary: str | None = None) -> list[Effect]:
        if self.step != 1 or theme not in THEMES:
            return self._nudge()
        if secondary is None and self.theme_options and theme in self.theme_options:
            secondary = next((o for o in self.theme_options if o != theme), None)  # keep the other branch
        elif secondary is None and self.theme_options and theme not in self.theme_options:
            secondary = self.theme_options[0]  # e.g. inner journey chosen to balance love + work
        effects: list[Effect] = []
        prefix = self._take_barge_prefix(effects)
        self.theme = theme  # type: ignore[assignment]
        self.secondary_theme = secondary if secondary != theme else None  # type: ignore[assignment]
        self.theme_options = []
        self.fan = [c.id for c in DECK]
        self._rng.shuffle(self.fan)
        self.awaiting = "advance"
        label = spoken_theme(theme, self.lang)
        quip = {
            "love": self.t("Le cœur. Il bat plus fort, ici-bas.", "The heart. It beats louder down here."),
            "work": self.t("Le labeur et l'oseille. Même les morts paient un loyer.", "Toil and coin. Even the dead pay rent."),
            "inner": self.t("Le voyage intérieur. Le couloir le plus noir de la maison.",
                            "The journey inward. Darkest corridor in the house."),
        }[theme]
        opener = ""
        if self.concern and not self._concern_acked:
            opener = self.t(f"« {self.concern} »… je t'entends.", f"'{self.concern}'… I hear you.")
        shadow = ""
        if self.secondary_theme:
            sec = spoken_theme(self.secondary_theme, self.lang)
            shadow = self.t(f"{sec} restera tapi dans l'ombre de chaque lame.",
                            f"{sec} stays lurking in the shadow of every card.")
        text = self._join(
            prefix, opener,
            self.t(f"{label} ! {quip} {shadow} Écoute-les chuchoter pendant que je mélange. "
                   f"Dis « étape suivante » quand tu veux.",
                   f"{label}! {quip} {shadow} Hear them whisper as I shuffle. Say next step when you're ready."),
        )
        mood = "romantic" if theme == "love" else "arcane"
        text = re.sub(r"\s{2,}", " ", text)
        self._concern_acked = bool(self.concern)
        effects[:0] = [Shuffle(len(self.fan))]
        effects += [Say(text, mood), self._note("shuffle")]
        return effects

    def advance(self) -> list[Effect]:
        if self.awaiting not in ("advance", "answer"):
            return self._nudge()
        effects: list[Effect] = []
        prefix = self._take_barge_prefix(effects)
        if self.awaiting == "answer":
            effects.append(Note(self.t(
                "Tu as préféré passer sans répondre : c'est ton droit, je m'en souviendrai dans la conclusion.",
                "You chose to move on without answering: your right, and I'll remember it in the conclusion.")))
        if self.step == 4:
            return effects + self._final(prefix)
        self.step += 1
        self.awaiting = "draw"
        label = STEP_LABEL[self.step][self.lang]
        extra, note = "", None
        if self.step == 2:
            extra, note = self._lore("delay"), "delay"
        elif self.step == 4:
            extra, note = self._lore("tuning"), "tuning"
        text = self._join(
            prefix, f"{label}.", extra,
            self.t("Choisis dans l'éventail : gauche, centre ou droite.", "Pick from the fan: left, center or right."),
        )
        effects.append(Say(text, "arcane"))
        if note:
            effects.append(self._note(note))
        return effects

    def pick(self, fan_index: int | None = None, position: str | None = None,
             card_id: str | None = None) -> list[Effect]:
        if self.awaiting != "draw" or not self.fan:
            return self._nudge()
        if card_id is not None and card_id in self.fan:
            fan_index = self.fan.index(card_id)
        elif position is not None:
            fan_index = {"left": 0, "center": len(self.fan) // 2, "right": len(self.fan) - 1}[position]
        if fan_index is None or not 0 <= fan_index < len(self.fan):
            return self._nudge()
        effects: list[Effect] = []
        prefix = self._take_barge_prefix(effects)
        card = CARDS_BY_ID[self.fan.pop(fan_index)]
        self._draw_stray = 0
        slot = self.step - 2
        self.slots[slot] = card
        self.awaiting = "answer"
        effects.append(Drawn(slot, fan_index, card))
        effects.append(Say(self._join(prefix, self._reveal(slot, card)), card.reading_mood))
        effects.append(Note(self._card_note(card)))
        return effects

    def player_input(self, text: str, source: Literal["voice", "text"] = "text",
                     ended_by_pause: bool = False) -> list[Effect]:
        """Route a typed / chip / transcribed utterance according to what the Oracle awaits."""
        text = text.strip()
        if not text:
            return []
        if self.awaiting == "replay":
            if is_replay(text) or is_start(text):
                return [PlayerSaid(text, source, None), ReplayRequested()]
            return [PlayerSaid(text, source, None)]
        if self.awaiting == "none":
            return [PlayerSaid(text, source, None)] + self._final_farewell()
        if self.awaiting in ("theme", "answer", "advance") and is_about_oracle(text):
            return [PlayerSaid(text, source, None)] + self._about_self()
        if self.awaiting == "theme":
            return [PlayerSaid(text, source, None)] + self._route_theme(text)
        if self.awaiting == "draw":
            said = [PlayerSaid(text, source, None)]
            card = parse_card_name(text, self.fan_cards())
            if card:
                return said + self.pick(card_id=card.id)
            pos = parse_position(text)
            if pos:
                return said + self.pick(position=pos)
            # Anything else while a card is waiting to be drawn tries her patience.
            self._draw_stray += 1
            if self._draw_stray > 3:
                return said + self._lose_temper()
            return said + (self._about_self() if is_about_oracle(text) else self._nudge())
        if self.awaiting == "answer":
            if is_bare_advance(text):
                return [PlayerSaid(text, source, None)] + self.advance()
            return self._answer(text, source, ended_by_pause)
        if self.awaiting == "advance":
            if is_advance(text):
                return [PlayerSaid(text, source, None)] + self.advance()
            if self.step == 1:
                ranked = ranked_themes(text)
                if ranked and ranked[0] != self.theme:
                    sec = ranked[1] if len(ranked) > 1 else None
                    return [PlayerSaid(text, source, None)] + self.choose_theme(ranked[0], sec)
            return [PlayerSaid(text, source, classify_stance(text))] + self._nudge()
        return [PlayerSaid(text, source, None)]

    def barge_in(self) -> None:
        """The player cut the Oracle off: her next line opens with the snap-jaw quip."""
        self._barge_pending = True

    def set_lang(self, lang: Lang) -> None:
        self.lang = lang

    # ------------------------------------------------------------------ theme dialogue
    _BRANCH = {
        "love": ("l'amour, pour ce que ta relation réclame", "love, for what your bond is asking"),
        "work": ("le travail et l'argent, pour ce qui dévore ton temps", "work and money, for what eats your time"),
        "inner": ("le voyage intérieur, pour ce dont toi, tu as besoin", "the journey inward, for what you need"),
    }
    _KNOT = {
        frozenset({"love", "work"}): ("le cœur et le gagne-pain se disputent la même chandelle",
                                      "heart and livelihood fight over one candle"),
        frozenset({"love", "inner"}): ("le cœur et l'âme tirent sur le même fil",
                                       "heart and soul tug the same thread"),
        frozenset({"work", "inner"}): ("le labeur et l'âme se disputent la même chandelle",
                                       "toil and soul fight over one candle"),
    }

    def _route_theme(self, text: str) -> list[Effect]:
        """Theme step: accept the player's real concern, detect mixed concerns, offer branches."""
        if self.theme_options and is_both(text):
            return self.choose_theme(self.theme_options[0], self.theme_options[1])
        ranked = ranked_themes(text)
        echo = extract_echo(text, self.lang)
        substantive = len([w for w in normalize(text).split() if w not in _STOP_FR | _STOP_EN]) >= 3
        if echo and substantive:
            self.concern = echo
        if not ranked:
            return self._theme_unclear(echo if substantive else None)
        if self.theme_options:  # answering the branch question: pick, keep the other branch
            return self.choose_theme(ranked[0])
        scores = theme_scores(text)
        if len(ranked) == 1 or scores[ranked[0]] >= 2 * scores[ranked[1]] + 1:
            sec = ranked[1] if len(ranked) > 1 else None
            return self.choose_theme(ranked[0], sec)
        return self._offer_branches(ranked[:2])

    def _offer_branches(self, candidates: list[str]) -> list[Effect]:
        effects: list[Effect] = []
        prefix = self._take_barge_prefix(effects)
        self.theme_options = list(candidates)
        order = list(candidates) + [t for t in ("love", "work", "inner") if t not in candidates]
        i = 0 if self.lang == "fr" else 1
        knot = self._KNOT.get(frozenset(candidates[:2]), ("tout s'emmêle", "everything is tangled"))[i]
        b1, b2, b3 = (self._BRANCH[t][i] for t in order)
        n = self.player_name
        heard = (self.t(f"« {self.concern} »… ", f"'{self.concern}'… ")
                 if self.concern and not self._concern_acked else "")
        self._concern_acked = bool(self.concern)
        text = self.t(
            f"{heard}Un nœud bien serré, {n} : {knot}. Trois bouts à tirer. {b1.capitalize()} ; {b2} ; ou {b3}. "
            f"Lequel d'abord ? Ou dis « les deux ».",
            f"{heard}A tight knot, {n}: {knot}. Three ends to pull. {b1.capitalize()}; {b2}; or {b3}. "
            f"Which first? Or say both.",
        )
        effects.append(Say(text, "arcane"))
        effects.append(Note(self.t(
            "Ta réponse touchait plusieurs thèmes à la fois : plutôt que d'en choisir un à ta place, je te "
            "propose les pistes possibles. Celle que tu ne choisis pas restera présente dans chaque lecture.",
            "Your answer touched several themes at once: rather than pick one for you, I offer the possible "
            "paths. The one you don't choose stays present in every reading.")))
        return effects

    def _theme_unclear(self, echo: str | None) -> list[Effect]:
        effects: list[Effect] = []
        prefix = self._take_barge_prefix(effects)
        self._nudges += 1
        n = self.player_name
        if echo:
            line = self.t(
                f"« {echo} »… je t'entends. Quelle porte : l'amour, le travail et l'argent, ou le voyage intérieur ?",
                f"'{echo}'… I hear you. Which door: love, work and money, or the journey inward?")
        else:
            variants = [
                (f"Choisis une porte, {n} : l'amour, le travail et l'argent, ou le voyage intérieur.",
                 f"Pick a door, {n}: love, work and money, or the journey inward."),
                (f"Dis-moi ce qui te ronge, {n}. Avec tes mots.", f"Tell me what's eating you, {n}. Your own words."),
                ("Le cœur, la bourse ou l'âme ? Ou touche un thème.", "Heart, purse or soul? Or tap a theme."),
            ]
            line = self.t(*variants[(self._nudges - 1) % len(variants)])
        return effects + [Say(self._join(prefix, line), "arcane")]

    def _about_self(self) -> list[Effect]:
        """Who/what is she? A cryptic, accurate legend, then back to where the séance was."""
        effects: list[Effect] = []
        prefix = self._take_barge_prefix(effects)
        line = SELF_LINES[self._self_told % len(SELF_LINES)][self.lang]
        self._self_told += 1
        back = {
            "theme": self.t("Assez parlé de moi. L'amour, le travail et l'argent, ou le voyage intérieur ?",
                            "Enough about me. Love, work and money, or the journey inward?"),
            "draw": self.t("Assez parlé de moi. Une carte : gauche, centre ou droite ?",
                           "Enough about me. A card: left, center or right?"),
            "advance": self.t("Assez parlé de moi. Dis « étape suivante » quand tu veux.",
                              "Enough about me. Say next step when you're ready."),
        }.get(self.awaiting)
        if self.awaiting == "answer" and self.theme:
            q = QUESTIONS[self.step][self.theme][self.lang].format(name=self.player_name)
            back = self.t(f"Assez parlé de moi. {q}", f"Enough about me. {q}")
        if self._self_told == 1:
            effects.append(self._note("self"))
        return [Say(self._join(prefix, line, back or ""), "arcane")] + effects

    def _lose_temper(self) -> list[Effect]:
        """More than three dodges at the draw: Hilda snaps. Once loudly, then curtly."""
        effects: list[Effect] = []
        prefix = self._take_barge_prefix(effects)
        n = self.player_name
        if self._draw_stray == 4:
            line = self.t(
                f"Bon, ça suffit, {n} ! Je n'ai pas que ça à faire. Il y a toute une file de clients derrière le "
                f"rideau qui attendent leur tour, et certains sont morts d'ennui. Arrête de jouer au plus malin et "
                f"tire une carte : gauche, centre ou droite. Maintenant.",
                f"That's enough, {n}! I haven't got all night. There's a whole queue of clients behind the curtain "
                f"waiting their turn, and some of them have already died of boredom. Stop playing the smart one and "
                f"draw a card: left, center or right. Now.")
        else:
            line = self.t("Une. Carte. Gauche, centre ou droite. Les clients attendent.",
                          "One. Card. Left, center or right. The clients are waiting.")
        return effects + [Say(self._join(prefix, line), "warning")]

    def suggestions(self) -> list[str]:
        """Quick replies that fit the question the Oracle just asked (empty outside the answer step)."""
        if self.awaiting != "answer" or self.theme is None or self.step not in SUGGESTIONS:
            return []
        return list(SUGGESTIONS[self.step][self.theme][self.lang])

    # ------------------------------------------------------------------ internals
    def _nudge(self) -> list[Effect]:
        if self.awaiting == "theme":
            return self._theme_unclear(None)
        effects: list[Effect] = []
        prefix = self._take_barge_prefix(effects)
        n = self.player_name
        line = {
            "theme": self.t(f"Choisis une porte, {n} : l'amour, le travail et l'argent, ou le voyage intérieur.",
                            f"Pick a door, {n}: love, work and money, or the journey inward."),
            "draw": self.t("La carte d'abord. Gauche, centre ou droite ?", "The card first. Left, center or right?"),
            "answer": self.t("Réponds-moi. Ou dis « suivant ».", "Answer me. Or say next."),
            "advance": self.t(f"Mm. Dis « étape suivante », {n}.", f"Mm. Say next step, {n}."),
        }.get(self.awaiting, self.t("Patience, mon chou.", "Patience, sweetheart."))
        return effects + [Say(self._join(prefix, line), "arcane")]

    def _reveal(self, slot: int, card: Card) -> str:
        assert self.theme is not None
        name, num = card.name(self.lang), card.numeral
        reading = card.reading(self.theme, self.lang)
        if self.secondary_theme:
            shadow = card.reading(self.secondary_theme, self.lang)
            reading = self._join(reading, self.t("Et dans l'ombre, ", "And in the shadow, ")
                                 + shadow[0].lower() + shadow[1:])
        question = QUESTIONS[slot + 2][self.theme][self.lang].format(name=self.player_name)
        if slot == 0:
            return self._join(self.t(f"{name}, arcane {num}.", f"{name}, arcanum {num}."), reading, question)
        prev = self.slots[slot - 1]
        assert prev is not None
        pname = prev.name(self.lang)
        if slot == 1:
            if prev.reading_mood == card.reading_mood:
                link = self.t(f"Cette lame s'appuie sur {pname} : même cantique.", f"It leans on {pname}: same hymn.")
            else:
                link = self.t(f"Cette lame montre les dents à {pname}. Mauvais sang.", f"It bares its teeth at {pname}. Bad blood.")
            echo = self.echoes[0]
            memory = (self.t(f"Tu as dit « {echo} ». Ça remue, là-dessous.", f"You said '{echo}'. Something stirs.")
                      if echo else self.t("Tu as peu parlé. Les cartes parlent pour deux.",
                                          "You said little. The cards talk for two."))
            return self._join(self.t(f"{name}, arcane {num}.", f"{name}, arcanum {num}."), link, memory, reading, question)
        first = self.slots[0]
        assert first is not None
        hinge = self.t(
            f"{name}, arcane {num}. La charnière. Après {first.name(self.lang)} et {pname} : {card.core(self.lang)}.",
            f"{name}, arcanum {num}. The hinge. After {first.name(self.lang)} and {pname}: {card.core(self.lang)}.",
        )
        return self._join(hinge, reading, question)

    def _card_note(self, card: Card) -> str:
        mood_fr = {"auspicious": "favorable (or et lumière)", "romantic": "sentimentale (rose et blanc)",
                   "warning": "d'avertissement (pourpre et écarlate)", "arcane": "contemplative (émeraude et ambre)"}
        mood_en = {"auspicious": "auspicious (gold and light)", "romantic": "romantic (rose and white)",
                   "warning": "a warning (deep purple and scarlet)", "arcane": "contemplative (emerald and amber)"}
        return self.t(
            f"{card.name_fr} signifie {card.core_meaning_fr} ; son revers, c'est {card.shadow_aspect_fr}. "
            f"La boule de cristal prend une teinte {mood_fr[card.reading_mood]}.",
            f"{card.name_en} means {card.core_meaning_en}; its shadow side is {card.shadow_aspect_en}. "
            f"The crystal ball turns {mood_en[card.reading_mood]}.",
        )

    def _answer(self, text: str, source: Literal["voice", "text"], ended_by_pause: bool) -> list[Effect]:
        slot = self.step - 2
        card = self.slots[slot]
        assert card is not None
        stance = classify_stance(text)
        echo = None if stance == "guarded" else extract_echo(text, self.lang)
        self.answers[slot], self.echoes[slot], self.stances[slot] = text, echo, stance
        effects: list[Effect] = [PlayerSaid(text, source, stance)]  # type: ignore[arg-type]
        prefix = self._take_barge_prefix(effects)
        n, cname = self.player_name, card.name(self.lang)
        if echo:
            echo_line = self.t(f"« {echo} »… {cname} répond : {card.core(self.lang)}.",
                               f"'{echo}'… {cname} answers: {card.core(self.lang)}.")
        else:
            echo_line = self.t(f"Noté, {n}. {cname} acquiesce.", f"Noted, {n}. {cname} nods.")
        warn = self.t(f"Gare à son revers : {card.shadow(self.lang)}.", f"Beware its flip side: {card.shadow(self.lang)}.")
        pause_lore = ""
        if source == "voice" and "pause" not in self._lore_used:
            pause_lore = self._lore("pause")
            effects.append(self._note("pause"))
        if self.step == 4:
            hint = self.t("Le tirage est scellé. Dis « étape suivante » pour le verdict.",
                          "The spread is sealed. Say next step for the verdict.")
        else:
            hint = self.t("Dis « étape suivante » quand tu veux.", "Say next step when you're ready.")
        self.awaiting = "advance"
        text_out = self._join(prefix, echo_line, STANCE_REACTIONS[stance][self.lang], warn, pause_lore, hint)
        effects.append(Say(text_out, card.reading_mood))
        effects.append(Note(_stance_note(self.lang, stance, text, echo)))
        return effects

    @staticmethod
    def _dominant(values: list[str | None], default: str) -> str:
        """Most frequent value; ties go to the most recent one (the turning point / last answer)."""
        vals = [v for v in values if v]
        if not vals:
            return default
        top = max(vals.count(v) for v in vals)
        return next(v for v in reversed(vals) if vals.count(v) == top)

    def _final(self, prefix: str = "") -> list[Effect]:
        assert self.theme is not None and all(self.slots)
        self.step, self.awaiting = 5, "none"
        c1, c2, c3 = (c for c in self.slots if c is not None)
        L, n = self.lang, self.player_name
        theme = spoken_theme(self.theme, L)
        if self.secondary_theme:
            theme = self.t(f"{theme}, sans oublier {spoken_theme(self.secondary_theme, L)}",
                           f"{theme}, not forgetting {spoken_theme(self.secondary_theme, L)}")
        concern = (self.t(f"Tu as posé ce poids sur ma table : « {self.concern} ».",
                          f"You came to my table carrying this: '{self.concern}'.") if self.concern else "")
        mood =self._dominant([c.reading_mood for c in (c1, c2, c3)], c3.reading_mood)
        stance = self._dominant(self.stances, "open")

        def said(i: int) -> str:
            e = self.echoes[i]
            if not e:
                return self.t("Là, tu as gardé le silence.", "There, you kept your silence.")
            return self.t(f"Tu as dit « {e} ».", f"You said '{e}'.")

        synth = {
            "auspicious": self.t("Les présages penchent vers la lumière, et c'est rare dans ce salon.",
                                 "The omens lean toward the light, and that is rare in this parlor."),
            "romantic": self.t("Tout ce tirage bat comme un cœur, doux et un peu affolé.",
                               "This whole spread beats like a heart, tender and a little frantic."),
            "warning": self.t("Les cartes grincent des dents : un orage, mais un orage qui nettoie.",
                              "The cards grind their teeth: a storm, but a storm that cleans."),
            "arcane": self.t("Le tirage est une énigme, et tu en tiens déjà la clé.",
                             "The spread is a riddle, and you already hold the key."),
        }[mood]
        attitude = {
            "bold": self.t("Tu as répondu avec aplomb, alors avance, mais regarde où tu poses les pieds.",
                           "You answered with nerve, so stride on, but watch where you step."),
            "hesitant": self.t("Tu as beaucoup hésité : ce n'est pas une faiblesse, c'est le signe que le choix compte.",
                               "You hesitated a great deal: not a weakness, a sign that the choice matters."),
            "guarded": self.t("Tu t'es protégé tout du long : entrouvre la porte, juste un peu, et vois qui entre.",
                              "You guarded yourself the whole way: crack the door, just a little, and see who comes in."),
            "open": self.t("Tu t'es livré sans détour, et c'est ce qui rend ce tirage si clair.",
                           "You opened up without flinching, and that is what makes this spread so clear."),
        }[stance]
        text = self._join(
            prefix,
            self.t(f"Les bougies vacillent, {n}. Voici ton tirage pour {theme}.",
                   f"The candles gutter, {n}. Here is your spread for {theme}."),
            concern,
            self.t(f"D'abord {c1.name(L)}, ce qui est présent : {c1.core(L)}. {said(0)}",
                   f"First, {c1.name(L)}, what is present: {c1.core(L)}. {said(0)}"),
            self.t(f"Puis {c2.name(L)}, ce qui bouge en dessous : {c2.core(L)}. {said(1)}",
                   f"Then {c2.name(L)}, moving beneath: {c2.core(L)}. {said(1)}"),
            self.t(f"Et au point de bascule, {c3.name(L)} : {c3.core(L)}. {said(2)}",
                   f"And at the turning point, {c3.name(L)}: {c3.core(L)}. {said(2)}"),
            synth, attitude,
            self.t(f"Mon verdict : laisse {c3.name(L)} être ta charnière. Et prends garde à ceci : {c3.shadow(L)}.",
                   f"My verdict: let {c3.name(L)} be your hinge. And beware this: {c3.shadow(L)}."),
            self.t(f"Et maintenant, file dans le brouillard. Attention à l'escalier, il mord. Adieu, {n}.",
                   f"Now off you go, back into the fog. Mind the stairs, they bite. Farewell, {n}."),
        )
        self.awaiting = "replay"
        summary = self._summary(c1, c2, c3, mood, stance)
        return [Say(text, mood, final=True), self._note("final"), GameOver(summary, theme)]

    def _summary(self, c1: Card, c2: Card, c3: Card, mood: str, stance: str) -> str:
        """The parchment recap: what the three cards said, then a look ahead. Written, never spoken."""
        L, n = self.lang, self.player_name
        ahead = {
            "auspicious": self.t("Dans les semaines qui viennent, la lumière est de ton côté : ose demander ce que tu veux.",
                                 "In the weeks ahead, the light is on your side: dare to ask for what you want."),
            "romantic": self.t("Dans les semaines qui viennent, ton cœur mènera la danse : suis-le, mais garde l'œil ouvert.",
                               "In the weeks ahead, your heart leads the dance: follow it, but keep one eye open."),
            "warning": self.t("Dans les semaines qui viennent, un orage passe : laisse-le nettoyer au lieu de le combattre.",
                              "In the weeks ahead, a storm passes through: let it wash things clean instead of fighting it."),
            "arcane": self.t("Dans les semaines qui viennent, la réponse viendra par un détail : un mot, une rencontre, un signe.",
                             "In the weeks ahead, the answer comes through a detail: a word, a meeting, a sign."),
        }[mood]
        way = {
            "bold": self.t("Garde cet aplomb, mais regarde où tu poses les pieds.", "Keep that nerve, but watch your step."),
            "hesitant": self.t("Ton hésitation dit que le choix compte : prends le temps, pas l'éternité.",
                               "Your hesitation says the choice matters: take your time, not forever."),
            "guarded": self.t("Entrouvre la porte, juste un peu : quelqu'un attend de l'autre côté.",
                              "Crack the door open, just a little: someone is waiting on the other side."),
            "open": self.t("Tu t'es livré sans détour : cette franchise sera ta meilleure boussole.",
                           "You opened up without flinching: that honesty will be your best compass."),
        }[stance]
        promise = self.echoes[2] if len(self.echoes) > 2 else None
        vow = self.t(f"Tu as dit « {promise} » : tiens parole.", f"You said '{promise}': keep your word.") if promise else ""
        return self._join(
            self.t(f"{n}, ta séance — {spoken_theme(self.theme or 'inner', L)}.",
                   f"{n}, your séance — {spoken_theme(self.theme or 'inner', L)}."),
            self.t(f"{c1.name(L)} a montré ce qui est là : {c1.core(L)}.", f"{c1.name(L)} showed what is here: {c1.core(L)}."),
            self.t(f"{c2.name(L)} a révélé ce qui remue dessous : {c2.core(L)}.",
                   f"{c2.name(L)} revealed what stirs beneath: {c2.core(L)}."),
            self.t(f"{c3.name(L)} marque ton point de bascule : {c3.core(L)}.",
                   f"{c3.name(L)} marks your turning point: {c3.core(L)}."),
            ahead, way, vow,
            self.t(f"Laisse {c3.name(L)} guider ton prochain pas, et prends garde à ceci : {c3.shadow(L)}.",
                   f"Let {c3.name(L)} guide your next step, and beware this: {c3.shadow(L)}."),
        )

    def _final_farewell(self) -> list[Effect]:
        self.awaiting = "replay"
        text = self.t(f"Le rideau est tombé, {self.player_name}. Reviens quand les bougies auront repoussé.",
                      f"The curtain has fallen, {self.player_name}. Come back when the candles grow back.")
        return [Say(text, "arcane", final=True), GameOver()]

    # ------------------------------------------------------------------ snapshot
    def snapshot(self) -> dict:
        return {
            "step": self.step,
            "awaiting": self.awaiting,
            "theme": self.theme,
            "secondary_theme": self.secondary_theme,
            "theme_options": list(self.theme_options),
            "suggestions": self.suggestions(),
            "lang": self.lang,
            "speaking_mode": self.speaking_mode,
            "player_name": self.player_name,
            "progress": self.progress,
            "fan_size": len(self.fan),
            "slots": list(self.slots),
        }
