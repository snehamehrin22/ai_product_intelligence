"""Parallel asset generation (`gpt-image-2`) and B-roll preparation for cutaway cards."""

import base64
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Dict, Protocol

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


def prepare_card_assets(
    plan: EditPlan,
    assets_dir: Path,
    dropbox: DropboxClient,
    image_gen: ImageGenerator,
    max_workers: int = 4,
) -> tuple[EditPlan, Dict[str, Path]]:
    """Download supplied B-roll or generate missing card images in parallel."""
    assets_dir.mkdir(parents=True, exist_ok=True)
    asset_files: Dict[str, Path] = {}
    updated_cards = list(plan.cutaway_cards)

    # First resolve user-supplied B-roll paths
    gen_tasks: list[tuple[int, str, Path]] = []
    for idx, card in enumerate(updated_cards):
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
            gen_tasks.append((idx, card.image_prompt, out_path))

    updated_broll = list(plan.broll_clips)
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

    if gen_tasks:
        with ThreadPoolExecutor(max_workers=min(max_workers, len(gen_tasks))) as pool:
            futures = [
                (idx, out_path, pool.submit(image_gen.generate_portrait, prompt, out_path))
                for idx, prompt, out_path in gen_tasks
            ]
            for idx, out_path, fut in futures:
                local = fut.result()
                asset_files[local.name] = local
                updated_cards[idx] = updated_cards[idx].model_copy(
                    update={"asset_filename": local.name}
                )

    return (
        plan.model_copy(update={"cutaway_cards": updated_cards, "broll_clips": updated_broll}),
        asset_files,
    )
