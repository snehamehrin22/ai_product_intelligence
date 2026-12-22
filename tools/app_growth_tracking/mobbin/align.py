"""Align Mobbin screens/flows with captured web, webapp, Android, and iOS events."""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import List, Sequence, Set

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.schemas import CapturedRequest, MobbinScreenRecord, ScreenEventLinkRecord  # noqa: E402

_STOPWORDS = frozenset({"the", "and", "for", "with", "screen", "view", "page", "app", "flow", "tab"})


def _tokenize(text: str) -> Set[str]:
    return {
        tok
        for tok in re.split(r"[^a-z0-9]+", (text or "").lower())
        if len(tok) >= 3 and tok not in _STOPWORDS
    }


def slugify_screen(flow_name: str, step_order: int, screen_title: str) -> str:
    """Build a stable capture step slug like `onboarding_01_welcome`."""
    flow_slug = re.sub(r"[^a-z0-9]+", "_", (flow_name or "flow").lower()).strip("_")
    title_slug = re.sub(r"[^a-z0-9]+", "_", (screen_title or "screen").lower()).strip("_")
    return f"{flow_slug}_{step_order:02d}_{title_slug}"[:64]


def generate_step_checklist(
    screens: Sequence[MobbinScreenRecord], mark_cmd: str = "android/mark.sh"
) -> str:
    """Return copy-paste mark commands matching each Mobbin screen slug."""
    lines = ["# Label each screen right before tapping into it:"]
    for s in sorted(screens, key=lambda x: (x.step_order, x.screen_slug)):
        lines.append(f'{mark_cmd} "{s.screen_slug}"   # {s.screen_title}')
    return "\n".join(lines)


def link_screens_to_events(
    screens: Sequence[MobbinScreenRecord],
    events: Sequence[CapturedRequest],
    surface: str,
) -> List[ScreenEventLinkRecord]:
    """Match Mobbin screens to captured analytics events (exact step label first, then token match)."""
    links: List[ScreenEventLinkRecord] = []
    seen: set[tuple[str, str, str, str]] = set()

    for screen in screens:
        screen_tokens = _tokenize(screen.screen_title) | _tokenize(screen.screen_slug)
        for ev in events:
            names = ev.event_names or []
            if not names:
                continue
            step_lower = (ev.step or "").lower()
            exact = step_lower == screen.screen_slug.lower()
            for name in names:
                key = (screen.mobbin_screen_id, surface, ev.vendor, name)
                if key in seen:
                    continue
                if exact:
                    seen.add(key)
                    links.append(
                        ScreenEventLinkRecord(
                            screen_slug=screen.screen_slug,
                            mobbin_screen_id=screen.mobbin_screen_id,
                            surface=surface,
                            step_label=ev.step,
                            vendor_key=ev.vendor,
                            event_name=name,
                            match_method="exact_step_label",
                            confidence=1.0,
                        )
                    )
                    continue

                ev_tokens = _tokenize(name) | _tokenize(ev.step)
                overlap = screen_tokens & ev_tokens
                # Helpful semantic aliases for common pre-login/home flows
                if not overlap:
                    if ("welcome" in screen_tokens or "onboarding" in screen_tokens) and name in (
                        "Application Installed",
                        "Application Opened",
                    ):
                        overlap = {"launch"}
                    elif ("signin" in screen_tokens or "login" in screen_tokens) and "start" in ev_tokens:
                        overlap = {"start"}
                if overlap:
                    seen.add(key)
                    links.append(
                        ScreenEventLinkRecord(
                            screen_slug=screen.screen_slug,
                            mobbin_screen_id=screen.mobbin_screen_id,
                            surface=surface,
                            step_label=ev.step,
                            vendor_key=ev.vendor,
                            event_name=name,
                            match_method="screen_name_match",
                            confidence=0.75,
                        )
                    )
    return links


def render_matrix_markdown(
    screens: Sequence[MobbinScreenRecord],
    links: Sequence[ScreenEventLinkRecord],
) -> str:
    """Render a unified Markdown table tying Mobbin screens to captured events."""
    by_screen: dict[str, list[ScreenEventLinkRecord]] = {}
    for link in links:
        by_screen.setdefault(link.mobbin_screen_id, []).append(link)

    lines = [
        "| Step | Mobbin Screen | Growth Tactics | Surface | Tracked Events | Match |",
        "|---|---|---|---|---|---|",
    ]
    for s in sorted(screens, key=lambda x: (x.step_order, x.screen_slug)):
        tactics = ", ".join(s.growth_tactics) or "—"
        title = f"[{s.screen_title}]({s.mobbin_url})" if s.mobbin_url else s.screen_title
        matches = by_screen.get(s.mobbin_screen_id, [])
        if not matches:
            lines.append(f"| {s.step_order} | {title} | {tactics} | — | (unmatched) | — |")
            continue
        by_surface: dict[str, list[ScreenEventLinkRecord]] = {}
        for m in matches:
            by_surface.setdefault(m.surface, []).append(m)
        for surface, items in sorted(by_surface.items()):
            ev_list = ", ".join(f"`{i.vendor_key}:{i.event_name}`" for i in items)
            methods = ", ".join(sorted({i.match_method for i in items}))
            lines.append(f"| {s.step_order} | {title} | {tactics} | {surface} | {ev_list} | {methods} |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("--screens", type=Path, required=True, help="JSON list of MobbinScreenRecord objects")
    parser.add_argument("--events", type=Path, required=True, help="Capture JSONL path")
    parser.add_argument("--surface", required=True, choices=["web", "webapp", "android", "ios"])
    parser.add_argument("--out", type=Path, help="Optional Markdown matrix output path")
    args = parser.parse_args()

    screens = [MobbinScreenRecord.model_validate(item) for item in json.loads(args.screens.read_text())]
    events = [
        CapturedRequest.model_validate(json.loads(line))
        for line in args.events.read_text().splitlines()
        if line.strip()
    ]
    links = link_screens_to_events(screens, events, args.surface)
    md = render_matrix_markdown(screens, links)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(md + "\n")
        print(f"Saved matrix ({len(links)} links) -> {args.out}")
    else:
        print(md)


if __name__ == "__main__":
    main()
