"""Pydantic schemas: single source of truth for styles, edit plans, QA, and jobs."""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator


class FontStyle(str, Enum):
    SANS = "sans"
    SERIF = "serif"
    SCRIPT = "script"
    HANDWRITTEN = "handwritten"
    DISPLAY = "display"
    MONO = "mono"
    OTHER = "other"


class TextPosition(str, Enum):
    TOP = "top"
    UPPER_THIRD = "upper_third"
    CENTER = "center"
    LOWER_THIRD = "lower_third"
    BOTTOM = "bottom"
    OTHER = "other"


class CaptionMode(str, Enum):
    WORD_POP = "word_pop"
    PHRASE = "phrase"
    NONE = "none"


class EmphasisStyle(str, Enum):
    NONE = "none"
    OUTLINE = "outline"
    SHADOW = "shadow"
    PILL = "pill"


class CaptionAnimation(str, Enum):
    STATIC = "static"
    POP = "pop"
    FADE = "fade"
    TYPEWRITER = "typewriter"


class TextOverlaySpec(BaseModel):
    """On-screen text description extracted from a reference shot."""

    text: str
    font_style: FontStyle = FontStyle.SANS
    font_description: str = ""
    weight: str = "bold"
    case: str = "lower"
    color_hex: str = "#FFFFFF"
    position: TextPosition = TextPosition.LOWER_THIRD
    relative_size: str = "medium"
    background: str = "outline"
    animation: str = "pop"


class CutawayCardStyleSpec(BaseModel):
    """Visual device for typographic/photo cutaway cards observed in a reference."""

    uses_cutaway_cards: bool = False
    background_hex: str = "#ACDDFB"
    title_color_hex: str = "#6B0F1A"
    title_font_family: str = "Romanesco"
    title_font_style: FontStyle = FontStyle.SCRIPT
    typical_duration_s: float = 2.0
    uses_star_doodle: bool = False
    uses_photos: bool = False
    notes: str = ""


class CaptionStyleSpec(BaseModel):
    """Dominant caption styling across a reference reel."""

    mode: CaptionMode = CaptionMode.WORD_POP
    font_family: str = "Montserrat"
    color_hex: str = "#FFFFFF"
    highlight_color_hex: str = "#FFFFFF"
    outline_color_hex: str = "#111111"
    emphasis: EmphasisStyle = EmphasisStyle.OUTLINE
    animation: CaptionAnimation = CaptionAnimation.POP
    position_y: float = Field(0.76, ge=0.1, le=0.92)
    font_size_px: int = Field(64, ge=24, le=140)
    case: Literal["upper", "lower", "title", "original"] = "lower"


class ShotAnalysis(BaseModel):
    """Vision model reading of one shot."""

    shot_type: str = "talking-head"
    subject: str = ""
    camera_motion: str = "static"
    lighting_and_grade: str = "natural"
    transition_in: str = "hard cut"
    effects: List[str] = Field(default_factory=list)
    is_cutaway_card: bool = False
    card_background_hex: Optional[str] = None
    text_overlays: List[TextOverlaySpec] = Field(default_factory=list)
    editor_notes: str = ""


class Shot(BaseModel):
    """One detected reference shot with deterministic measurements and LLM analysis."""

    index: int
    start: float
    end: float
    duration: float
    palette: List[str] = Field(default_factory=list)
    solid_bg_hex: Optional[str] = None
    frames: List[str] = Field(default_factory=list)
    analysis: Optional[ShotAnalysis] = None


class WordTimestamp(BaseModel):
    """One Whisper word with start/end seconds."""

    word: str
    start: float = Field(..., ge=0.0)
    end: float = Field(..., ge=0.0)


class AudioInfo(BaseModel):
    """Transcript and audio level diagnostics."""

    transcript: str = ""
    language: Optional[str] = None
    words: List[WordTimestamp] = Field(default_factory=list)
    mean_volume_db: Optional[float] = None
    max_volume_db: Optional[float] = None
    silent_segments: List[List[float]] = Field(default_factory=list)


class Pacing(BaseModel):
    """Summary pacing stats of a reference video."""

    shot_count: int
    avg_shot_s: float
    median_shot_s: float
    shortest_s: float
    longest_s: float
    cuts_per_minute: float


