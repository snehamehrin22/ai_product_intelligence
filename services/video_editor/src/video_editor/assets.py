"""Parallel asset generation (Higgsfield Soul/Video + OpenAI fallback) and B-roll preparation."""

import base64
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, Optional, Protocol

import httpx
from openai import OpenAI

from .schemas import EditPlan
from .storage import DropboxClient

PHOTOREAL_SUFFIX = (
    "candid documentary photograph, natural light, shot on a 35mm lens, shallow depth of field, "
    "real skin and fabric texture, slightly imperfect framing, no text, no logos, no watermark"
)


class ImageGenerator(Protocol):
    """Protocol for generating cutaway card images."""

    def generate_portrait(self, prompt: str, out_path: Path) -> Path: ...


class VideoGenerator(Protocol):
    """Protocol for generating short vertical B-roll video clips."""

    def generate_broll_video(self, prompt: str, duration_s: float, out_path: Path) -> Path: ...


class OpenAIImageGenerator:
    """OpenAI portrait image generator using `gpt-image-2`."""

    def __init__(self, api_key: str, model: str = "gpt-image-2", client: object = None) -> None:
        if client is None and not api_key:
            raise RuntimeError("OPENAI_API_KEY is required for OpenAIImageGenerator")
        self._client = client or OpenAI(api_key=api_key)
        self.model = model

    def generate_portrait(self, prompt: str, out_path: Path) -> Path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        resp = self._client.images.generate(  # type: ignore[attr-defined]
            model=self.model,
            prompt=f"{prompt.strip().rstrip('.')}. {PHOTOREAL_SUFFIX}",
            size="1024x1536",
            quality="medium",
        )
        out_path.write_bytes(base64.b64decode(resp.data[0].b64_json))
        return out_path


def _extract_asset_url(payload: Dict[str, Any]) -> Optional[str]:
    """Extract the first output media URL from a Higgsfield completion payload."""
    if not isinstance(payload, dict):
        return None
    images = payload.get("images")
    if isinstance(images, list) and images and isinstance(images[0], dict) and images[0].get("url"):
        return str(images[0]["url"])
    videos = payload.get("videos")
    if isinstance(videos, list) and videos and isinstance(videos[0], dict) and videos[0].get("url"):
        return str(videos[0]["url"])
    video = payload.get("video")
    if isinstance(video, dict) and video.get("url"):
        return str(video["url"])
    output = payload.get("output")
    if isinstance(output, dict):
        nested = _extract_asset_url(output)
        if nested:
            return nested
    if isinstance(output, str) and output.startswith("http"):
        return output
    if isinstance(payload.get("url"), str) and str(payload["url"]).startswith("http"):
        return str(payload["url"])
    return None


class HiggsfieldAssetGenerator:
    """Unified Higgsfield REST API generator (`https://api.higgsfield.ai`) for images & B-roll video."""

    def __init__(
        self,
        *,
        hf_key: str = "",
        api_key_id: str = "",
        api_key_secret: str = "",
        base_url: str = "https://api.higgsfield.ai",
        image_model: str = "higgsfield-ai/soul/v2/standard",
        video_model: str = "kling-video/v2.6/pro/text-to-video",
        poll_interval_s: float = 2.0,
        timeout_s: float = 300.0,
        http_client: Optional[httpx.Client] = None,
    ) -> None:
        self._hf_key = hf_key.strip()
        self._api_key_id = api_key_id.strip()
        self._api_key_secret = api_key_secret.strip()
        self.base_url = base_url.rstrip("/")
        self.image_model = image_model
        self.video_model = video_model
        self.poll_interval_s = poll_interval_s
        self.timeout_s = timeout_s
        self._http_client = http_client

    def _auth_key(self) -> str:
        if self._hf_key:
            return self._hf_key
        if self._api_key_id and self._api_key_secret:
            return f"{self._api_key_id}:{self._api_key_secret}"
        raise RuntimeError(
            "HF_KEY or HF_API_KEY_ID + HF_API_KEY_SECRET required for Higgsfield"
        )

    def _submit_and_download(
        self,
        model_path: str,
        arguments: Dict[str, Any],
        out_path: Path,
    ) -> Path:
        auth_key = self._auth_key()
        headers = {
            "Authorization": f"Key {auth_key}",
            "Content-Type": "application/json",
            "Idempotency-Key": str(uuid.uuid4()),
        }
        submit_url = f"{self.base_url}/{model_path.lstrip('/')}"

        def _run(client: httpx.Client) -> Path:
            submit_resp = client.post(submit_url, headers=headers, json=arguments)
            submit_resp.raise_for_status()
            data: Dict[str, Any] = submit_resp.json()

            asset_url = _extract_asset_url(data)
            if not asset_url:
                request_id = data.get("request_id")
                status_url = data.get("status_url") or (
                    f"{self.base_url}/requests/{request_id}/status" if request_id else None
                )
                if not status_url:
                    raise RuntimeError(f"Higgsfield response missing request_id/status_url: {data}")

                deadline = time.monotonic() + self.timeout_s
                while True:
                    if time.monotonic() > deadline:
                        raise TimeoutError(f"Higgsfield request {request_id} timed out")
                    poll_resp = client.get(status_url, headers={"Authorization": f"Key {auth_key}"})
                    poll_resp.raise_for_status()
                    poll_data: Dict[str, Any] = poll_resp.json()
                    state = str(poll_data.get("status") or "").lower()
                    if state in ("completed", "succeeded"):
                        asset_url = _extract_asset_url(poll_data)
                        if not asset_url:
                            raise RuntimeError(f"Higgsfield completed without asset URL: {poll_data}")
                        break
                    if state in ("failed", "cancelled", "canceled", "error"):
                        raise RuntimeError(
                            f"Higgsfield request {request_id} failed: {poll_data.get('error') or poll_data}"
                        )
                    if self.poll_interval_s > 0:
                        time.sleep(self.poll_interval_s)

            dl_resp = client.get(asset_url, follow_redirects=True)
            dl_resp.raise_for_status()
            out_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = out_path.with_name(out_path.name + ".tmp")
            tmp.write_bytes(dl_resp.content)
            tmp.replace(out_path)
            return out_path

        if self._http_client is not None:
            return _run(self._http_client)
        with httpx.Client(timeout=60.0) as client:
            return _run(client)

    def generate_portrait(self, prompt: str, out_path: Path) -> Path:
        full_prompt = f"{prompt.strip().rstrip('.')}. {PHOTOREAL_SUFFIX}"
        return self._submit_and_download(
            self.image_model,
            {"prompt": full_prompt, "aspect_ratio": "9:16"},
            out_path,
        )

    def generate_broll_video(self, prompt: str, duration_s: float, out_path: Path) -> Path:
        clamped_duration = 5 if duration_s <= 6.5 else 10
        return self._submit_and_download(
            self.video_model,
            {
                "prompt": f"{prompt.strip().rstrip('.')}. Vertical 9:16 editorial B-roll, natural motion, photorealistic, no text, no watermark.",
                "aspect_ratio": "9:16",
                "duration": clamped_duration,
            },
            out_path,
        )


