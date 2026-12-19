"""Pydantic schemas and input normalization helpers."""

import re
from datetime import datetime
from typing import Any, List, Literal, Optional
from urllib.parse import urlparse

from pydantic import BaseModel, Field, field_validator

HANDLE_PATTERN = re.compile(r"^[a-z0-9._]{1,30}$")
SHORTCODE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{5,40}$")
REEL_URL_PATTERN = re.compile(
    r"instagram\.com/(?:[A-Za-z0-9._]+/)?(?:reel|reels|p)/([A-Za-z0-9_-]+)"
)


def normalize_handle(raw: str) -> str:
    """Clean an Instagram username or profile URL into a lowercase handle.

    Raises:
        ValueError: If the resulting handle is not a valid Instagram username.
    """
    value = raw.strip()
    if value.startswith("http://") or value.startswith("https://") or "instagram.com/" in value:
        parsed = urlparse(value if "://" in value else f"https://{value}")
        parts = [p for p in parsed.path.split("/") if p]
        if not parts:
            raise ValueError(f"cannot extract Instagram handle from URL {raw!r}")
        value = parts[0]

    value = value.lstrip("@").strip().lower()
    if not HANDLE_PATTERN.match(value):
        raise ValueError(
            f"invalid Instagram handle {raw!r}: expected 1-30 chars of [a-z0-9._]"
        )
    return value


def extract_shortcode(url_or_code: str) -> str:
    """Extract an Instagram reel shortcode from a URL or validate a raw shortcode.

    Raises:
        ValueError: If no valid shortcode can be extracted.
    """
    raw = url_or_code.strip()
    match = REEL_URL_PATTERN.search(raw)
    if match:
        code = match.group(1)
    elif SHORTCODE_PATTERN.match(raw) and "/" not in raw:
        code = raw
    else:
        raise ValueError(f"cannot extract Instagram reel shortcode from {url_or_code!r}")

    if not SHORTCODE_PATTERN.match(code):
        raise ValueError(f"invalid Instagram shortcode {code!r}")
    return code


def canonical_reel_url(shortcode: str) -> str:
    """Return canonical Instagram reel URL for a shortcode."""
    return f"https://www.instagram.com/reel/{shortcode}/"


class ReelMetadata(BaseModel):
    """Validated metadata returned by Apify for one Instagram reel."""

    shortcode: str
    url: str
    handle: str
    views: int = Field(..., ge=0, description="videoPlayCount (never videoViewCount)")
    likes: Optional[int] = None
    comments: Optional[int] = None
    duration_seconds: Optional[float] = None
    posted_at: str = ""
    caption: str = ""
    video_url: Optional[str] = None
    audio_url: Optional[str] = None

    @field_validator("handle")
    @classmethod
    def _clean_handle(cls, value: str) -> str:
        return normalize_handle(value)


class ScoredReel(BaseModel):
    """A reel enriched with its creator's baseline and outlier ratio."""

    reel: ReelMetadata
    age_days: Optional[float] = None
    creator_median_views: Optional[float] = None
    outlier_ratio: Optional[float] = None
    eligible: bool = False
    creator_low_sample: bool = False


class TranscriptSegment(BaseModel):
    """One timed speech segment from Whisper."""

    start: float
    end: float
    text: str
    no_speech_prob: Optional[float] = None
    avg_logprob: Optional[float] = None


class Transcript(BaseModel):
    """Validated Whisper transcript for one reel."""

    model: str
    language: Optional[str] = None
    audio_duration_seconds: Optional[float] = None
    text: str
    segments: List[TranscriptSegment] = Field(default_factory=list)


class CreatorRecord(BaseModel):
    """Row representation for `ig_creators`."""

    handle: str
    followers: Optional[int] = None
    median_views: Optional[float] = None
    last_scraped_at: Optional[datetime] = None


