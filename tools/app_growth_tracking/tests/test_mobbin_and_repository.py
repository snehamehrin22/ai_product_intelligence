"""Tests for Mobbin alignment helpers and InMemoryGrowthRepository."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.repository import InMemoryGrowthRepository  # noqa: E402
from core.schemas import (  # noqa: E402
    AppRecord,
    AuditRunRecord,
    CapturedRequest,
    DetectedToolRecord,
    MobbinFlowRecord,
    MobbinScreenRecord,
)
from mobbin.align import (  # noqa: E402
    generate_step_checklist,
    link_screens_to_events,
    render_matrix_markdown,
    slugify_screen,
)


def test_mobbin_alignment_and_repository():
    slug = slugify_screen("Onboarding", 1, "Welcome")
    assert slug == "onboarding_01_welcome"

    screens = [
        MobbinScreenRecord(
            mobbin_screen_id="scr_1",
            mobbin_flow_id="flow_1",
            platform="ios",
            step_order=1,
            screen_slug="onboarding_01_welcome",
            screen_title="Welcome",
            mobbin_url="https://mobbin.com/screens/scr_1",
            growth_tactics=["Editorial hero", "Non-owner CTA"],
        ),
        MobbinScreenRecord(
            mobbin_screen_id="scr_2",
            mobbin_flow_id="flow_1",
            platform="ios",
            step_order=2,
            screen_slug="home_02_today",
            screen_title="Home",
            mobbin_url="https://mobbin.com/screens/scr_2",
            growth_tactics=["Score cards"],
        ),
    ]
    checklist = generate_step_checklist(screens, mark_cmd="android/mark.sh")
    assert 'android/mark.sh "onboarding_01_welcome"' in checklist

    events = [
        CapturedRequest(
            ts=1.0,
            step="onboarding_01_welcome",
            vendor="segment",
            method="POST",
            url="https://api.segment.io/v1/b",
            event_names=["Application Installed"],
        ),
        CapturedRequest(
            ts=2.0,
            step="launch",
            vendor="segment",
            method="POST",
            url="https://api.segment.io/v1/b",
            event_names=["Home"],
        ),
    ]
    links = link_screens_to_events(screens, events, surface="ios")
    assert len(links) == 2
    by_id = {l.mobbin_screen_id: l for l in links}
    assert by_id["scr_1"].match_method == "exact_step_label"
    assert by_id["scr_1"].confidence == 1.0
    assert by_id["scr_2"].match_method == "screen_name_match"
    assert by_id["scr_2"].confidence == 0.75

    md = render_matrix_markdown(screens, links)
    assert "[Welcome](https://mobbin.com/screens/scr_1)" in md
    assert "`segment:Application Installed`" in md

    repo = InMemoryGrowthRepository()
    app_id = repo.upsert_app(AppRecord(slug="oura", name="Oura Ring"))
    run_id = repo.create_audit_run(AuditRunRecord(app_slug="oura", surface="ios"))
    assert repo.upsert_detected_tools(
        app_id, run_id, [DetectedToolRecord(surface="ios", vendor_key="segment", vendor_name="Segment", category="analytics")]
    ) == 1
    assert repo.insert_tracked_events(app_id, run_id, "ios", events) == 2
    flow_map = repo.upsert_mobbin_flows(
        app_id, [MobbinFlowRecord(mobbin_flow_id="flow_1", platform="ios", flow_name="Onboarding", mobbin_url="https://mobbin.com/flows/flow_1")]
    )
    screen_map = repo.upsert_mobbin_screens(app_id, flow_map, screens)
    assert repo.upsert_screen_event_links(app_id, screen_map, links) == 2
    assert repo.insert_growth_insights(app_id, [{"surface": "ios", "category": "privacy", "title": "HIPAA tag", "evidence": "isHipaa=False"}]) == 1
