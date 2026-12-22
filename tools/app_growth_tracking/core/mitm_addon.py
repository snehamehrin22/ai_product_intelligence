"""mitmdump entrypoint: `mitmdump -s core/mitm_addon.py`."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from core.mitm_logger import build_from_env  # noqa: E402

addons = [build_from_env()]