class ReelRecord(BaseModel):
    """Row representation for `ig_reels`."""

    shortcode: str
    creator_handle: str
    url: str
    posted_at: Optional[str] = None
    views: int = Field(..., ge=0)
    likes: Optional[int] = None
    comments: Optional[int] = None
    duration_seconds: Optional[float] = None
    outlier_ratio: Optional[float] = None
    caption: str = ""
    script: Optional[str] = None
    transcript_segments: List[TranscriptSegment] = Field(default_factory=list)
    transcript_language: Optional[str] = None
    dropbox_path: Optional[str] = None
    status: Literal["ingested", "failed"] = "ingested"
    error_message: Optional[str] = None
    ingested_at: Optional[datetime] = None


class IngestReelResult(BaseModel):
    """Result of ingesting one reel."""

    shortcode: str
    status: Literal["ingested", "skipped", "failed"]
    dropbox_path: Optional[str] = None
    reel: Optional[ReelRecord] = None
    error: Optional[str] = None


class IngestCreatorResult(BaseModel):
    """Summary of ingesting top outlier reels for a creator."""

    handle: str
    followers: Optional[int] = None
    median_views: Optional[float] = None
    scanned_count: int = 0
    selected_count: int = 0
    ingested: List[IngestReelResult] = Field(default_factory=list)
    skipped: List[IngestReelResult] = Field(default_factory=list)
    failed: List[IngestReelResult] = Field(default_factory=list)


class NotionReferenceRow(BaseModel):
    """One row read from the Notion `Instagram Reference` database."""

    page_id: str
    title: str = ""
    link: Optional[str] = None
    creator: Optional[str] = None
    category: Optional[str] = None
    summary: str = ""


class NotionSyncResult(BaseModel):
    """Summary of syncing reels and/or creators from Notion."""

    database_id: str
    mode: Literal["reels", "creators", "both"]
    category: Optional[str] = None
    scanned_rows: int = 0
    reels_ingested: List[IngestReelResult] = Field(default_factory=list)
    reels_skipped: List[IngestReelResult] = Field(default_factory=list)
    reels_failed: List[IngestReelResult] = Field(default_factory=list)
    creators: List[IngestCreatorResult] = Field(default_factory=list)
    creator_errors: List[str] = Field(default_factory=list)
    skipped_rows: List[str] = Field(default_factory=list)


class JobRecord(BaseModel):
    """Row representation for `ig_ingest_jobs`."""

    id: str
    job_type: Literal["reel", "creator", "notion"]
    target: str
    status: Literal["queued", "running", "completed", "failed"]
    result: Optional[Any] = None
    error: Optional[str] = None
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


# ---------------------------------------------------------------------------
# 3-layer visual, editing-pattern, and topic classification schemas
# ---------------------------------------------------------------------------

VisualFormat = Literal[
    "talking_head",
    "voiceover_broll",
    "talking_head_with_broll",
    "green_screen",
    "screen_recording",
    "walkthrough_vlog",
    "text_on_broll",
    "interview_or_clip",
]

AudioFormat = Literal[
    "direct_to_camera",
    "voiceover",
    "music_text_only",
    "dialogue",
    "mixed",
]

EditingPattern = Literal[
    "cutaway_cards",
    "screenshot_receipts",
    "broll_inserts",
    "jump_cuts",
    "zoom_punch_ins",
    "split_screen",
    "picture_in_picture",
    "motion_graphics",
    "props_or_whiteboard",
    "multi_angle",
    "archival_or_movie_clips",
    "text_callouts",
    "screen_overlays",
]

CaptionStyle = Literal[
    "word_by_word_pop",
    "phrase_captions",
    "minimal_clean",
    "editorial_headline_cards",
    "kinetic_typography",
    "none",
]

VisualSetting = Literal[
    "desk_studio",
    "standing_mic",
    "walking_outdoor",
    "car",
    "cafe_or_venue",
    "broll_only",
    "screen_only",
    "other",
]

