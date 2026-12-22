"""Public website funnel capture in headless Playwright."""
import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import BrowserContext, Page, sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.recorder import Recorder  # noqa: E402

PAYMENT_GUARD = re.compile(r"pay|purchase|place order|complete|confirm|subscribe", re.I)
DATA_DIR = ROOT / "data"


def click_by_text(page: Page, text: str) -> None:
    """Click the first visible element matching text, searching every frame."""
    if PAYMENT_GUARD.search(text):
        raise SystemExit(f"Refusing to click payment-like text: {text!r}")
    for attempt in range(2):
        if attempt == 1:
            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(1000)
        for frame in page.frames:
            loc = frame.get_by_text(text, exact=False).filter(visible=True).first
            try:
                loc.wait_for(state="visible", timeout=2000)
                loc.click(timeout=5000)
                return
            except Exception:
                continue
    print(f"  ! could not find clickable text {text!r}", file=sys.stderr)


def audit_storage(context: BrowserContext, page: Page, path: Path) -> None:
    """Save cookie and localStorage key names only (never values)."""
    now = time.time()
    cookies = [
        {
            "name": c["name"],
            "domain": c["domain"],
            "days": round((c["expires"] - now) / 86400) if c["expires"] > 0 else "session",
        }
        for c in context.cookies()
    ]
    local_keys = {}
    for frame in page.frames:
        try:
            keys = frame.evaluate("Object.keys(localStorage)")
        except Exception:
            continue
        if keys:
            local_keys[frame.url.split("?")[0]] = keys
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"cookies": cookies, "local_storage_keys": local_keys}, indent=2))


def decline_cookies(page: Page) -> None:
    """Open a cookie banner's Manage Settings, untick optional cookies, save."""
    for frame in page.frames:
        manage = frame.get_by_role("button", name=re.compile("manage settings", re.I)).first
        try:
            manage.wait_for(state="visible", timeout=2000)
        except Exception:
            continue
        manage.click()
        page.wait_for_timeout(800)
        for box in frame.locator("input[type=checkbox]:checked").all():
            try:
                box.uncheck(force=True, timeout=2000)
            except Exception:
                pass
        frame.get_by_role("button", name=re.compile("save settings", re.I)).first.click(timeout=3000)
        page.wait_for_timeout(1000)
        return
    print("  ! no cookie banner found", file=sys.stderr)


def run_step(page: Page, step: str) -> None:
    """Execute one step string against the page."""
    kind, _, arg = step.partition(":")
    if kind == "goto":
        page.goto(arg, wait_until="domcontentloaded", timeout=60000)
    elif kind == "click":
        click_by_text(page, arg)
    elif kind == "scroll":
        for _ in range(6):
            page.mouse.wheel(0, 900)
            page.wait_for_timeout(400)
    elif kind == "dismiss":
        page.keyboard.press("Escape")
        page.wait_for_timeout(500)
        close = page.locator("dialog[open] [aria-label*='lose' i], dialog[open] button:has-text('×')")
        if close.count():
            close.first.click(timeout=3000)
    elif kind == "decline_cookies":
        decline_cookies(page)
    elif kind == "wait":
        page.wait_for_timeout(int(float(arg) * 1000))
    else:
        raise SystemExit(f"Unknown step: {step!r}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("url")
    parser.add_argument("--step", action="append", default=[], help="repeatable")
    parser.add_argument("--headed", action="store_true", help="show the browser")
    parser.add_argument("--out", type=Path, help="JSONL output path")
    args = parser.parse_args()

    site_host = (urlparse(args.url).hostname or "site").lower()
    host_slug = re.sub(r"\W+", "_", site_host)
    out = args.out or DATA_DIR / f"web_{host_slug}_{datetime.now():%Y%m%d_%H%M%S}.jsonl"
    hosts_out = out.with_suffix(".hosts.jsonl")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=not args.headed)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        rec = Recorder(
            context,
            out,
            detect_first_party=True,
            capture_flags=True,
            redact=True,
            track_unknown_hosts=True,
            site_host=site_host,
            hosts_path=hosts_out,
        )
        page = context.new_page()
        rec.attach_page(page)

        rec.step = "load"
        page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(6000)
        for step in args.step:
            rec.step = step
            print(f"-> {step}")
            run_step(page, step)
            page.wait_for_timeout(3000)

        rec.save()
        rec.save_hosts()
        audit_storage(context, page, out.with_suffix(".storage.json"))
        browser.close()

    print(rec.summary())
    print(f"\n{len(rec.records)} analytics requests -> {out}")
    print(f"{len(rec.host_observations)} observed hosts -> {hosts_out}")


if __name__ == "__main__":
    main()
