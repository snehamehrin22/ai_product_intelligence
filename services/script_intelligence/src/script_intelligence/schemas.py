"""Pydantic models: single source of truth for script intelligence data."""

from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator

PILLARS = (
    "business_audit",
    "app_audit",
    "growth_in_the_wild",
    "data",
    "ai",
    "personal",
    "other",
)

DELIVERY_STYLES = (
    "talking_head",
    "voiceover_reflection",
    "voiceover_breakdown",
    "in_person_walkthrough",
    "interview_or_clip",
    "unclear",
)

DIMENSIONS = ("hook", "body_framework", "cta")

TONE_MODES = (
    "personal_reflective",
    "conversational_storyteller",
    "calm_authoritative",
    "over_the_shoulder_demo",
    "playful_trojan_horse",
)

GOALS = ("reach", "outreach_audit", "authority", "connection")

ToneModeLiteral = Literal[
    "personal_reflective",
    "conversational_storyteller",
    "calm_authoritative",
    "over_the_shoulder_demo",
    "playful_trojan_horse",
]
GoalLiteral = Literal["reach", "outreach_audit", "authority", "connection"]

PillarLiteral = Literal[
    "business_audit",
    "app_audit",
    "growth_in_the_wild",
    "data",
    "ai",
    "personal",
    "other",
]
DeliveryLiteral = Literal[
    "talking_head",
    "voiceover_reflection",
    "voiceover_breakdown",
    "in_person_walkthrough",
    "interview_or_clip",
    "unclear",
]
DimensionLiteral = Literal["hook", "body_framework", "cta"]


class TranscriptSegment(BaseModel):
    start: float
    end: float
    text: str
    no_speech_prob: Optional[float] = None
    avg_logprob: Optional[float] = None


class SourceReel(BaseModel):
    shortcode: str
    creator_handle: str
    url: str = ""
    views: int = 0
    likes: Optional[int] = None
    comments: Optional[int] = None
    duration_seconds: Optional[float] = None
    outlier_ratio: Optional[float] = None
    caption: str = ""
    script: str = ""
    transcript_segments: List[TranscriptSegment] = Field(default_factory=list)
    transcript_language: Optional[str] = None
    dropbox_path: Optional[str] = None


class PacingMetrics(BaseModel):
    word_count: int = Field(..., ge=0)
    duration_seconds: Optional[float] = None
    wpm: Optional[float] = None
    avg_sentence_words: Optional[float] = None
    pause_ratio: Optional[float] = Field(None, ge=0.0, le=1.0)
    hook_seconds: Optional[float] = None
    hook_word_count: Optional[int] = Field(None, ge=0)
    first_turn_seconds: Optional[float] = None


class RawBeat(BaseModel):
    role_label: str = Field(..., min_length=2, max_length=60)
    first_segment: int = Field(..., ge=0)
    last_segment: int = Field(..., ge=0)
    job: str = Field(..., min_length=3, max_length=240)


class AlignedBeat(BaseModel):
    role_label: str
    first_segment: int
    last_segment: int
    start_sec: float
    end_sec: float
    word_share: float = Field(..., ge=0.0, le=1.0)
    job: str
    text_preview: str = ""


class DissectionLLMOutput(BaseModel):
    """Open-ended inductive observation from the cheap model (no closed hook/arc enums)."""

    hook_text: str = Field(..., min_length=2)
    hook_move: str = Field(..., min_length=4, max_length=220)
    hook_formula: str = Field(..., min_length=4, max_length=260)
    hook_open_loop: str = Field(default="", max_length=260)

    narrative_shape: str = Field(..., min_length=4, max_length=320)
    beats: List[RawBeat] = Field(..., min_length=2, max_length=12)
    transition_mechanics: List[str] = Field(default_factory=list)
    storytelling_devices: List[str] = Field(default_factory=list)
    thesis: str = Field(..., min_length=4, max_length=300)
    hidden_takeaway: str = Field(default="", max_length=300)

    cta_text: str = Field(default="")
    cta_move: str = Field(..., min_length=3, max_length=220)
    cta_formula: str = Field(default="", max_length=260)
    has_explicit_cta: bool = False

    primary_pillar: PillarLiteral
    secondary_pillar: Optional[PillarLiteral] = None
    delivery_style: DeliveryLiteral
    tone_mode: Optional[ToneModeLiteral] = None
    goal: Optional[GoalLiteral] = None
    tone_notes: str = Field(default="", max_length=260)

    @field_validator("secondary_pillar")
    @classmethod
    def _clear_duplicate_secondary(cls, v: Optional[PillarLiteral], info: Any) -> Optional[PillarLiteral]:
        if v is not None and info.data.get("primary_pillar") == v:
            return None
        return v


