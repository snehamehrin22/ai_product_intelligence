"""Offline unit tests for 3-layer visual classification, ffmpeg telemetry, Dropbox read, MCP, and API."""

import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from conftest import (
    FakeScraper,
    FakeTranscriber,
    FakeVisualClassifier,
    InMemoryReelRepository,
    make_reel,
)
from instagram_reels.api import create_app
from instagram_reels.classifier import (
    OpenAIReelVisualClassifier,
    apply_consistency_guardrails,
)
from instagram_reels.config import Settings
from instagram_reels.mcp_server import create_mcp_server
from instagram_reels.media import (
    build_contact_sheet_jpeg,
    detect_video_telemetry,
    probe_duration_seconds,
)
from instagram_reels.schemas import (
    ReelRecord,
    ReelVisualTagsRecord,
    VideoTelemetry,
    VisionClassificationOutput,
)
from instagram_reels.storage import DropboxAPIStorage, LocalDropboxStorage


def _make_synthetic_mp4(path: Path, duration_sec: int = 3) -> bytes:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"testsrc=duration={duration_sec}:size=320x568:rate=15",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        check=True,
        capture_output=True,
    )
    return path.read_bytes()


def test_ffmpeg_telemetry_and_contact_sheet(tmp_path: Path) -> None:
    video_path = tmp_path / "sample.mp4"
    _make_synthetic_mp4(video_path, duration_sec=3)

    dur = probe_duration_seconds(video_path)
    assert 2.5 <= dur <= 3.5

    tel = detect_video_telemetry(video_path)
    assert tel.duration_seconds >= 2.5
    assert tel.shot_count >= 1
    assert tel.avg_shot_seconds > 0

    sheet = build_contact_sheet_jpeg(video_path, cols=3, rows=3, tile_width=240)
    assert sheet[:2] == b"\xff\xd8"
    assert len(sheet) > 1000


def test_openai_classifier_normalizes_output_and_attaches_telemetry(tmp_path: Path) -> None:
    video_bytes = _make_synthetic_mp4(tmp_path / "cls.mp4", duration_sec=2)

    payload = {
        "visual_format": "voiceover_broll",
        "audio_format": "voiceover",
        "editing_patterns": ["Cutaway Cards", "broll_inserts", "bogus_tag", "cutaway_cards"],
        "caption_style": "editorial_headline_cards",
        "setting": "broll_only",
        "editing_notes": "Opens with a zoomed headline card then rapid B-roll cuts.",
        "primary_pillar": "business_audit",
        "topic_tags": ["Pricing Strategy", "SaaS!", "pricing_strategy", "Unit Economics"],
        "topic_summary": "Breaks down how a coffee brand lifted repeat orders.",
    }

    captured_calls = []

    class _FakeCompletions:
        def create(self, **kwargs):
            captured_calls.append(kwargs)
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(payload)))]
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    classifier = OpenAIReelVisualClassifier(client=fake_client, model="gpt-4o-mini")  # type: ignore[arg-type]

    reel = ReelRecord(
        shortcode="CLS01",
        creator_handle="aevytvdaily",
        url="https://www.instagram.com/reel/CLS01/",
        views=50000,
        script="Here is why their loyalty loop works.",
    )
    tags = classifier.classify(reel, video_bytes, existing_pillar="business_audit")

    assert tags.visual_format == "voiceover_broll"
    assert tags.audio_format == "voiceover"
    assert tags.editing_patterns == ["cutaway_cards", "broll_inserts"]
    assert tags.topic_tags == ["pricing_strategy", "saas", "unit_economics"]
    assert tags.avg_shot_seconds is not None and tags.avg_shot_seconds > 0
    assert tags.classification_source == "vision_auto"
    assert tags.model_used == "gpt-4o-mini"
    assert len(captured_calls) == 1


def test_local_dropbox_read_bytes_handles_prefixes_and_blocks_traversal(tmp_path: Path) -> None:
    root = tmp_path / "Instagram Reference"
    storage = LocalDropboxStorage(local_root=root, logical_root="Instagram Reference")
    saved_path = storage.save("Reels/alice/2026-12-01_ABC.mp4", b"video-data")

    assert storage.read_bytes(saved_path) == b"video-data"
    assert storage.read_bytes(f"Sneha Mehrin/{saved_path}") == b"video-data"
    assert storage.read_bytes("Reels/alice/2026-12-01_ABC.mp4") == b"video-data"

    with pytest.raises(ValueError):
        storage.read_bytes("../secret.txt")