def prepare_card_assets(
    plan: EditPlan,
    assets_dir: Path,
    dropbox: DropboxClient,
    image_gen: ImageGenerator,
    video_gen: Optional[VideoGenerator] = None,
    max_workers: int = 4,
) -> tuple[EditPlan, Dict[str, Path]]:
    """Download supplied B-roll first; generate missing card images / B-roll clips in parallel."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    asset_files: Dict[str, Path] = {}
    updated_cards = list(plan.cutaway_cards)

    img_tasks: list[tuple[int, str, Path]] = []
    for idx, card in enumerate(updated_cards):
        # Register pre-staged collage tiles if already present locally
        for col_name in card.collage_filenames:
            if (assets_dir / col_name).exists():
                asset_files[col_name] = assets_dir / col_name
        # Download any collage Dropbox paths that aren't staged yet
        if card.collage_dropbox_paths and not card.collage_filenames:
            resolved_cols: list[str] = []
            for c_idx, col_path in enumerate(card.collage_dropbox_paths):
                ext = Path(col_path).suffix or ".jpg"
                fname = f"{card.id}_col_{c_idx + 1}{ext}"
                local = dropbox.download_to(col_path, assets_dir / fname)
                asset_files[fname] = local
                resolved_cols.append(fname)
            card = card.model_copy(update={"collage_filenames": resolved_cols})
            updated_cards[idx] = card

        if card.asset_filename and (assets_dir / card.asset_filename).exists():
            asset_files[card.asset_filename] = assets_dir / card.asset_filename
            continue
        if card.broll_dropbox_path:
            ext = Path(card.broll_dropbox_path).suffix or ".jpg"
            filename = f"{card.id}{ext}"
            local = dropbox.download_to(card.broll_dropbox_path, assets_dir / filename)
            asset_files[filename] = local
            updated_cards[idx] = card.model_copy(update={"asset_filename": filename})
        elif card.image_prompt and card.card_type in ("photo_card", "photo_fullbleed"):
            filename = f"{card.id}.png"
            out_path = assets_dir / filename
            img_tasks.append((idx, card.image_prompt, out_path))

    updated_broll = list(plan.broll_clips)
    vid_tasks: list[tuple[int, str, float, Path]] = []
    for idx, br in enumerate(updated_broll):
        if br.asset_filename and (assets_dir / br.asset_filename).exists():
            asset_files[br.asset_filename] = assets_dir / br.asset_filename
            continue
        if br.dropbox_path:
            ext = Path(br.dropbox_path).suffix or ".mp4"
            filename = f"{br.id}{ext}"
            local = dropbox.download_to(br.dropbox_path, assets_dir / filename)
            asset_files[filename] = local
            updated_broll[idx] = br.model_copy(update={"asset_filename": filename})
        elif br.video_prompt and video_gen is not None:
            filename = f"{br.id}.mp4"
            out_path = assets_dir / filename
            vid_tasks.append((idx, br.video_prompt, br.duration_s, out_path))

    total_tasks = len(img_tasks) + len(vid_tasks)
    if total_tasks:
        with ThreadPoolExecutor(max_workers=min(max_workers, total_tasks)) as pool:
            img_futures = [
                (idx, pool.submit(image_gen.generate_portrait, prompt, out_path))
                for idx, prompt, out_path in img_tasks
            ]
            vid_futures = [
                (
                    idx,
                    pool.submit(video_gen.generate_broll_video, prompt, dur, out_path),  # type: ignore[union-attr]
                )
                for idx, prompt, dur, out_path in vid_tasks
            ]
            for idx, fut in img_futures:
                local = fut.result()
                asset_files[local.name] = local
                updated_cards[idx] = updated_cards[idx].model_copy(
                    update={"asset_filename": local.name}
                )
            for idx, fut in vid_futures:
                local = fut.result()
                asset_files[local.name] = local
                updated_broll[idx] = updated_broll[idx].model_copy(
                    update={"asset_filename": local.name}
                )

    return (
        plan.model_copy(update={"cutaway_cards": updated_cards, "broll_clips": updated_broll}),
        asset_files,
    )
