"""Pydantic schemas for the /ws/game protocol.

Text frames are JSON objects with a `type` discriminator. Binary frames carry audio:

* client -> server: raw little-endian int16 PCM, 24 kHz mono (microphone, any length; the
  server re-frames it into 1920-sample / 80 ms Mimi frames).
* server -> client: 4-byte little-endian uint32 `utt_id` header + int16 PCM, 24 kHz mono
  (Oracle voice). The header lets the browser drop stale chunks after a barge-in.
"""

from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field, TypeAdapter

Lang = Literal["fr", "en"]
SpeakingMode = Literal["open", "closed"]
Theme = Literal["love", "work", "inner"]
Mood = Literal["auspicious", "romantic", "warning", "arcane"]
Stance = Literal["bold", "hesitant", "guarded", "open"]
FanPosition = Literal["left", "center", "right"]
Awaiting = Literal["setup", "theme", "advance", "draw", "answer", "none", "replay"]

SAMPLE_RATE = 24_000
MIMI_FRAME_SAMPLES = 1920  # 80 ms at 24 kHz == one 12.5 Hz Mimi frame


# --------------------------------------------------------------------------- client -> server
class SetupMsg(BaseModel):
    """Name & Language modal + Speaking Mode modal, sent once both are confirmed."""

    type: Literal["setup"] = "setup"
    player_name: str = Field(min_length=1, max_length=40)
    lang: Lang
    speaking_mode: SpeakingMode


class SettingsMsg(BaseModel):
    """Settings menu changes mid-session (language / speaking mode)."""

    type: Literal["settings"] = "settings"
    lang: Lang | None = None
    speaking_mode: SpeakingMode | None = None


class ThemeMsg(BaseModel):
    type: Literal["theme"] = "theme"
    theme: Theme


class FanPickMsg(BaseModel):
    """A click on a fan card (`fan_index`) or a directional pick (`position`)."""

    type: Literal["fan_pick"] = "fan_pick"
    fan_index: int | None = None
    position: FanPosition | None = None


class AdvanceStepMsg(BaseModel):
    type: Literal["advance_step"] = "advance_step"


class TextInputMsg(BaseModel):
    """Typed text or a quick-choice chip; parsed exactly like a spoken transcript."""

    type: Literal["text_input"] = "text_input"
    text: str = Field(min_length=1, max_length=500)


class BargeInMsg(BaseModel):
    type: Literal["barge_in"] = "barge_in"
    utt_id: int | None = None


class MicStartMsg(BaseModel):
    """Push-to-talk pressed (Closed Mic) or open-mic listening window opened."""

    type: Literal["mic_start"] = "mic_start"


class MicStopMsg(BaseModel):
    """Push-to-talk released: finalize the utterance."""

    type: Literal["mic_stop"] = "mic_stop"


class PlaybackDoneMsg(BaseModel):
    """The browser finished playing an Oracle line (ungates the microphone)."""

    type: Literal["playback_done"] = "playback_done"
    utt_id: int


class ReplayMsg(BaseModel):
    type: Literal["replay"] = "replay"
    player_name: str | None = Field(default=None, max_length=40)
    lang: Lang | None = None
    speaking_mode: SpeakingMode | None = None


class PingMsg(BaseModel):
    type: Literal["ping"] = "ping"


ClientMsg = Annotated[
    Union[
        SetupMsg,
        SettingsMsg,
        ThemeMsg,
        FanPickMsg,
        AdvanceStepMsg,
        TextInputMsg,
        BargeInMsg,
        MicStartMsg,
        MicStopMsg,
        PlaybackDoneMsg,
        ReplayMsg,
        PingMsg,
    ],
    Field(discriminator="type"),
]
client_msg_adapter: TypeAdapter[ClientMsg] = TypeAdapter(ClientMsg)


def parse_client_msg(raw: str | bytes) -> ClientMsg:
    return client_msg_adapter.validate_json(raw)


# --------------------------------------------------------------------------- server -> client
class CardView(BaseModel):
    id: str
    numeral: str
    name: str
    name_fr: str
    name_en: str
    asset_url: str | None  # None -> frontend renders the named placeholder
    svg_sigil: str
    reading_mood: Mood


class Capabilities(BaseModel):
    stt: bool
    tts: bool
    mock_audio: bool
    stt_device: str
    tts_device: str
    semantic_vad_source: str
    sample_rate: int = SAMPLE_RATE


class HelloMsg(BaseModel):
    type: Literal["hello"] = "hello"
    capabilities: Capabilities
    oracle_image: str | None
    card_back: str | None
    background: str | None = None  # full-screen table art (assets/background/)


class StateMsg(BaseModel):
    type: Literal["state"] = "state"
    step: int  # 0 = setup, 1..6 per SPEC Section 4
    awaiting: Awaiting
    theme: Theme | None
    secondary_theme: Theme | None = None  # second concern read "in the shadow" of each card
    theme_options: list[Theme] = []  # branches offered when the player's concern mixes themes
    suggestions: list[str] = []  # quick replies fitting the Oracle's current question
    lang: Lang
    speaking_mode: SpeakingMode
    player_name: str
    progress: int  # balls filled, 0..3
    fan_size: int
    slots: list[CardView | None]


class OracleSayMsg(BaseModel):
    type: Literal["oracle_say"] = "oracle_say"
    utt_id: int
    step: int
    text: str
    mood: Mood
    final: bool = False


class OracleAudioEndMsg(BaseModel):
    type: Literal["oracle_audio_end"] = "oracle_audio_end"
    utt_id: int
    interrupted: bool
    audio_seconds: float
    rtf: float | None


class OracleInterruptedMsg(BaseModel):
    type: Literal["oracle_interrupted"] = "oracle_interrupted"
    utt_id: int


class OracleNoteMsg(BaseModel):
    type: Literal["oracle_note"] = "oracle_note"
    step: int
    text: str


class ShuffleMsg(BaseModel):
    type: Literal["shuffle"] = "shuffle"
    fan_size: int


class CardDrawnMsg(BaseModel):
    type: Literal["card_drawn"] = "card_drawn"
    slot: int  # 0..2
    fan_index: int
    card: CardView


class TranscriptMsg(BaseModel):
    """Incremental (partial) or finalized player transcript from the listening ear."""

    type: Literal["transcript"] = "transcript"
    text: str
    final: bool


class PlayerSaidMsg(BaseModel):
    type: Literal["player_said"] = "player_said"
    step: int
    text: str
    source: Literal["voice", "text"]
    stance: Stance | None


class VadMsg(BaseModel):
    """Semantic end-of-turn probability (0..1) while the player speaks."""

    type: Literal["vad"] = "vad"
    p_end: float
    speaking: bool
    end_of_turn: bool


class TelemetryMsg(BaseModel):
    type: Literal["telemetry"] = "telemetry"
    mimi_frames: int
    text_tokens: int
    text_delay_s: float
    tts_rtf: float | None


class GameOverMsg(BaseModel):
    type: Literal["game_over"] = "game_over"
    utt_id: int
    summary: str = ""  # written recap with a look ahead, shown on the end-of-seance parchment
    theme_label: str = ""


class ReplayReadyMsg(BaseModel):
    """The player asked to play again by voice/text: the browser reopens the setup modals."""

    type: Literal["replay_ready"] = "replay_ready"


class ErrorMsg(BaseModel):
    type: Literal["error"] = "error"
    message: str


class PongMsg(BaseModel):
    type: Literal["pong"] = "pong"
