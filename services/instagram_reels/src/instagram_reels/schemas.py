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