class ReelDissection(BaseModel):
    """Full row stored in `public.si_reel_dissections`."""

    shortcode: str
    creator_handle: str
    analysis_version: str = "v1"
    model_used: str

    word_count: int
    duration_seconds: Optional[float] = None
    wpm: Optional[float] = None
    avg_sentence_words: Optional[float] = None
    pause_ratio: Optional[float] = None
    hook_seconds: Optional[float] = None
    hook_word_count: Optional[int] = None
    first_turn_seconds: Optional[float] = None

    hook_text: str
    hook_move: str
    hook_formula: str
    hook_open_loop: str = ""

    narrative_shape: str
    beats: List[AlignedBeat] = Field(default_factory=list)
    transition_mechanics: List[str] = Field(default_factory=list)
    storytelling_devices: List[str] = Field(default_factory=list)
    thesis: str
    hidden_takeaway: str = ""

    cta_text: str = ""
    cta_move: str
    cta_formula: str = ""
    has_explicit_cta: bool = False

    primary_pillar: PillarLiteral
    secondary_pillar: Optional[PillarLiteral] = None
    delivery_style: DeliveryLiteral
    tone_mode: Optional[ToneModeLiteral] = None
    goal: Optional[GoalLiteral] = None
    tone_notes: str = ""
    hook_pattern_id: Optional[str] = None
    body_pattern_id: Optional[str] = None
    cta_pattern_id: Optional[str] = None

    raw_llm_output: Optional[Dict[str, Any]] = None
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ClusterMemberExample(BaseModel):
    shortcode: str
    creator_handle: str
    outlier_ratio: Optional[float] = None
    primary_pillar: str
    observation_text: str
    excerpt: str = ""
    beat_sequence: List[str] = Field(default_factory=list)


class ClusterInputSummary(BaseModel):
    cluster_id: int
    reel_count: int
    creator_count: int
    median_outlier_ratio: Optional[float] = None
    examples: List[ClusterMemberExample] = Field(default_factory=list)


class SynthesizedPatternLLM(BaseModel):
    name: str = Field(..., min_length=3, max_length=64)
    description: str = Field(..., min_length=10, max_length=500)
    template: str = Field(..., min_length=5, max_length=500)
    beat_blueprint: List[str] = Field(default_factory=list)
    when_to_use: str = Field(default="", max_length=400)
    source_cluster_ids: List[int] = Field(..., min_length=1)


class DimensionSynthesisLLM(BaseModel):
    patterns: List[SynthesizedPatternLLM] = Field(..., min_length=1)


class DiscoveredPattern(BaseModel):
    id: Optional[str] = None
    run_id: Optional[str] = None
    dimension: DimensionLiteral
    name: str
    slug: str
    description: str
    template: str
    beat_blueprint: List[str] = Field(default_factory=list)
    when_to_use: str = ""
    pillars: List[str] = Field(default_factory=list)
    tone_modes: List[str] = Field(default_factory=list)
    delivery_styles: List[str] = Field(default_factory=list)
    goals: List[str] = Field(default_factory=list)
    best_paired_with: Dict[str, List[Dict[str, Any]]] = Field(default_factory=dict)
    reel_count: int
    creator_count: int
    is_creator_signature: bool = False
    median_outlier_ratio: Optional[float] = None
    p75_outlier_ratio: Optional[float] = None
    avg_duration_seconds: Optional[float] = None
    avg_wpm: Optional[float] = None
    example_shortcodes: List[str] = Field(default_factory=list)
    member_shortcodes: List[str] = Field(default_factory=list)
    user_status: Literal["discovered", "approved", "favorite", "archived"] = "discovered"
    user_notes: str = ""


class PatternRun(BaseModel):
    id: Optional[str] = None
    scope: str
    reel_count: int
    creator_count: int
    cheap_model: str
    embedding_model: str
    frontier_model: str
    insights_markdown: str = ""
    summary_stats: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class CreatorProfileLLMOutput(BaseModel):
    """LLM synthesis of a creator's strategic reference role and study value."""

    reference_role: Literal["topic_niche", "storytelling_craft", "delivery_voice", "hybrid"]
    signature_moves: List[str] = Field(default_factory=list, max_length=4)
    study_note: str = Field(..., min_length=5, max_length=320)


class CreatorProfile(BaseModel):
    """Row stored in `public.si_creator_profiles`."""

    creator_handle: str
    primary_pillar: str
    secondary_pillars: List[str] = Field(default_factory=list)
    reference_role: Literal["topic_niche", "storytelling_craft", "delivery_voice", "hybrid"]
    dominant_delivery_style: str = "unclear"
    signature_moves: List[str] = Field(default_factory=list)
    avg_wpm: Optional[float] = None
    avg_duration_seconds: Optional[float] = None
    analyzed_reel_count: int = 0
    top_outlier_ratio: Optional[float] = None
    study_note: str = ""
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class SpeakingStyle(BaseModel):
    """Core speaking & writing cadence for a creator's Voice OS."""

    audience_stance: str
    cadence: str
    sentence_rhythm: str
    humor_and_vulnerability: str
    target_wpm_range: str
    energy_note: str = ""


