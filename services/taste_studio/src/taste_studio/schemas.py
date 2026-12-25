"""Pydantic schemas shared across service, repository, HTTP API, MCP, and CLI."""

import re
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

ASPECT_CHOICES: tuple[str, ...] = (
    "song",
    "edit",
    "captions",
    "hook",
    "pacing",
    "framing",
    "color",
    "transition",
    "script",
    "vibe",
)

MediaType = Literal["video", "image"]
SourceType = Literal["ig_reel", "dropbox_file", "upload"]
ReviewStatus = Literal["unreviewed", "saved", "indexing", "indexed", "failed"]
IndexingStatus = Literal["pending", "indexing", "indexed", "failed"]
ExportFormat = Literal["mp4", "mp3", "jpg"]

_SAFE_SLUG_RE = re.compile(r"[^a-z0-9]+")


def normalize_aspects(values: List[str]) -> List[str]:
    """Lowercase, deduplicate, and restrict aspects to known taste labels."""
    allowed = set(ASPECT_CHOICES)
    out: List[str] = []
    for raw in values:
        clean = (raw or "").strip().lower()
        if clean in allowed and clean not in out:
            out.append(clean)
    return out


def slugify(text: str, max_len: int = 48) -> str:
    """Convert arbitrary text into a safe lowercase filename slug."""
    cleaned = _SAFE_SLUG_RE.sub("-", (text or "").lower()).strip("-")
    if not cleaned:
        return "clip"
    return cleaned[:max_len].strip("-") or "clip"


class TranscriptSegment(BaseModel):
    start: float = Field(..., ge=0.0)
    end: float = Field(..., ge=0.0)
    text: str


class VisualBreakdown(BaseModel):
    """Structured craft analysis produced by Vision LLM for one saved moment."""

    visual_summary: str = ""
    caption_style: str = ""
    framing: str = ""
    lighting_color: str = ""
    pacing_edit: str = ""
    audio_cue: str = ""
    suggested_aspects: List[str] = Field(default_factory=list)

    @field_validator("suggested_aspects", mode="before")
    @classmethod
    def _clean_aspects(cls, v: Any) -> List[str]:
        if not v:
            return []
        return normalize_aspects(list(v))


class MomentDraftInput(BaseModel):
    """One pause annotation submitted inside a video's batch Save Review call."""

    id: Optional[str] = None
    start_seconds: float = Field(..., ge=0.0)
    end_seconds: float = Field(..., ge=0.0)
    pause_seconds: float = Field(..., ge=0.0)
    pin_x: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    pin_y: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    note_text: str = ""
    voice_transcript: Optional[str] = None
    aspects: List[str] = Field(default_factory=list)
    transcript_excerpt: str = ""

    @field_validator("aspects", mode="before")
    @classmethod
    def _clean_aspects(cls, v: Any) -> List[str]:
        if not v:
            return []
        return normalize_aspects(list(v))

    @model_validator(mode="after")
    def _check_range(self) -> "MomentDraftInput":
        if self.end_seconds < self.start_seconds:
            raise ValueError("end_seconds must be >= start_seconds")
        if (self.pin_x is None) != (self.pin_y is None):
            raise ValueError("pin_x and pin_y must both be set or both be null")
        return self


class MomentRecord(BaseModel):
    id: str
    asset_id: str
    start_seconds: float
    end_seconds: float
    pause_seconds: float
    pin_x: Optional[float] = None
    pin_y: Optional[float] = None
    note_text: str = ""
    voice_transcript: Optional[str] = None
    aspects: List[str] = Field(default_factory=list)
    transcript_excerpt: str = ""
    ai_visual_breakdown: Dict[str, Any] = Field(default_factory=dict)
    keyframe_storage_path: Optional[str] = None
    strip_storage_path: Optional[str] = None
    keyframe_url: Optional[str] = None
    strip_url: Optional[str] = None
    exported_dropbox_path: Optional[str] = None
    indexing_status: IndexingStatus = "pending"
    indexing_error: Optional[str] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None


class AssetRecord(BaseModel):
    id: str
    source_type: SourceType
    ig_shortcode: Optional[str] = None
    media_type: MediaType
    title: str
    creator_handle: Optional[str] = None
    dropbox_path: str
    content_hash: Optional[str] = None
    thumbnail_storage_path: Optional[str] = None
    thumbnail_url: Optional[str] = None
    duration_seconds: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    transcript_segments: List[TranscriptSegment] = Field(default_factory=list)
    scene_cuts: List[float] = Field(default_factory=list)
    overall_note: str = ""
    review_status: ReviewStatus = "unreviewed"
    review_error: Optional[str] = None
    moment_count: int = 0
    created_at: Optional[str] = None
    updated_at: Optional[str] = None
    reviewed_at: Optional[str] = None