class AudioSfxProfile(BaseModel):
    """Observed or desired music + SFX profile for a reference style."""

    uses_music_bed: bool = True
    music_vibe: str = ""
    music_volume_db: float = -24.0
    sfx_density: Literal["none", "subtle", "moderate", "heavy"] = "moderate"
    sfx_triggers: List[str] = Field(default_factory=list)
    voice_pacing_notes: str = ""


SfxKind = Literal[
    "whoosh",
    "pop",
    "click",
    "shutter",
    "paper_flip",
    "bass_hit",
    "cash_register",
    "keyboard",
    "riser",
    "chime",
    "notification",
    "rewind",
]


class VideoStyleSpec(BaseModel):
    """Reusable reference style specification."""

    source: str
    duration_s: float
    resolution: str
    fps: float
    pacing: Pacing
    palette: List[str] = Field(default_factory=list)
    caption_style: CaptionStyleSpec = Field(default_factory=CaptionStyleSpec)
    cutaway_card_style: CutawayCardStyleSpec = Field(default_factory=CutawayCardStyleSpec)
    audio_sfx_profile: AudioSfxProfile = Field(default_factory=AudioSfxProfile)
    source_references: List[str] = Field(default_factory=list)
    editorial_devices: List[str] = Field(default_factory=list)
    remotion_component_gaps: List[str] = Field(default_factory=list)
    guidelines_markdown: str = ""
    shots: List[Shot] = Field(default_factory=list)
    audio: AudioInfo = Field(default_factory=AudioInfo)
    style_summary: str = ""


class StyleRecord(BaseModel):
    """Database record for a saved reference style (`ve_styles`)."""

    id: str
    name: str
    reference_dropbox_path: str
    reference_reel_shortcode: Optional[str] = None
    content_hash: str
    style_spec: VideoStyleSpec
    contact_sheet_dropbox_path: Optional[str] = None
    source_dropbox_paths: List[str] = Field(default_factory=list)
    audio_sfx_profile: Dict[str, Any] = Field(default_factory=dict)
    guidelines_markdown: str = ""
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class CutSegment(BaseModel):
    """One kept clip slice in the assembled output timeline."""

    source_index: int = Field(0, ge=0)
    start_s: float = Field(..., ge=0.0)
    end_s: float = Field(..., gt=0.0)
    zoom_scale: float = Field(1.0, ge=0.8, le=2.0)
    offset_x: float = Field(0.0, ge=-0.25, le=0.25)
    offset_y: float = Field(0.0, ge=-0.25, le=0.25)
    transition_in: Literal["hard_cut", "fade"] = "hard_cut"

    @model_validator(mode="after")
    def _validate_range(self) -> "CutSegment":
        if self.end_s <= self.start_s:
            raise ValueError(f"CutSegment end_s ({self.end_s}) must exceed start_s ({self.start_s})")
        return self

    @property
    def duration_s(self) -> float:
        return round(self.end_s - self.start_s, 4)


class CaptionWord(BaseModel):
    """One word timed against the *post-cut* output timeline."""

    word: str
    start_s: float = Field(..., ge=0.0)
    end_s: float = Field(..., ge=0.0)


class CutawayCard(BaseModel):
    """Full-screen visual cutaway card or animated UI graphic inserted over voiceover."""

    id: str
    card_type: Literal[
        "photo_card",
        "photo_fullbleed",
        "stat_card",
        "comparison_card",
        "notification_card",
        "checklist_card",
        "intro_badge_card",
        "collage_grid_card",
    ] = "photo_card"
    start_s: float = Field(..., ge=0.0)
    duration_s: float = Field(..., gt=0.2, le=10.0)
    background_hex: str = "#EBF2EF"
    title: str = ""
    subtitle: str = ""
    stat_value: str = ""
    badge_text: str = ""
    items: List[str] = Field(default_factory=list)
    title_color_hex: str = "#111827"
    title_font_family: str = "Montserrat"
    title_size_px: int = Field(68, ge=28, le=160)
    title_y: float = Field(0.20, ge=0.08, le=0.85)
    image_prompt: Optional[str] = None
    broll_dropbox_path: Optional[str] = None
    asset_filename: Optional[str] = None
    collage_dropbox_paths: List[str] = Field(default_factory=list)
    collage_filenames: List[str] = Field(default_factory=list)
    show_star_doodle: bool = False


