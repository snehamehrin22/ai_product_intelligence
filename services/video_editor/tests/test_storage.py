"""Tests for Dropbox storage backends and path safety."""

from pathlib import Path

import pytest

from video_editor.storage import LocalDropboxClient, normalize_rel_path


def test_normalize_strips_logical_root_and_blocks_traversal() -> None:
    assert (
        normalize_rel_path("Sneha Mehrin/Video Edits/Raw/clip.mp4")
        == "Video Edits/Raw/clip.mp4"
    )
    with pytest.raises(ValueError):
        normalize_rel_path("../etc/passwd")
    with pytest.raises(ValueError):
        normalize_rel_path("Video Edits/../../secret.txt")


def test_local_dropbox_roundtrip_and_hash(tmp_path: Path) -> None:
    dbx = LocalDropboxClient(local_root=tmp_path, logical_root="Sneha Mehrin")
    saved = dbx.upload_bytes("Video Edits/Raw/demo.mp4", b"hello-video")
    assert saved == "Sneha Mehrin/Video Edits/Raw/demo.mp4"
    assert dbx.exists("Video Edits/Raw/demo.mp4")
    assert dbx.read_bytes("Video Edits/Raw/demo.mp4") == b"hello-video"
    h1 = dbx.file_hash("Video Edits/Raw/demo.mp4")
    assert len(h1) == 64

    entries = dbx.list_files("Video Edits/Raw")
    assert [e.name for e in entries] == ["demo.mp4"]
