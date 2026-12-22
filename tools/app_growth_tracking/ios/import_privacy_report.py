"""Import an iOS App Privacy Report NDJSON export into host JSONL."""
import argparse
import json
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from ios.privacy_report import parse_apple_privacy_report, summarize_privacy_report  # noqa: E402

DATA_DIR = ROOT / "data"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("ndjson", type=Path, help="Path to App_Privacy_Report_*.ndjson")
    parser.add_argument("--app", default=None, help="Case-insensitive bundleID substring filter")
    parser.add_argument("--out", type=Path, help="Output .hosts.jsonl path")
    args = parser.parse_args()

    text = args.ndjson.read_text(encoding="utf-8", errors="replace")
    observations = parse_apple_privacy_report(text, bundle_filter=args.app)

    slug = re.sub(r"\W+", "_", (args.app or "all").lower())
    out = args.out or DATA_DIR / f"ios_privacy_{slug}_{datetime.now():%Y%m%d_%H%M%S}.hosts.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for obs in observations:
            f.write(json.dumps(obs.model_dump()) + "\n")

    print(summarize_privacy_report(observations))
    print(f"\nSaved {len(observations)} rows -> {out}")


if __name__ == "__main__":
    main()
