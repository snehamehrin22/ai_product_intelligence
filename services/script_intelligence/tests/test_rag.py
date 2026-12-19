"""Unit tests for Hybrid RAG backfill, pattern linking, co-occurrence, and retrieval fallbacks."""

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Type, TypeVar

from pydantic import BaseModel

from script_intelligence.rag import (
    backfill_tone_and_goal,
    compute_pattern_links_and_cooccurrence,
    index_rag_data,
    render_rag_bundle_markdown,
    retrieve_script_rag,
)
from script_intelligence.schemas import (
    DiscoveredPattern,
    MatchedPattern,
    MatchedReferenceReel,
    MatchedVoiceSample,
    PatternRun,
    ReelDissection,
    SourceReel,
    ToneBackfillBatchLLM,
    ToneBackfillItem,
)
from script_intelligence.voice import default_sneha_voice_profile, default_sneha_voice_samples

T = TypeVar("T", bound=BaseModel)


class FakeBackfillLLM:
    def __init__(self):
        self.calls = 0

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        validator: Optional[Callable[[T], None]] = None,
    ) -> T:
        self.calls += 1
        items = []
        for sc in ("R1", "R2", "R3"):
            if sc in user_prompt:
                items.append(
                    ToneBackfillItem(
                        shortcode=sc,
                        tone_mode="conversational_storyteller" if sc != "R3" else "personal_reflective",
                        goal="outreach_audit" if sc != "R3" else "connection",
                    )
                )
        return ToneBackfillBatchLLM(items=items)  # type: ignore[return-value]

    def complete_text(self, system_prompt: str, user_prompt: str) -> str:
        return ""


class FakeEmbedder:
    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        return [[0.1, 0.2, 0.3] for _ in texts]


class FakeRAGRepo:
    def __init__(self):
        self.dissection_updates: List[Tuple[str, Dict[str, Any]]] = []
        self.pattern_updates: Dict[str, Dict[str, Any]] = {}
        self.voice_updates: Dict[str, Sequence[float]] = {}
        self.strict_empty = False

    def list_transcribed_reels(self, min_words: int = 25):
        return []

    def list_dissections(self, analysis_version: str = "v1"):
        return []

    def upsert_dissection(self, dissection):
        return dissection

    def upsert_creator_profiles(self, profiles):
        return len(profiles)

    def list_creator_profiles(self):
        return []

    def upsert_voice_profile(self, profile):
        return profile

    def get_voice_profile(self, slug: str = "sneha"):
        return default_sneha_voice_profile()

    def upsert_voice_samples(self, samples):
        return len(samples)

    def list_voice_samples(self, profile_slug: str = "sneha", pillar: Optional[str] = None):
        return default_sneha_voice_samples()

    def update_dissection_rag_fields(self, updates: Sequence[Tuple[str, Dict[str, Any]]]) -> int:
        self.dissection_updates.extend(updates)
        return len(updates)

    def update_pattern_rag_fields(self, pattern_id: str, fields: Dict[str, Any]) -> None:
        self.pattern_updates[pattern_id] = fields

    def update_voice_sample_embedding(self, sample_key: str, embedding: Sequence[float]) -> None:
        self.voice_updates[sample_key] = embedding

    def list_patterns_for_run(self, run_id, dimension=None, pillar=None, tone_mode=None):
        return []

    def match_script_patterns(
        self,
        query_embedding,
        run_id,
        dimension=None,
        pillar=None,
        tone_mode=None,
        match_count=5,
    ) -> List[MatchedPattern]:
        if self.strict_empty and pillar is not None:
            return []
        return [
            MatchedPattern(
                id=f"pat-{dimension}",
                run_id=run_id,
                dimension=dimension or "hook",  # type: ignore[arg-type]
                name=f"Top {dimension}",
                slug=f"top-{dimension}",
                description="Desc",
                template="[Template]",
                beat_blueprint=["Beat 1", "Beat 2"],
                pillars=["business_audit"],
                tone_modes=["conversational_storyteller"],
                reel_count=10,
                creator_count=6,
                median_outlier_ratio=2.4,
                similarity=0.88,
                hybrid_score=0.85,
            )
        ]

    def match_reference_reels(
        self,
        query_embedding,
        pillar=None,
        tone_mode=None,
        delivery_style=None,
        min_outlier=1.5,
        match_count=5,
    ) -> List[MatchedReferenceReel]:
        if self.strict_empty and delivery_style is not None:
            return []
        return [
            MatchedReferenceReel(
                shortcode="R1",
                creator_handle="candacenelson",
                outlier_ratio=93.8,
                primary_pillar="business_audit",
                tone_mode="conversational_storyteller",
                delivery_style="talking_head",
                hook_text="Nobody opens a restaurant because they dream of chasing receipts.",
                narrative_shape="Dream vs reality",
                similarity=0.9,
                hybrid_score=0.89,
            )
        ]

    def match_voice_samples(
        self, query_embedding, profile_slug="sneha", pillar=None, tone_mode=None, match_count=3
    ) -> List[MatchedVoiceSample]:
        return [
            MatchedVoiceSample(
                sample_key="vu_forno_phone_numbers",
                title="Business Audit — $300 Café Regulars",
                pillar="business_audit",
                tone_mode="conversational_storyteller",
                delivery_style="talking_head",
                voice_notes="Drop into the scene.",
                approved_script="I asked a café founder recently...",
                similarity=0.92,
                hybrid_score=1.12,
            )
        ]

    def get_reels_by_shortcodes(self, shortcodes):
        return []

    def save_pattern_run(self, run, patterns):
        return run, list(patterns)

    def get_latest_pattern_run(self):
        return (
            PatternRun(
                id="run-1",
                scope="full",
                reel_count=3,
                creator_count=2,
                cheap_model="openai:gpt-4.1-mini",
                embedding_model="openai:text-embedding-3-small",
                frontier_model="openai:gpt-4.1",
            ),
            [],
        )


