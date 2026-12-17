"""Base protocol for pluggable video rendering backends."""

from pathlib import Path
from typing import Dict, Protocol, Sequence

from .schemas import EditPlan, RenderResult


class RenderBackend(Protocol):
    """Protocol implemented by Remotion and FFmpeg+Pillow video renderers."""

    def render(
        self,
        plan: EditPlan,
        source_videos: Sequence[Path],
        asset_files: Dict[str, Path],
        work_dir: Path,
        output_mp4: Path,
    ) -> RenderResult: ...