class AssetDetailResponse(AssetRecord):
    stream_url: str
    moments: List[MomentRecord] = Field(default_factory=list)
    ig_metadata: Optional[Dict[str, Any]] = None


class ReviewSaveRequest(BaseModel):
    """Batch commit payload executed once when the user finishes reviewing a video."""

    overall_note: str = ""
    moments: List[MomentDraftInput] = Field(default_factory=list)
    delete_moment_ids: List[str] = Field(default_factory=list)


class ReviewSaveResponse(BaseModel):
    asset: AssetRecord
    moments: List[MomentRecord]
    deleted_count: int = 0
    queued_for_indexing: int = 0


class ReelBrowseItem(BaseModel):
    shortcode: str
    creator_handle: str
    url: str
    posted_at: Optional[str] = None
    views: int = 0
    likes: Optional[int] = None
    comments: Optional[int] = None
    duration_seconds: Optional[float] = None
    outlier_ratio: Optional[float] = None
    caption: str = ""
    dropbox_path: Optional[str] = None
    visual_format: Optional[str] = None
    audio_format: Optional[str] = None
    caption_style: Optional[str] = None
    avg_shot_seconds: Optional[float] = None
    cuts_per_minute: Optional[float] = None
    primary_pillar: Optional[str] = None
    reference_tier: Optional[str] = None
    asset_id: Optional[str] = None
    review_status: Optional[str] = None
    moment_count: int = 0
    thumbnail_url: Optional[str] = None


class DropboxBrowseEntry(BaseModel):
    name: str
    path: str
    is_dir: bool
    size_bytes: int = 0
    media_type: Optional[MediaType] = None
    modified_at: Optional[str] = None
    asset_id: Optional[str] = None
    review_status: Optional[str] = None
    moment_count: int = 0


class MatchedMomentRecord(BaseModel):
    id: str
    asset_id: str
    asset_title: str
    asset_media_type: MediaType
    creator_handle: Optional[str] = None
    ig_shortcode: Optional[str] = None
    dropbox_path: str
    start_seconds: float
    end_seconds: float
    pause_seconds: float
    pin_x: Optional[float] = None
    pin_y: Optional[float] = None
    note_text: str = ""
    voice_transcript: Optional[str] = None
    aspects: List[str] = Field(default_factory=list)
    transcript_excerpt: str = ""
    ai_visual_breakdown: Dict[str, Any] = Field(default_factory=dict)
    keyframe_storage_path: Optional[str] = None
    keyframe_url: Optional[str] = None
    exported_dropbox_path: Optional[str] = None
    indexing_status: str = "indexed"
    created_at: Optional[str] = None
    taste_similarity: Optional[float] = None
    visual_similarity: Optional[float] = None
    similarity: float = 0.0


class ExportRequest(BaseModel):
    export_format: ExportFormat = "mp4"


class BatchExportRequest(BaseModel):
    moment_ids: List[str] = Field(..., min_length=1, max_length=50)
    export_format: ExportFormat = "mp4"


class ExportRecord(BaseModel):
    id: str
    moment_id: Optional[str] = None
    asset_id: str
    export_format: ExportFormat
    primary_aspect: str
    dropbox_path: str
    sidecar_dropbox_path: Optional[str] = None
    file_size_bytes: Optional[int] = None
    download_url: Optional[str] = None
    created_at: Optional[str] = None


class TasteRule(BaseModel):
    category: str
    rule: str
    evidence: str = ""
    example_moment_ids: List[str] = Field(default_factory=list)


class TasteProfileLLM(BaseModel):
    summary_md: str
    rules: List[TasteRule] = Field(default_factory=list)


class TasteProfileRecord(BaseModel):
    id: str
    scope: str = "all"
    summary_md: str
    rules: List[TasteRule] = Field(default_factory=list)
    moment_count: int = 0
    model_used: Optional[str] = None
    created_at: Optional[str] = None


class VoiceTranscribeResponse(BaseModel):
    text: str
    language: Optional[str] = None
    duration_seconds: Optional[float] = None


class CreatorCount(BaseModel):
    handle: str
    reel_count: int


class DeleteResult(BaseModel):
    deleted_from_library: bool = False
    deleted_from_dropbox: bool = False
    dropbox_path: Optional[str] = None
    asset_id: Optional[str] = None
    shortcode: Optional[str] = None