def test_api_dropbox_read_bytes_handles_both_prefixes() -> None:
    class _FakeResp:
        def __init__(self, data: bytes) -> None:
            self.content = data

    class _FakeDropboxClient:
        def __init__(self, files: dict[str, bytes]) -> None:
            self.files = files
            self.calls: list[str] = []

        def files_download(self, path: str):
            self.calls.append(path)
            if path not in self.files:
                raise RuntimeError("path/not_found")
            return None, _FakeResp(self.files[path])

    fake = _FakeDropboxClient(
        {
            "/Sneha Mehrin/Instagram Reference/Reels/a/1.mp4": b"one",
            "/Sneha Mehrin/Instagram Reference/Reels/b/2.mp4": b"two",
        }
    )
    storage = DropboxAPIStorage(
        app_key="",
        app_secret="",
        refresh_token="",
        root_path="/Sneha Mehrin/Instagram Reference",
        client=fake,
    )
    assert storage.read_bytes("Sneha Mehrin/Instagram Reference/Reels/a/1.mp4") == b"one"
    assert storage.read_bytes("Instagram Reference/Reels/b/2.mp4") == b"two"


def test_ingest_auto_classifies_and_manual_tag_is_preserved(make_service) -> None:
    repo = InMemoryReelRepository()
    clf = FakeVisualClassifier()
    svc = make_service(
        scraper=FakeScraper(single_reel=make_reel("AUTO1", handle="alice", views=10000)),
        transcriber=FakeTranscriber(),
        repo=repo,
        classifier=clf,
    )

    res = svc.ingest_reel("https://www.instagram.com/reel/AUTO1/")
    assert res.status == "ingested"
    assert repo.get_visual_tags("AUTO1") is not None
    assert repo.get_visual_tags("AUTO1").visual_format == "talking_head"

    # Manual override should be preserved when auto-classify runs again without force
    repo.tag_reel("AUTO1", visual_format="voiceover_broll", reference_tier="gold", user_notes="Best hook")
    out = svc.classify_reel("AUTO1", force=False)
    assert out.status == "skipped"
    assert repo.get_visual_tags("AUTO1").visual_format == "voiceover_broll"
    assert repo.get_visual_tags("AUTO1").reference_tier == "gold"


def test_classify_batch_diverse_creators_and_find_references(make_service) -> None:
    repo = InMemoryReelRepository()
    clf = FakeVisualClassifier(fail_shortcodes={"FAIL1"})
    svc = make_service(repo=repo, classifier=clf)

    for code, handle, outlier in [
        ("AAA01", "alice", 10.0),
        ("AAA02", "alice", 9.0),
        ("BBB01", "bob", 5.0),
        ("FAIL1", "carol", 4.0),
    ]:
        path = svc.storage.save(f"Reels/{handle}/2026-12-01_{code}.mp4", b"fake-mp4")
        repo.upsert_reel(
            ReelRecord(
                shortcode=code,
                creator_handle=handle,
                url=f"https://www.instagram.com/reel/{code}/",
                views=1000,
                outlier_ratio=outlier,
                script=f"Talking about AI agents {code}",
                dropbox_path=path,
                status="ingested",
            )
        )

    batch = svc.classify_batch(limit=3, diverse_creators=True)
    # Round-robin across alice, bob, carol picks AAA01, BBB01, FAIL1 before AAA02
    assert {c[0] for c in clf.calls} == {"AAA01", "BBB01", "FAIL1"}
    assert batch.classified_count == 2
    assert batch.failed_count == 1

    # Star BBB01 as gold and verify it ranks ahead of higher-outlier AAA01
    repo.tag_reel("BBB01", reference_tier="gold")
    refs = repo.find_references(
        visual_format="talking_head",
        editing_patterns=["cutaway_cards"],
        primary_pillar="ai",
        topic="AI agents",
        max_avg_shot_seconds=3.0,
    )
    assert [r.shortcode for r in refs] == ["BBB01", "AAA01"]


