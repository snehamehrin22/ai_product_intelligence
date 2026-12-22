"""Print named events (with properties and flag summaries) from a capture JSONL.

Usage: python core/show_events.py data/<file>.jsonl [--all] [--hosts]
"""
import argparse
import json
from pathlib import Path


def _print_hosts(hosts_path: Path) -> None:
    if not hosts_path.exists():
        print(f"\n(no companion hosts file found at {hosts_path})")
        return
    rows = [json.loads(l) for l in hosts_path.read_text().splitlines() if l.strip()]
    tls_failed: dict[str, set[str]] = {}
    ignored: dict[str, set[str]] = {}
    websockets: dict[str, set[str]] = {}
    unknown: dict[str, set[str]] = {}

    for r in rows:
        step = r.get("step", "unmarked")
        host = r.get("host", "")
        status = r.get("status", "ok")
        if status == "tls_failed":
            tls_failed.setdefault(step, set()).add(host)
        elif status == "ignored":
            ignored.setdefault(step, set()).add(host)
        elif status == "websocket":
            websockets.setdefault(step, set()).add(host)
        elif not r.get("vendor"):
            unknown.setdefault(step, set()).add(host)

    print(f"\n=== Host summary ({hosts_path.name}, {len(rows)} rows) ===")
    for title, bucket in (
        ("TLS-pinned / failed", tls_failed),
        ("Ignored passthrough", ignored),
        ("WebSockets", websockets),
        ("Unknown third-party / proxy hosts", unknown),
    ):
        print(f"\n-- {title} --")
        if not bucket:
            print("  (none)")
            continue
        for step, hosts in bucket.items():
            print(f"  [{step}] {', '.join(sorted(hosts))}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--all", action="store_true", help="include request-only rows")
    parser.add_argument("--hosts", action="store_true", help="also summarize companion .hosts.jsonl")
    args = parser.parse_args()

    seen: set[tuple] = set()
    for line in args.path.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        has_flags = bool(r.get("response_summary"))
        if not r["event_names"] and not has_flags and not args.all:
            continue
        key = (
            r["step"],
            r["vendor"],
            tuple(r["event_names"]),
            r.get("frame_url", "").split("?")[0],
            bool(r.get("is_first_party_proxy")),
            has_flags,
        )
        if key in seen:
            continue
        seen.add(key)
        proxy_tag = " [1P-PROXY]" if r.get("is_first_party_proxy") else ""
        names = ", ".join(r["event_names"]) or ("(flags/config)" if has_flags else "(request)")
        print(f"[{r['step']}] {r['vendor']}{proxy_tag}: {names}")
        print(f"    page: {r['params'].get('dl', r.get('frame_url', ''))[:90]}")
        for k, v in r["params"].items():
            if k not in ("tid", "dl", "dt"):
                print(f"    {k} = {str(v)[:80]}")
        if r.get("response_summary"):
            print("    flags/config:")
            for k, v in r["response_summary"].items():
                print(f"      {k} = {str(v)[:100]}")

    if args.hosts:
        _print_hosts(args.path.with_suffix(".hosts.jsonl"))


if __name__ == "__main__":
    main()
