"""Unit tests for embedding clustering, zero-dropped invariant, and playbook rendering."""

from pathlib import Path
from typing import Callable, List, Optional, Sequence, Tuple, Type, TypeVar

from pydantic import BaseModel

from script_intelligence.config import ModelSpec, ResolvedModels
from script_intelligence.discover import (
    _clean_insights_markdown,
    _pick_diverse_examples,
    cluster_embeddings,
    discover_patterns,
)
from script_intelligence.schemas import (
    AlignedBeat,
    CreatorProfile,
    DimensionSynthesisLLM,
    DiscoveredPattern,
    PatternRun,
    ReelDissection,
    SourceReel,
    SynthesizedPatternLLM,
)

T = TypeVar("T", bound=BaseModel)


class FakeEmbeddingClient:
    def embed_texts(self, texts: Sequence[str]) -> List[List[float]]:
        out = []
        for t in texts:
            if "scene" in t.lower():
                out.append([1.0, 0.0, 0.0])
            elif "stat" in t.lower():
                out.append([0.0, 1.0, 0.0])
            else:
                out.append([0.0, 0.0, 1.0])
        return out


class FakeFrontierOmittingCluster:
    """Deliberately omits one cluster ID to test zero-dropped-reels preservation."""

    def complete_json(
        self,
        system_prompt: str,
        user_prompt: str,
        response_model: Type[T],
        validator: Optional[Callable[[T], None]] = None,
    ) -> T:
        # Only claim cluster 0 so any remaining clusters must end up in "Unclustered"
        synth = DimensionSynthesisLLM(
            patterns=[
                SynthesizedPatternLLM(
                    name="Primary Pattern",
                    description="Groups cluster 0 cleanly.",
                    template="Start with [detail], pivot to [lesson].",
                    beat_blueprint=["Hook", "Pivot", "Payoff"],
                    when_to_use="Audit and reach videos",
                    source_cluster_ids=[0],
                )
            ]
        )
        return synth  # type: ignore[return-value]

    def complete_text(self, system_prompt: str, user_prompt: str) -> str:
        return "### Empirical Notes\nTop quartile reels cut fast."


class FakeRepo:
    def __init__(self):
        self.saved_run = None
        self.saved_patterns = []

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

    def save_pattern_run(
        self, run: PatternRun, patterns: Sequence[DiscoveredPattern]
    ) -> Tuple[PatternRun, List[DiscoveredPattern]]:
        run.id = "run-123"
        self.saved_run = run
        self.saved_patterns = list(patterns)
        return run, self.saved_patterns

    def get_latest_pattern_run(self):
        return None


def _dissection(sc: str, handle: str, hook_move: str, pillar: str) -> ReelDissection:
    return ReelDissection(
        shortcode=sc,
        creator_handle=handle,
        model_used="fake:cheap",
        word_count=80,
        duration_seconds=30.0,
        wpm=160.0,
        avg_sentence_words=10.0,
        pause_ratio=0.1,
        hook_seconds=3.5,
        hook_word_count=10,
        first_turn_seconds=12.0,
        hook_text="Sample hook line",
        hook_move=hook_move,
        hook_formula="[Hook template]",
        narrative_shape=hook_move,
        beats=[
            AlignedBeat(
                role_label="hook", first_segment=0, last_segment=0, start_sec=0.0, end_sec=3.5, word_share=0.2, job="grab"
            ),
            AlignedBeat(
                role_label="turn", first_segment=1, last_segment=1, start_sec=3.5, end_sec=30.0, word_share=0.8, job="reveal"
            ),
        ],
        thesis="Core thesis",
        cta_move=hook_move,
        primary_pillar=pillar,  # type: ignore[arg-type]
        delivery_style="talking_head",
    )


def test_cluster_embeddings_separates_orthogonal_groups():
    vecs = [
        [1.0, 0.0, 0.0],
        [0.98, 0.02, 0.0],
        [0.0, 1.0, 0.0],
        [0.0, 0.99, 0.01],
        [0.0, 0.0, 1.0],
        [0.01, 0.0, 0.99],
    ]
    labels = cluster_embeddings(vecs, min_k=2, max_k=4)
    assert len(labels) == 6
    assert labels[0] == labels[1]
    assert labels[2] == labels[3]
    assert labels[4] == labels[5]
    assert len(set(labels)) == 3