async def test_mcp_and_api_reference_endpoints(make_service) -> None:
    repo = InMemoryReelRepository()
    clf = FakeVisualClassifier()
    svc = make_service(
        scraper=FakeScraper(single_reel=make_reel("REF01", handle="demo", views=7000)),
        repo=repo,
        classifier=clf,
    )
    svc.ingest_reel("https://www.instagram.com/reel/REF01/")

    # MCP tools
    mcp = create_mcp_server(service_factory=lambda: svc)
    tool_names = {t.name for t in await mcp.list_tools()}
    assert {"find_references", "tag_reel", "classify_reels"} <= tool_names

    await mcp.call_tool("tag_reel", {"shortcode": "REF01", "reference_tier": "gold", "user_notes": "Clean"})
    found = json.loads(
        (
            await mcp.call_tool(
                "find_references",
                {"visual_format": "talking_head", "editing_patterns": ["cutaway_cards"]},
            )
        ).content[0].text
    )
    assert len(found) == 1
    assert found[0]["shortcode"] == "REF01"
    assert found[0]["reference_tier"] == "gold"

    # HTTP endpoints
    app = create_app(service_factory=lambda: svc, settings=Settings(service_api_key="tok"))
    with TestClient(app) as client:
        headers = {"Authorization": "Bearer tok"}
        assert client.get("/v1/references").status_code == 401
        r = client.get(
            "/v1/references?visual_format=talking_head&editing_patterns=cutaway_cards&primary_pillar=ai",
            headers=headers,
        )
        assert r.status_code == 200
        assert r.json()[0]["shortcode"] == "REF01"

        p = client.patch(
            "/v1/reels/REF01/tags",
            headers=headers,
            json={"visual_format": "green_screen", "user_notes": "Updated"},
        )
        assert p.status_code == 200
        assert p.json()["visual_format"] == "green_screen"
        assert p.json()["classification_source"] == "manual"


def test_apply_consistency_guardrails() -> None:
    single_shot = VideoTelemetry(
        duration_seconds=30.0, shot_count=1, avg_shot_seconds=30.0, cuts_per_minute=0.0
    )
    fast_cut = VideoTelemetry(
        duration_seconds=30.0, shot_count=9, avg_shot_seconds=3.33, cuts_per_minute=16.0
    )

    # Voiceover with >= 20-word script must not stay text_on_broll
    vo_out = VisionClassificationOutput(
        visual_format="text_on_broll",
        audio_format="voiceover",
        editing_patterns=["jump_cuts", "motion_graphics"],
        primary_pillar="personal",
    )
    fixed_vo = apply_consistency_guardrails(vo_out, single_shot, " ".join(["word"] * 25))
    assert fixed_vo.visual_format == "voiceover_broll"
    assert fixed_vo.editing_patterns == ["motion_graphics"]

    # Music + tiny text stays text_on_broll
    music_out = VisionClassificationOutput(
        visual_format="text_on_broll",
        audio_format="music_text_only",
        editing_patterns=["text_callouts"],
    )
    fixed_music = apply_consistency_guardrails(music_out, single_shot, "hello world")
    assert fixed_music.visual_format == "text_on_broll"

    # jump_cuts kept on fast-cut reels, broll_inserts stripped on single-shot talking_head
    th_out = VisionClassificationOutput(
        visual_format="talking_head",
        audio_format="direct_to_camera",
        editing_patterns=["jump_cuts", "broll_inserts"],
    )
    assert apply_consistency_guardrails(th_out, fast_cut, "short").editing_patterns == [
        "jump_cuts",
        "broll_inserts",
    ]
    assert apply_consistency_guardrails(th_out, single_shot, "short").editing_patterns == []


def test_classify_batch_concurrent_order_and_reclassify_preserves_manual(make_service) -> None:
    repo = InMemoryReelRepository()
    clf = FakeVisualClassifier(fail_shortcodes={"FAIL2"})
    svc = make_service(repo=repo, classifier=clf)

    for code, outlier in [("AUTO1", 10.0), ("MAN01", 9.0), ("FAIL2", 8.0), ("AUTO2", 7.0)]:
        path = svc.storage.save(f"Reels/alice/2026-12-01_{code}.mp4", b"fake-mp4")
        repo.upsert_reel(
            ReelRecord(
                shortcode=code,
                creator_handle="alice",
                url=f"https://www.instagram.com/reel/{code}/",
                views=1000,
                outlier_ratio=outlier,
                dropbox_path=path,
                status="ingested",
            )
        )

    first = svc.classify_batch(limit=4, diverse_creators=False, workers=3)
    assert first.classified_count == 3
    assert first.failed_count == 1
    assert [c.shortcode for c in first.classified] == ["AUTO1", "MAN01", "AUTO2"]

    # Manually override MAN01
    repo.tag_reel("MAN01", visual_format="green_screen", reference_tier="gold")

    # Reclassify existing vision_auto rows with 3 workers; MAN01 must stay skipped & manual
    clf.calls.clear()
    second = svc.classify_batch(
        limit=4, reclassify_existing=True, workers=3, force=False
    )
    assert second.classified_count == 2
    assert second.skipped_count == 1
    assert second.skipped[0].shortcode == "MAN01"
    assert repo.get_visual_tags("MAN01").visual_format == "green_screen"
    assert repo.get_visual_tags("MAN01").classification_source == "manual"
    assert [c.shortcode for c in second.classified] == ["AUTO1", "AUTO2"]

