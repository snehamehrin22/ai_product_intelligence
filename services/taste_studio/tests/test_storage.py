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
    def __init__(self, block_temp_link: bool = False) -> None:
        self.temp_link_calls = 0
        self.download_calls = 0
        self.deleted_paths: list[str] = []
        self.block_temp_link = block_temp_link
        self.payloads: dict[str, bytes] = {
            "/Sneha Mehrin/Instagram Reference/Reels/alice/clip.mp4": b"A" * 100,
            "/Sneha Mehrin/Instagram Reference/Reels/alice/other.mp4": b"B" * 100,
        }

    def files_get_temporary_link(self, remote_path: str):
        self.temp_link_calls += 1
        if self.block_temp_link:
            raise RuntimeError("GetTemporaryLinkError('not_allowed', None)")
        return SimpleNamespace(link=f"https://dl.dropbox.test{remote_path}")

    def files_download_to_file(self, dest_path: str, remote_path: str):
        from pathlib import Path

        self.download_calls += 1
        Path(dest_path).write_bytes(self.payloads[remote_path])

    def files_delete_v2(self, remote_path: str):
        self.deleted_paths.append(remote_path)


def test_dropbox_api_caches_temporary_link_and_disk_proxy(tmp_path):
    sdk = _FakeDropboxSDK()
    store = DropboxAPIMediaStorage(
        app_key="k",
        app_secret="s",
        refresh_token="r",
        client=sdk,
        cache_dir=tmp_path / "cache",
        max_cache_bytes=150,
    )
    u1 = store.get_temporary_link("Reels/alice/clip.mp4")
    u2 = store.get_temporary_link("/Sneha Mehrin/Instagram Reference/Reels/alice/clip.mp4")
    assert u1 == u2
    assert sdk.temp_link_calls == 1

    # Disk proxy downloads once, serves cache on second call
    p1 = store.ensure_local_file("Reels/alice/clip.mp4")
    p2 = store.ensure_local_file("/Sneha Mehrin/Instagram Reference/Reels/alice/clip.mp4")
    assert p1 == p2 and p1.read_bytes() == b"A" * 100
    assert sdk.download_calls == 1

    # Downloading second file exceeding max_cache_bytes=150 evicts the first
    p_other = store.ensure_local_file("Reels/alice/other.mp4")
    assert p_other.exists()
    assert not p1.exists()

    # Delete removes remote file and invalidates local cache
    assert store.delete("Reels/alice/other.mp4") is True
    assert not p_other.exists()
    assert sdk.deleted_paths == ["/Sneha Mehrin/Instagram Reference/Reels/alice/other.mp4"]


def test_dropbox_api_temp_link_not_allowed_returns_none():
    sdk = _FakeDropboxSDK(block_temp_link=True)
    store = DropboxAPIMediaStorage(app_key="k", app_secret="s", refresh_token="r", client=sdk)
    assert store.get_temporary_link("Reels/alice/clip.mp4") is None