def test_discover_patterns_preserves_unclustered_reels(tmp_path: Path):
    dissections = [
        _dissection("R1", "c1", "scene opener", "business_audit"),
        _dissection("R2", "c2", "scene opener variant", "business_audit"),
        _dissection("R3", "c3", "stat opener", "data"),
        _dissection("R4", "c4", "stat opener variant", "data"),
        _dissection("R5", "c5", "weird confession", "personal"),
        _dissection("R6", "c6", "weird confession variant", "personal"),
    ]
    reels_by_sc = {
        d.shortcode: SourceReel(
            shortcode=d.shortcode, creator_handle=d.creator_handle, outlier_ratio=float(i + 2)
        )
        for i, d in enumerate(dissections)
    }
    models = ResolvedModels(
        cheap=ModelSpec("gemini", "gemini-2.5-flash"),
        embedding=ModelSpec("openai", "text-embedding-3-small"),
        frontier=ModelSpec("gemini", "gemini-2.5-pro"),
    )
    repo = FakeRepo()
    run, patterns, report_path = discover_patterns(
        dissections=dissections,
        reels_by_shortcode=reels_by_sc,
        embedding_client=FakeEmbeddingClient(),
        frontier_client=FakeFrontierOmittingCluster(),
        repo=repo,
        scope="pilot",
        model_names=models,
        report_dir=tmp_path,
    )

    assert run.id == "run-123"
    assert report_path.exists()
    content = report_path.read_text(encoding="utf-8")
    assert "Script Intelligence Playbook (pilot)" in content
    assert "Unclustered" in content

    for dim in ("hook", "body_framework", "cta"):
        dim_pats = [p for p in patterns if p.dimension == dim]
        seen = [sc for p in dim_pats for sc in p.member_shortcodes]
        assert sorted(seen) == sorted(d.shortcode for d in dissections)


def test_clean_insights_markdown_strips_fences_and_heading():
    raw = "```markdown\n## insights_markdown\n\n### 1. Real Heading\nSome text.\n```"
    assert _clean_insights_markdown(raw) == "### 1. Real Heading\nSome text."


def test_pick_diverse_examples_prefers_distinct_creators():
    items = [
        _dissection("R1", "c1", "m1", "business_audit"),
        _dissection("R2", "c1", "m2", "business_audit"),
        _dissection("R3", "c2", "m3", "app_audit"),
        _dissection("R4", "c3", "m4", "personal"),
    ]
    picked = _pick_diverse_examples(items, limit=3)
    assert [d.creator_handle for d in picked] == ["c1", "c2", "c3"]


def test_playbook_renders_creator_scorecard(tmp_path: Path):
    dissections = [
        _dissection("R1", "c1", "scene opener", "business_audit"),
        _dissection("R2", "c2", "scene opener variant", "business_audit"),
        _dissection("R3", "c3", "stat opener", "data"),
        _dissection("R4", "c4", "stat opener variant", "data"),
    ]
    reels_by_sc = {
        d.shortcode: SourceReel(shortcode=d.shortcode, creator_handle=d.creator_handle, outlier_ratio=10.0)
        for d in dissections
    }
    profiles = [
        CreatorProfile(
            creator_handle="c1",
            primary_pillar="business_audit",
            reference_role="hybrid",
            analyzed_reel_count=5,
            top_outlier_ratio=25.0,
            study_note="Strong visual curiosity.",
        )
    ]
    models = ResolvedModels(
        cheap=ModelSpec("openai", "gpt-4.1-mini"),
        embedding=ModelSpec("openai", "text-embedding-3-small"),
        frontier=ModelSpec("openai", "gpt-4.1"),
    )
    _, _, report_path = discover_patterns(
        dissections=dissections,
        reels_by_shortcode=reels_by_sc,
        embedding_client=FakeEmbeddingClient(),
        frontier_client=FakeFrontierOmittingCluster(),
        repo=FakeRepo(),
        scope="full",
        model_names=models,
        report_dir=tmp_path,
        creator_profiles=profiles,
    )
    text = report_path.read_text(encoding="utf-8")
    assert "## Creator & Pillar Coverage Scorecard" in text
    assert "`@c1`" in text
    assert "`data` | 0 | **GAP**" in text