class PillarRegister(BaseModel):
    """Per-pillar voice dial so the same person shifts naturally by format."""

    goal: str
    energy: str
    target_wpm: str
    opening_style: str
    closing_style: str
    example_angle: str = ""


class ToneModeDial(BaseModel):
    """Explicit voice/delivery mode dial (orthogonal to content pillar)."""

    label: str
    sound: str
    target_wpm: str
    best_for: str
    pacing_note: str = ""


class VoiceProfile(BaseModel):
    """Row stored in `public.si_voice_profiles`."""

    slug: str = "sneha"
    display_name: str
    identity_summary: str
    core_values: List[str] = Field(default_factory=list)
    speaking_style: SpeakingStyle
    signature_phrases: List[str] = Field(default_factory=list)
    banned_phrases: List[str] = Field(default_factory=list)
    jargon_translations: Dict[str, str] = Field(default_factory=dict)
    structural_rules: List[str] = Field(default_factory=list)
    pillar_registers: Dict[str, PillarRegister] = Field(default_factory=dict)
    tone_modes: Dict[str, ToneModeDial] = Field(default_factory=dict)
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class VoiceSample(BaseModel):
    """Row stored in `public.si_voice_samples`: raw draft/yap -> approved voice script."""

    id: Optional[str] = None
    profile_slug: str = "sneha"
    sample_key: str
    title: str
    pillar: PillarLiteral
    tone_mode: Optional[ToneModeLiteral] = None
    delivery_style: DeliveryLiteral
    raw_input: str
    approved_script: str
    voice_notes: str = ""
    created_at: Optional[datetime] = None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ToneBackfillItem(BaseModel):
    shortcode: str
    tone_mode: ToneModeLiteral
    goal: GoalLiteral


class ToneBackfillBatchLLM(BaseModel):
    items: List[ToneBackfillItem] = Field(default_factory=list)


class MatchedPattern(BaseModel):
    id: str
    run_id: str
    dimension: DimensionLiteral
    name: str
    slug: str
    description: str
    template: str
    beat_blueprint: List[str] = Field(default_factory=list)
    when_to_use: str = ""
    pillars: List[str] = Field(default_factory=list)
    tone_modes: List[str] = Field(default_factory=list)
    delivery_styles: List[str] = Field(default_factory=list)
    goals: List[str] = Field(default_factory=list)
    best_paired_with: Dict[str, List[Dict[str, Any]]] = Field(default_factory=dict)
    reel_count: int
    creator_count: int
    median_outlier_ratio: Optional[float] = None
    avg_duration_seconds: Optional[float] = None
    avg_wpm: Optional[float] = None
    example_shortcodes: List[str] = Field(default_factory=list)
    similarity: float
    hybrid_score: float


class MatchedReferenceReel(BaseModel):
    shortcode: str
    creator_handle: str
    url: str = ""
    outlier_ratio: Optional[float] = None
    views: int = 0
    duration_seconds: Optional[float] = None
    wpm: Optional[float] = None
    primary_pillar: str
    tone_mode: Optional[str] = None
    delivery_style: str = "unclear"
    goal: Optional[str] = None
    hook_text: str = ""
    hook_move: str = ""
    narrative_shape: str = ""
    cta_text: str = ""
    cta_move: str = ""
    tone_notes: str = ""
    script: str = ""
    dropbox_path: Optional[str] = None
    similarity: float
    hybrid_score: float


class MatchedVoiceSample(BaseModel):
    sample_key: str
    title: str
    pillar: str
    tone_mode: Optional[str] = None
    delivery_style: str
    voice_notes: str = ""
    approved_script: str
    similarity: float
    hybrid_score: float


class RAGContextBundle(BaseModel):
    query: str
    pillar: Optional[str] = None
    tone_mode: Optional[str] = None
    delivery_style: Optional[str] = None
    run_id: str
    hooks: List[MatchedPattern] = Field(default_factory=list)
    body_frameworks: List[MatchedPattern] = Field(default_factory=list)
    ctas: List[MatchedPattern] = Field(default_factory=list)
    reference_reels: List[MatchedReferenceReel] = Field(default_factory=list)
    voice_samples: List[MatchedVoiceSample] = Field(default_factory=list)
    voice_profile: Optional[VoiceProfile] = None
    notes: List[str] = Field(default_factory=list)


