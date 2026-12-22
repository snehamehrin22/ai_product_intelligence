"""Interactive headed capture for logged-in webapps and SPAs."""
import argparse
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from core.recorder import Recorder  # noqa: E402
from web.capture_funnel import audit_storage  # noqa: E402

DATA_DIR = ROOT / "data"

AUTO_STEP_JS = """() => {
  const report = (label) => {
    try {
      if (window.__fc_step) window.__fc_step(label);
    } catch (_) {}
  };
  const emitRoute = () => report('route:' + (location.pathname || '/'));
  const origPush = history.pushState;
  history.pushState = function () {
    const ret = origPush.apply(this, arguments);
    emitRoute();
    return ret;
  };
  const origReplace = history.replaceState;
  history.replaceState = function () {
    const ret = origReplace.apply(this, arguments);
    emitRoute();
    return ret;
  };
  window.addEventListener('popstate', emitRoute);

  document.addEventListener('click', (e) => {
    const t = e.target;
    if (!t || typeof t.closest !== 'function') return;
    if (t.matches('input, textarea, select')) return;
    const el = t.closest('a, button, [role="button"], [role="tab"], [role="menuitem"]');
    if (!el) return;
    if (el.matches('input, textarea, select')) return;
    const raw = (el.getAttribute('aria-label') || el.innerText || '').trim();
    const cleaned = raw.replace(/\\s+/g, ' ').slice(0, 48);
    if (cleaned) report('click:' + cleaned);
  }, true);
}"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("url", help="Starting URL (e.g. https://cloud.ouraring.com)")
    parser.add_argument("--profile", required=True, help="Persistent profile name under data/profiles/")
    parser.add_argument("--out", type=Path, help="JSONL output path")
    parser.add_argument("--no-redact", action="store_true", help="Disable PII/token/biometric redaction")
    args = parser.parse_args()

    host = (urlparse(args.url).hostname or "webapp").lower()
    slug = re.sub(r"\W+", "_", host)
    profile_slug = re.sub(r"[^\w-]+", "_", args.profile)
    out = args.out or DATA_DIR / f"webapp_{slug}_{datetime.now():%Y%m%d_%H%M%S}.jsonl"
    hosts_out = out.with_suffix(".hosts.jsonl")
    storage_out = out.with_suffix(".storage.json")
    profile_dir = DATA_DIR / "profiles" / profile_slug
    profile_dir.mkdir(parents=True, exist_ok=True)

    state = {"manual": False, "quit": False, "closed": False}

    def stdin_loop(rec: Recorder) -> None:
        while not state["quit"] and not state["closed"]:
            try:
                line = sys.stdin.readline()
            except Exception:
                break
            if not line:
                break
            text = line.strip()
            if not text:
                continue
            if text.lower() in ("q", "quit", "exit"):
                state["quit"] = True
                print("[capture] stopping...")
                break
            if text.lower() == "auto":
                state["manual"] = False
                print("[step] -> auto-tagging resumed")
            else:
                state["manual"] = True
                rec.step = text
                print(f"[step] -> {text}")

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(profile_dir),
            headless=False,
            viewport={"width": 1440, "height": 900},
        )
        rec = Recorder(
            context,
            out,
            detect_first_party=True,
            capture_flags=True,
            redact=not args.no_redact,
            track_unknown_hosts=True,
            site_host=host,
            hosts_path=hosts_out,
        )
        rec.step = "load"

        def on_auto_step(_source: object, label: str) -> None:
            if not state["manual"] and isinstance(label, str) and label.strip():
                rec.step = label.strip()[:80]

        context.expose_binding("__fc_step", on_auto_step)
        context.add_init_script(AUTO_STEP_JS)
        context.on("page", lambda pg: rec.attach_page(pg))

        page = context.pages[0] if context.pages else context.new_page()
        rec.attach_page(page)
        context.on("close", lambda: state.__setitem__("closed", True))

        print(f"Profile: {profile_dir}")
        print(f"Logging: {out}")
        print(f"Hosts:   {hosts_out}")
        print("Type a Mobbin screen label + Enter to pin it, 'auto' to resume, 'q' to save and exit.")

        thread = threading.Thread(target=stdin_loop, args=(rec,), daemon=True)
        thread.start()

        try:
            page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
            while not state["quit"] and not state["closed"]:
                if not context.pages:
                    break
                try:
                    page.wait_for_timeout(500)
                except Exception:
                    time.sleep(0.5)
        except KeyboardInterrupt:
            print("\n[capture] interrupted; saving...")
        finally:
            rec.save()
            rec.save_hosts()
            if not state["closed"]:
                try:
                    if context.pages:
                        audit_storage(context, context.pages[0], storage_out)
                except Exception:
                    pass
                try:
                    context.close()
                except Exception:
                    pass

    proxies = sum(1 for r in rec.records if r.is_first_party_proxy)
    flags = sum(1 for r in rec.records if r.response_summary)
    unknown_hosts = sorted({h.host for h in rec.host_observations if not h.vendor})
    print(rec.summary())
    print(f"\nSaved {len(rec.records)} analytics requests -> {out}")
    print(f"  first-party proxies:   {proxies}")
    print(f"  flag/config responses: {flags}")
    print(f"  observed hosts:        {len(rec.host_observations)} ({len(unknown_hosts)} unknown) -> {hosts_out}")


if __name__ == "__main__":
    main()