PrimaryPillar = Literal[
    "ai",
    "business_audit",
    "app_audit",
    "growth_in_the_wild",
    "personal",
    "data",
    "other",
]

ReferenceTier = Literal["gold", "silver", "archive"]

VALID_VISUAL_FORMATS: tuple[str, ...] = (
    "talking_head",
    "voiceover_broll",
    "talking_head_with_broll",
    "green_screen",
    "screen_recording",
    "walkthrough_vlog",
    "text_on_broll",
    "interview_or_clip",
)

VALID_AUDIO_FORMATS: tuple[str, ...] = (
    "direct_to_camera",
    "voiceover",
    "music_text_only",
    "dialogue",
    "mixed",
)

VALID_EDITING_PATTERNS: tuple[str, ...] = (
    "cutaway_cards",
    "screenshot_receipts",
    "broll_inserts",
    "jump_cuts",
    "zoom_punch_ins",
    "split_screen",
    "picture_in_picture",
    "motion_graphics",
    "props_or_whiteboard",
    "multi_angle",
    "archival_or_movie_clips",
    "text_callouts",
    "screen_overlays",
)

VALID_CAPTION_STYLES: tuple[str, ...] = (
    "word_by_word_pop",
    "phrase_captions",
    "minimal_clean",
    "editorial_headline_cards",
    "kinetic_typography",
    "none",
)

VALID_SETTINGS: tuple[str, ...] = (
    "desk_studio",
    "standing_mic",
    "walking_outdoor",
    "car",
    "cafe_or_venue",
    "broll_only",
    "screen_only",
    "other",
)

VALID_PRIMARY_PILLARS: tuple[str, ...] = (
    "ai",
    "business_audit",
    "app_audit",
    "growth_in_the_wild",
    "personal",
    "data",
    "other",
)

VALID_REFERENCE_TIERS: tuple[str, ...] = ("gold", "silver", "archive")


def _normalize_topic_tag(raw: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "_", raw.strip().lower()).strip("_")
    return cleaned[:40]


def _normalize_editing_patterns(values: List[str]) -> List[str]:
    allowed = set(VALID_EDITING_PATTERNS)
    out: List[str] = []
    for item in values or []:
        key = str(item).strip().lower().replace("-", "_").replace(" ", "_")
        if key in allowed and key not in out:
            out.append(key)
    return out


def _normalize_topic_tags(values: List[str], max_items: int = 8) -> List[str]:
    out: List[str] = []
    for item in values or []:
        norm = _normalize_topic_tag(str(item))
        if norm and norm not in out:
            out.append(norm)
        if len(out) >= max_items:
            break
    return out


class VideoTelemetry(BaseModel):
    """Deterministic pacing metrics extracted with ffprobe/ffmpeg."""

    duration_seconds: float = Field(..., ge=0.0)
    shot_count: int = Field(..., ge=1)
    avg_shot_seconds: float = Field(..., ge=0.0)
    cuts_per_minute: float = Field(..., ge=0.0)


class VisionClassificationOutput(BaseModel):
    """Structured output returned by the vision + text LLM classifier."""

    visual_format: VisualFormat
    audio_format: AudioFormat
    editing_patterns: List[str] = Field(default_factory=list)
    caption_style: CaptionStyle = "none"
    setting: VisualSetting = "other"
    editing_notes: str = ""
    primary_pillar: PrimaryPillar = "other"
    topic_tags: List[str] = Field(default_factory=list)
    topic_summary: str = ""

    @field_validator("editing_patterns", mode="before")
    @classmethod
    def _clean_editing_patterns(cls, value: Any) -> List[str]:
        if not isinstance(value, list):
            return []
        return _normalize_editing_patterns([str(v) for v in value])

    @field_validator("topic_tags", mode="before")
    @classmethod
    def _clean_topic_tags(cls, value: Any) -> List[str]:
        if not isinstance(value, list):
            return []
        return _normalize_topic_tags([str(v) for v in value], max_items=8)


