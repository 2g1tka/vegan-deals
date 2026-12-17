"""
Refresh the stores that refuse GitHub's servers from this PC and push the new
docs/data/deals.json. GitHub Actions keeps updating the other stores.

Refreshed here: REWE (always blocked on GitHub) plus every store the latest
GitHub run could not update (status not "ok", or only carried-over deals).

    .venv\\Scripts\\python.exe local_update.py            # refresh + commit + push
    .venv\\Scripts\\python.exe local_update.py --dry-run  # refresh only, no git changes

Meant to run from Windows Task Scheduler a while after the GitHub run
(Mon + Thu). Output goes to output/local_update.log.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = "docs/data/deals.json"
ALWAYS = ["rewe"]  # refuses GitHub's servers
LOG = ROOT / "output" / "local_update.log"


def log(msg: str) -> None:
    line = f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    LOG.parent.mkdir(exist_ok=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
    res = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if check and res.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed:\n{res.stdout}{res.stderr}")
    return res


def stores_to_refresh() -> list[str]:
    try:
        data = json.loads((ROOT / DATA).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ALWAYS
    failed = [s["store_id"] for s in data.get("stores", [])
              if s.get("status") != "ok" or s.get("stale")]
    return list(dict.fromkeys(ALWAYS + failed))


def refresh(stores: list[str]) -> dict:
    """Run the scraper for `stores`; returns their status entries from deals.json."""
    res = subprocess.run([sys.executable, "main.py", "--stores", *stores, "--no-archive"],
                         cwd=ROOT, capture_output=True, text=True, encoding="utf-8")
    for line in (res.stdout + res.stderr).strip().splitlines():
        log("  " + line)
    data = json.loads((ROOT / DATA).read_text(encoding="utf-8"))
    return {s["store_id"]: s for s in data["stores"] if s["store_id"] in stores}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="don't pull, commit or push")
    args = ap.parse_args()

    log(f"--- local update ({'dry run' if args.dry_run else 'live'})")
    if not args.dry_run:
        if git("status", "--porcelain", "--", DATA).stdout.strip():
            log(f"{DATA} has uncommitted changes - not touching it. Commit or discard them first.")
            return 1
        git("pull", "--rebase", "--autostash", "--quiet")

    for attempt in (1, 2):
        wanted = stores_to_refresh()
        log("refreshing: " + ", ".join(wanted))
        stores = refresh(wanted)
        fresh = [sid for sid, s in stores.items() if s["status"] == "ok"]
        if not fresh:
            msgs = "; ".join(f"{sid}: {s.get('message') or s['status']}" for sid, s in stores.items())
            log(f"no store refreshed ({msgs}) - nothing to push")
            if not args.dry_run:
                git("checkout", "--", DATA)
            return 1
        log("refreshed: " + ", ".join(f"{sid} ({stores[sid]['deals_found']} deals)" for sid in fresh))
        if args.dry_run:
            log("dry run - leaving the changed deals.json uncommitted")
            return 0
        if not git("status", "--porcelain", "--", DATA).stdout.strip():
            log("deals.json unchanged - nothing to push")
            return 0

        git("add", "--", DATA)
        git("commit", "--quiet", "-m",
            f"chore: update {', '.join(stores[s]['store'] for s in fresh)} deals from local run "
            f"({datetime.now():%Y-%m-%d})", "--", DATA)
        if git("push", "--quiet", check=False).returncode == 0:
            log("pushed")
            return 0
        # Someone (usually the GitHub workflow) pushed meanwhile: drop our commit,
        # take theirs, and redo the refresh on top of it.
        log("push rejected - pulling the newer data and trying again")
        git("reset", "--quiet", "--keep", "HEAD~1")  # --keep: other local edits survive
        git("pull", "--rebase", "--autostash", "--quiet")
    log("giving up after 2 attempts")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # make sure Task Scheduler runs leave a trace
        log(f"error: {e}")
        sys.exit(1)
