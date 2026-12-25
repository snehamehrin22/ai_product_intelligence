from types import SimpleNamespace

import pytest

from taste_studio.storage import DropboxAPIMediaStorage, LocalDropboxMediaStorage, normalize_ig_ref_path


def test_normalize_ig_ref_path_variants():
    assert normalize_ig_ref_path("Reels/alice/clip.mp4") == "Reels/alice/clip.mp4"
    assert normalize_ig_ref_path("Instagram Reference/Reels/alice/clip.mp4") == "Reels/alice/clip.mp4"
    assert normalize_ig_ref_path("/Sneha Mehrin/Instagram Reference/Reels/alice/clip.mp4") == "Reels/alice/clip.mp4"


@pytest.mark.parametrize("bad", ["", "../secret.mp4", "Reels/../../etc/passwd"])
def test_normalize_ig_ref_path_blocks_traversal(bad: str):
    with pytest.raises(ValueError):
        normalize_ig_ref_path(bad)


def test_local_dropbox_save_list_and_read(tmp_path):
    store = LocalDropboxMediaStorage(local_root=tmp_path)
    saved = store.save("Reels/alice/2026-12-01_abc.mp4", b"video-bytes")
    assert saved == "Instagram Reference/Reels/alice/2026-12-01_abc.mp4"
    assert store.read_bytes("/Sneha Mehrin/Instagram Reference/Reels/alice/2026-12-01_abc.mp4") == b"video-bytes"
    assert store.resolve_local_path("Reels/alice/2026-12-01_abc.mp4") is not None
    entries = store.list_folder("Reels/alice")
    assert len(entries) == 1
    assert entries[0].media_type == "video"
    assert store.delete("Reels/alice/2026-12-01_abc.mp4") is True
    assert store.delete("Reels/alice/2026-12-01_abc.mp4") is False
    assert store.exists("Reels/alice/2026-12-01_abc.mp4") is False


class _FakeDropboxSDK:
    def __init__(self) -> None:
        self.temp_link_calls = 0
        self.deleted_paths: list[str] = []

    def files_get_temporary_link(self, remote_path: str):
        self.temp_link_calls += 1
        return SimpleNamespace(link=f"https://dl.dropbox.test{remote_path}")

    def files_delete_v2(self, remote_path: str):
        self.deleted_paths.append(remote_path)


def test_dropbox_api_caches_temporary_link():
    sdk = _FakeDropboxSDK()
    store = DropboxAPIMediaStorage(app_key="k", app_secret="s", refresh_token="r", client=sdk)
    u1 = store.get_temporary_link("Reels/alice/clip.mp4")
    u2 = store.get_temporary_link("/Sneha Mehrin/Instagram Reference/Reels/alice/clip.mp4")
    assert u1 == u2
    assert sdk.temp_link_calls == 1
    assert store.delete("Reels/alice/clip.mp4") is True
    assert sdk.deleted_paths == ["/Sneha Mehrin/Instagram Reference/Reels/alice/clip.mp4"]
