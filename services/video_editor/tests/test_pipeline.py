"""End-to-end pipeline tests: style caching, QA auto-retry, CapCut draft, and revisions."""

from pathlib import Path

from conftest import FakeRenderBackend, generate_synthetic_clip


def test_style_cache_edit_qa_retry_and_revision(make_service, tmp_path: Path) -> None:
    svc = make_service(fail_qa_first=True)
    dbx_root = svc.settings.dropbox_local_root

    # Seed a real tiny synthetic reference + raw video in local Dropbox
    ref_mp4 = generate_synthetic_clip(
        dbx_root / "Video Edits/References/little_ghosts.mp4", duration_s=1.2, color="0xACDDFB"
    )
    assert ref_mp4.exists()
    generate_synthetic_clip(dbx_root / "Video Edits/Raw/on_cloud.mp4", duration_s=2.5, color="navy")

    # 1. Analyze style once, then verify cache hit on second call
    style1 = svc.analyze_style(
        reference_dropbox_path="Video Edits/References/little_ghosts.mp4",
        name="little-ghosts",
    )
    assert style1.style_spec.cutaway_card_style.uses_cutaway_cards is True
    assert style1.contact_sheet_dropbox_path is not None

    style2 = svc.analyze_style(
        reference_dropbox_path="Video Edits/References/little_ghosts.mp4",
        name="little-ghosts",
    )
    assert style2.id == style1.id
    assert svc.analyzer.vision.synth_calls == 1  # type: ignore[attr-defined]

    # 2. Run edit job (QA fails once on high issue -> auto-revises -> passes on 2nd render)
    job = svc.create_edit_job(
        raw_dropbox_paths=["Video Edits/Raw/on_cloud.mp4"],
        style_name="little-ghosts",
        instructions="Make it match Little Ghosts",
        export_capcut_draft=True,
    )
    done = svc.run_edit_job(job.id)
    assert done.status == "completed"
    assert done.output_dropbox_path is not None
    assert done.capcut_draft_dropbox_path is not None
    assert done.qa_report is not None and done.qa_report.passed is True
    assert svc.planner.revise_calls == 1  # type: ignore[attr-defined]
    assert svc.renderers["remotion"].calls == 2  # type: ignore[attr-defined]
    assert svc.transcriber.calls == 2  # 1 for reference, 1 for raw clip

    # 3. Revise existing job -> must NOT re-run Whisper transcription!
    rev = svc.create_revision_job(parent_job_id=done.id, feedback="Make captions smaller")
    rev_done = svc.run_revision_job(rev.id)
    assert rev_done.status == "completed"
    assert rev_done.parent_job_id == done.id
    assert svc.transcriber.calls == 2  # unchanged!
    assert svc.planner.revise_calls == 2  # type: ignore[attr-defined]


def test_failed_job_records_error_cleanly(make_service) -> None:
    class FailingRenderer(FakeRenderBackend):
        def render(self, *args, **kwargs):
            raise RuntimeError("boom")

    svc = make_service(renderer=FailingRenderer())
    dbx_root = svc.settings.dropbox_local_root
    generate_synthetic_clip(dbx_root / "Video Edits/References/ref.mp4", duration_s=1.0)
    generate_synthetic_clip(dbx_root / "Video Edits/Raw/raw.mp4", duration_s=1.5)

    job = svc.create_edit_job(
        raw_dropbox_paths=["Video Edits/Raw/raw.mp4"],
        reference_dropbox_path="Video Edits/References/ref.mp4",
    )
    done = svc.run_edit_job(job.id, reference_dropbox_path="Video Edits/References/ref.mp4")
    assert done.status == "failed"
    assert "RuntimeError: boom" in (done.error or "")