class ReelVisualTagsRecord(BaseModel):
    """Row representation for `ig_reel_visual_tags`."""

    shortcode: str
    visual_format: VisualFormat
    audio_format: AudioFormat
    editing_patterns: List[str] = Field(default_factory=list)
    caption_style: CaptionStyle = "none"
    setting: VisualSetting = "other"
    avg_shot_seconds: Optional[float] = None
    cuts_per_minute: Optional[float] = None
    shot_count: Optional[int] = None
    editing_notes: str = ""
    primary_pillar: PrimaryPillar = "other"
    topic_tags: List[str] = Field(default_factory=list)
    topic_summary: str = ""
    reference_tier: Optional[ReferenceTier] = None
    user_notes: str = ""
    classification_source: Literal["vision_auto", "manual"] = "vision_auto"
    model_used: Optional[str] = None
    classified_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    @field_validator("editing_patterns", mode="before")
    @classmethod
    def _clean_editing_patterns(cls, value: Any) -> List[str]:
        if not isinstance(value, list):
            return []
        return _normalize_editing_patterns([str(v) for v in value])

    @field_validator("topic_tags", mode="before")
    @classmethod
    def _clean_topic_tags(cls, value: Any) -> List[str]:
        if not isinstance(value, list):
            return []
        return _normalize_topic_tags([str(v) for v in value], max_items=8)


class ReferenceReelRecord(BaseModel):
    """Row representation for the `ig_reference_library` view."""

    shortcode: str
    creator_handle: str
    url: str
    posted_at: Optional[str] = None
    views: int = Field(..., ge=0)
    likes: Optional[int] = None
    comments: Optional[int] = None
    duration_seconds: Optional[float] = None
    outlier_ratio: Optional[float] = None
    caption: str = ""
    script: Optional[str] = None
    dropbox_path: Optional[str] = None
    ingested_at: Optional[datetime] = None

    visual_format: Optional[str] = None
    audio_format: Optional[str] = None
    editing_patterns: List[str] = Field(default_factory=list)
    caption_style: Optional[str] = None
    setting: Optional[str] = None
    avg_shot_seconds: Optional[float] = None
    cuts_per_minute: Optional[float] = None
    shot_count: Optional[int] = None
    editing_notes: str = ""

    primary_pillar: Optional[str] = None
    secondary_pillar: Optional[str] = None
    topic_tags: List[str] = Field(default_factory=list)
    topic_summary: str = ""
    hook_move: Optional[str] = None
    hook_formula: Optional[str] = None
    hook_text: Optional[str] = None
    narrative_shape: Optional[str] = None
    thesis: Optional[str] = None

    reference_tier: Optional[str] = None
    user_notes: str = ""
    classification_source: Optional[str] = None
    classified_at: Optional[datetime] = None

    @field_validator("editing_patterns", "topic_tags", mode="before")
    @classmethod
    def _none_to_list(cls, value: Any) -> List[str]:
        return list(value) if isinstance(value, list) else []

    @field_validator("editing_notes", "topic_summary", "user_notes", "caption", mode="before")
    @classmethod
    def _none_to_str(cls, value: Any) -> str:
        return "" if value is None else str(value)


class ClassifyReelOutcome(BaseModel):
    """Per-reel outcome from visual + topic classification."""

    shortcode: str
    creator_handle: str = ""
    status: Literal["classified", "skipped", "failed"]
    tags: Optional[ReelVisualTagsRecord] = None
    error: Optional[str] = None


class ClassifyBatchResult(BaseModel):
    """Summary of classifying a batch of reels."""

    requested: int
    classified_count: int = 0
    skipped_count: int = 0
    failed_count: int = 0
    classified: List[ClassifyReelOutcome] = Field(default_factory=list)
    skipped: List[ClassifyReelOutcome] = Field(default_factory=list)
    failed: List[ClassifyReelOutcome] = Field(default_factory=list)