def _d(sc: str, handle: str, pillar: str, delivery: str = "unclear") -> ReelDissection:
    return ReelDissection(
        shortcode=sc,
        creator_handle=handle,
        model_used="fake",
        word_count=90,
        duration_seconds=35.0,
        wpm=170.0,
        hook_text="Hook",
        hook_move="Hook move",
        hook_formula="[Hook]",
        narrative_shape="Shape",
        thesis="Thesis",
        cta_move="CTA",
        primary_pillar=pillar,  # type: ignore[arg-type]
        delivery_style=delivery,  # type: ignore[arg-type]
    )


def _p(pid: str, dim: str, name: str, members: List[str]) -> DiscoveredPattern:
    return DiscoveredPattern(
        id=pid,
        run_id="run-1",
        dimension=dim,  # type: ignore[arg-type]
        name=name,
        slug=name.lower().replace(" ", "-"),
        description="desc",
        template="[tmpl]",
        reel_count=len(members),
        creator_count=len(members),
        member_shortcodes=members,
    )


def test_backfill_and_cooccurrence_and_index():
    dissections = [
        _d("R1", "c1", "business_audit", "talking_head"),
        _d("R2", "c2", "business_audit", "talking_head"),
        _d("R3", "c3", "personal", "voiceover_reflection"),
    ]
    reels = {
        "R1": SourceReel(shortcode="R1", creator_handle="c1", outlier_ratio=10.0),
        "R2": SourceReel(shortcode="R2", creator_handle="c2", outlier_ratio=20.0),
        "R3": SourceReel(shortcode="R3", creator_handle="c3", outlier_ratio=5.0),
    }
    patterns = [
        _p("h1", "hook", "Scene Hook", ["R1", "R2"]),
        _p("h2", "hook", "Diary Hook", ["R3"]),
        _p("b1", "body_framework", "Story Arc", ["R1", "R2", "R3"]),
        _p("c1", "cta", "Soft Ask", ["R1", "R2", "R3"]),
    ]
    repo = FakeRAGRepo()
    llm = FakeBackfillLLM()
    emb = FakeEmbedder()
    samples = default_sneha_voice_samples()[:2]
    run = PatternRun(
        id="run-1",
        scope="full",
        reel_count=3,
        creator_count=3,
        cheap_model="fake",
        embedding_model="fake",
        frontier_model="fake",
    )

    result = index_rag_data(
        run=run,
        patterns=patterns,
        dissections=dissections,
        reels_by_shortcode=reels,
        voice_samples=samples,
        llm=llm,
        embedding_client=emb,
        repo=repo,
    )
    assert result["patterns_indexed"] == 4
    assert result["dissections_indexed"] == 3
    assert result["voice_samples_indexed"] == 2
    assert result["backfill_errors"] == []

    h1_meta = repo.pattern_updates["h1"]
    assert h1_meta["tone_modes"] == ["conversational_storyteller"]
    assert h1_meta["delivery_styles"] == ["talking_head"]
    assert h1_meta["best_paired_with"]["body_framework"][0]["slug"] == "story-arc"
    assert h1_meta["best_paired_with"]["body_framework"][0]["median_outlier_ratio"] == 15.0
    assert len(repo.voice_updates) == 2

    fk_map = {sc: fields for sc, fields in repo.dissection_updates if "hook_pattern_id" in fields}
    assert fk_map["R1"]["hook_pattern_id"] == "h1"
    assert fk_map["R3"]["body_pattern_id"] == "b1"


def test_retrieve_script_rag_relaxes_filters_and_renders_markdown():
    repo = FakeRAGRepo()
    repo.strict_empty = True
    bundle = retrieve_script_rag(
        query_text="café phone numbers",
        repo=repo,
        embedding_client=FakeEmbedder(),
        pillar="business_audit",
        tone_mode="conversational_storyteller",
        delivery_style="voiceover_breakdown",
    )
    assert len(bundle.hooks) == 1
    assert len(bundle.body_frameworks) == 1
    assert len(bundle.ctas) == 1
    assert len(bundle.reference_reels) == 1
    assert len(bundle.voice_samples) == 1
    assert any("relaxed" in n for n in bundle.notes)

    md = render_rag_bundle_markdown(bundle)
    assert "# Hybrid RAG Script Context" in md
    assert "Top hook" in md
    assert "@candacenelson/R1" in md
    assert "vu_forno_phone_numbers" in md
