import json
from pathlib import Path

from conftest import (
    FakeAnalyzer,
    FakeImageStorage,
    FakeTextEmbedder,
    FakeTranscriber,
    FakeVisualEmbedder,
    InMemoryTasteRepository,
)
from taste_studio.schemas import MomentDraftInput, ReviewSaveRequest
from taste_studio.service import TasteStudioService
from taste_studio.storage import LocalDropboxMediaStorage


def _build_fake_service(tmp_path: Path, sample_video_path: Path):
    dropbox = LocalDropboxMediaStorage(local_root=tmp_path)
    stored = dropbox.save("Reels/alice/2026-12-01_ABC123.mp4", sample_video_path.read_bytes())
    repo = InMemoryTasteRepository()
    repo.ig_reels["ABC123"] = {
        "shortcode": "ABC123",
        "creator_handle": "alice",
        "url": "https://instagram.com/reel/ABC123/",
        "views": 120000,
        "duration_seconds": 3.0,
        "outlier_ratio": 4.2,
        "caption": "Watch the transition at 1.5s",
        "dropbox_path": stored,
        "transcript_segments": [
            {"start": 0.0, "end": 1.5, "text": "Wait for the color shift"},
            {"start": 1.5, "end": 3.0, "text": "Right on the beat"},
        ],
    }
    images = FakeImageStorage()
    text_emb = FakeTextEmbedder()
    vis_emb = FakeVisualEmbedder()
    svc = TasteStudioService(
        repo=repo,
        dropbox=dropbox,
        image_storage=images,
        text_embedder=text_emb,
        visual_embedder=vis_emb,
        transcriber=FakeTranscriber(),
        analyzer=FakeAnalyzer(),
    )
    return svc, repo, images, text_emb, vis_emb, dropbox


def test_batch_review_save_index_search_export_and_profile(tmp_path: Path, sample_video_path: Path):
    svc, repo, images, text_emb, vis_emb, dropbox = _build_fake_service(tmp_path, sample_video_path)

    # 1. Open reel lazily from ig_reels
    detail = svc.open_reel_asset("ABC123")
    assert detail.creator_handle == "alice"
    assert len(detail.transcript_segments) == 2

    # 2. Commit entire review in one batch (2 moments)
    save_res = svc.save_review(
        detail.id,
        ReviewSaveRequest(
            overall_note="Great pacing overall",
            moments=[
                MomentDraftInput(
                    start_seconds=0.5,
                    end_seconds=2.2,
                    pause_seconds=1.6,
                    pin_x=0.45,
                    pin_y=0.52,
                    note_text="Hard cut from blue to amber right on the beat",
                    aspects=["edit", "song"],
                ),
                MomentDraftInput(
                    start_seconds=2.0,
                    end_seconds=2.9,
                    pause_seconds=2.4,
                    note_text="Minimal caption hold",
                    aspects=["captions"],
                ),
            ],
        ),
    )
    assert save_res.queued_for_indexing == 2
    assert save_res.asset.review_status == "indexing"

    # 3. Single background indexing pass processes both moments
    indexed = svc.index_asset_review(detail.id)
    assert indexed.review_status == "indexed"
    assert all(m.indexing_status == "indexed" for m in indexed.moments)
    assert len(images.files) >= 5  # thumb + 2*(frame + strip)
    assert vis_emb.image_calls == 2
    assert len(text_emb.calls) == 2
    m0 = indexed.moments[0]
    assert "edit" in m0.aspects and "color" in m0.aspects  # merged user + AI suggested
    assert len(repo.moment_vectors[m0.id][0] or []) == 1024
    assert len(repo.moment_vectors[m0.id][1] or []) == 1536

    # 4. Hybrid search (text + similar moment)
    hits = svc.search_moments(q="warm color cut", aspects=["edit"])
    assert len(hits) == 1
    assert hits[0].id == m0.id
    assert hits[0].keyframe_url is not None

    sim_hits = svc.search_moments(similar_to_moment_id=m0.id)
    assert len(sim_hits) == 2

    # 5. Export moment clip + JSON sidecar back to Dropbox Taste Clips/
    exp = svc.export_moment(m0.id, export_format="mp4")
    assert "Taste Clips/edit/" in exp.dropbox_path
    assert exp.sidecar_dropbox_path is not None
    sidecar = json.loads(dropbox.read_bytes(exp.sidecar_dropbox_path).decode("utf-8"))
    assert sidecar["note_text"] == m0.note_text
    assert sidecar["creator_handle"] == "alice"

    # 6. Refresh Taste Profile
    profile = svc.refresh_taste_profile("all")
    assert profile.moment_count == 2
    assert len(profile.rules) == 1


def test_delete_library_only_vs_dropbox(tmp_path: Path, sample_video_path: Path):
    svc, repo, images, _, _, dropbox = _build_fake_service(tmp_path, sample_video_path)
    detail = svc.open_reel_asset("ABC123")
    svc.save_review(
        detail.id,
        ReviewSaveRequest(
            overall_note="Keep or delete test",
            moments=[
                MomentDraftInput(start_seconds=0.2, end_seconds=1.2, pause_seconds=0.5, note_text="Cut")
            ],
        ),
    )
    svc.index_asset_review(detail.id)
    assert len(images.files) >= 3

    # 1. Library-only delete removes asset + images and hides reel, keeps Dropbox file & ig_reels row
    res_lib = svc.delete_asset(detail.id, delete_dropbox=False)
    assert res_lib.deleted_from_library is True
    assert res_lib.deleted_from_dropbox is False
    assert dropbox.exists(detail.dropbox_path) is True
    assert repo.get_asset(detail.id) is None
    assert "ABC123" in repo.hidden_reels
    assert svc.list_ig_reels() == []
    assert "ABC123" in repo.ig_reels
    assert len(images.files) == 0

    # 2. Delete from Dropbox & library removes Dropbox file AND ig_reels row
    res_dbx = svc.delete_reel("ABC123", delete_dropbox=True)
    assert res_dbx.deleted_from_dropbox is True
    assert dropbox.exists(detail.dropbox_path) is False
    assert "ABC123" not in repo.ig_reels