class VideoBrollOverlay(BaseModel):
    """Muted video B-roll clip layered over talking-head footage."""

    id: str
    start_s: float = Field(..., ge=0.0)
    duration_s: float = Field(..., ge=0.4, le=12.0)
    clip_start_s: float = Field(0.0, ge=0.0)
    dropbox_path: Optional[str] = None
    video_prompt: Optional[str] = None
    asset_filename: Optional[str] = None


class SfxCue(BaseModel):
    """Timed sound effect triggered on a visual transition or card entrance."""

    kind: SfxKind
    at_s: float = Field(..., ge=0.0)
    volume: float = Field(0.32, ge=0.05, le=1.0)
    prompt: Optional[str] = None
    sfx_dropbox_path: Optional[str] = None


class TitleOverlay(BaseModel):
    """Transparent text overlay (hook title or numbered section header) over video."""

    text: str
    start_s: float = Field(..., ge=0.0)
    duration_s: float = Field(..., gt=0.2, le=15.0)
    color_hex: str = "#FFFFFF"
    font_family: str = "Montserrat"
    font_size_px: int = Field(60, ge=24, le=150)
    x: float = Field(0.5, ge=0.1, le=0.9)
    y: float = Field(0.22, ge=0.08, le=0.85)
    emphasis: EmphasisStyle = EmphasisStyle.SHADOW


class EditPlan(BaseModel):
    """Complete timeline plan passed to a RenderBackend and stored in `edit_plan.json`."""

    title: str = "Untitled Reel"
    width: int = 1080
    height: int = 1920
    fps: int = 30
    segments: List[CutSegment]
    caption_style: CaptionStyleSpec = Field(default_factory=CaptionStyleSpec)
    captions: List[CaptionWord] = Field(default_factory=list)
    cutaway_cards: List[CutawayCard] = Field(default_factory=list)
    broll_clips: List[VideoBrollOverlay] = Field(default_factory=list)
    title_overlays: List[TitleOverlay] = Field(default_factory=list)
    sfx_cues: List[SfxCue] = Field(default_factory=list)
    music_enabled: bool = True
    music_volume_db: float = -24.0
    music_dropbox_path: Optional[str] = None
    voice_polish: bool = True
    notes: str = ""

    @property
    def total_duration_s(self) -> float:
        return round(sum(seg.duration_s for seg in self.segments), 3)


class QAIssue(BaseModel):
    """Single visual QA finding on the rendered contact sheet."""

    severity: Literal["low", "medium", "high"]
    area: Literal["captions", "cutaway_cards", "title_overlays", "framing", "safe_zone", "other"]
    description: str
    suggested_fix: str = ""


class QAReport(BaseModel):
    """Visual QA evaluation of a rendered reel."""

    passed: bool
    summary: str = ""
    issues: List[QAIssue] = Field(default_factory=list)


class RenderResult(BaseModel):
    """Output produced by a RenderBackend."""

    output_mp4: str
    contact_sheet_jpg: str
    duration_s: float
    width: int
    height: int
    fps: float
    backend: Literal["remotion", "ffmpeg"]


JobStatus = Literal[
    "queued",
    "analyzing",
    "planning",
    "generating_assets",
    "rendering",
    "qa",
    "completed",
    "failed",
]


class EditJobRecord(BaseModel):
    """Database record for an edit or revision job (`ve_edit_jobs`)."""

    id: str
    style_id: Optional[str] = None
    parent_job_id: Optional[str] = None
    raw_dropbox_paths: List[str] = Field(default_factory=list)
    broll_dropbox_paths: List[str] = Field(default_factory=list)
    instructions: str = ""
    render_backend: Literal["remotion", "ffmpeg"] = "remotion"
    export_capcut_draft: bool = False
    status: JobStatus = "queued"
    stage_message: str = ""
    raw_transcript: Optional[AudioInfo] = None
    edit_plan: Optional[EditPlan] = None
    qa_report: Optional[QAReport] = None
    output_dropbox_path: Optional[str] = None
    contact_sheet_dropbox_path: Optional[str] = None
    capcut_draft_dropbox_path: Optional[str] = None
    error: Optional[str] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class DropboxFileEntry(BaseModel):
    """One file entry returned when listing a Dropbox folder."""

    name: str
    path: str
    size_bytes: int = 0
    is_dir: bool = False
    modified_at: Optional[str] = None
    extra: Dict[str, Any] = Field(default_factory=dict)
