"""Tests for FastAPI HTTP endpoints, Bearer auth, and MCP tools."""

import json

from fastapi.testclient import TestClient

from conftest import generate_synthetic_clip
from video_editor.api import create_app
from video_editor.config import Settings
from video_editor.mcp_server import create_mcp_server


def test_http_api_auth_analyze_edit_and_revise(make_service) -> None:
    svc = make_service()
    dbx_root = svc.settings.dropbox_local_root
    generate_synthetic_clip(dbx_root / "Video Edits/References/ref.mp4", duration_s=1.0)
    generate_synthetic_clip(dbx_root / "Video Edits/Raw/raw.mp4", duration_s=2.0)

    cfg = Settings(
        service_api_key="top-secret-key",
        dropbox_mode="local",
        dropbox_local_root=dbx_root,
    )
    app = create_app(service_factory=lambda: svc, settings=cfg)

    with TestClient(app) as client:
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"

        assert client.get("/v1/styles").status_code == 401
        assert client.post("/mcp", headers={"Authorization": "Bearer bad"}).status_code == 401

        headers = {"Authorization": "Bearer top-secret-key"}

        files_resp = client.get("/v1/files?folder=Video+Edits/Raw", headers=headers)
        assert files_resp.status_code == 200
        assert [f["name"] for f in files_resp.json()] == ["raw.mp4"]

        st = client.post(
            "/v1/styles/analyze",
            headers=headers,
            json={"reference_dropbox_path": "Video Edits/References/ref.mp4", "name": "demo-style"},
        )
        assert st.status_code == 200
        style_id = st.json()["id"]

        ed = client.post(
            "/v1/edits",
            headers=headers,
            json={
                "raw_dropbox_paths": ["Video Edits/Raw/raw.mp4"],
                "style_id": style_id,
                "instructions": "Keep it snappy",
            },
        )
        assert ed.status_code == 202
        job_id = ed.json()["id"]

        job_resp = client.get(f"/v1/edits/{job_id}", headers=headers)
        assert job_resp.status_code == 200
        assert job_resp.json()["status"] == "completed"

        rev = client.post(
            f"/v1/edits/{job_id}/revise",
            headers=headers,
            json={"feedback": "Smaller captions"},
        )
        assert rev.status_code == 202
        rev_id = rev.json()["id"]

        rev_status = client.get(f"/v1/edits/{rev_id}", headers=headers)
        assert rev_status.status_code == 200
        assert rev_status.json()["status"] == "completed"


async def test_mcp_tools_register_and_execute(make_service) -> None:
    svc = make_service()
    dbx_root = svc.settings.dropbox_local_root
    generate_synthetic_clip(dbx_root / "Video Edits/References/ref.mp4", duration_s=1.0)
    generate_synthetic_clip(dbx_root / "Video Edits/Raw/raw.mp4", duration_s=2.0)

    mcp = create_mcp_server(service_factory=lambda: svc)
    tools = await mcp.list_tools()
    names = {t.name for t in tools}
    assert {
        "list_dropbox_videos",
        "analyze_reference_style",
        "list_styles",
        "create_video_edit",
        "get_edit_status",
        "revise_video_edit",
    } <= names

    files_res = await mcp.call_tool("list_dropbox_videos", {"folder": "Video Edits/Raw"})
    assert json.loads(files_res.content[0].text)[0]["name"] == "raw.mp4"

    style_res = await mcp.call_tool(
        "analyze_reference_style",
        {"reference_dropbox_path": "Video Edits/References/ref.mp4", "name": "mcp-style"},
    )
    style_id = json.loads(style_res.content[0].text)["id"]

    edit_res = await mcp.call_tool(
        "create_video_edit",
        {
            "raw_dropbox_paths": ["Video Edits/Raw/raw.mp4"],
            "style_id": style_id,
            "instructions": "Word pop captions",
            "sync": True,
        },
    )
    edit_payload = json.loads(edit_res.content[0].text)
    assert edit_payload["status"] == "completed"

    rev_res = await mcp.call_tool(
        "revise_video_edit",
        {"job_id": edit_payload["id"], "feedback": "Tighten intro", "sync": True},
    )
    rev_payload = json.loads(rev_res.content[0].text)
    assert rev_payload["status"] == "completed"
    assert rev_payload["parent_job_id"] == edit_payload["id"]
