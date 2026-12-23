"""One-off: fill jobs.states for open remote jobs from their location line (descriptions aren't stored; the next crawl
adds rules found in the text). Usage: uv run python -m irw.backfill_states [--dry-run] [--from=ID]"""

from __future__ import annotations

import sys
import time
from collections import Counter

import httpx

from irw.crawl import load_env
from irw.us_states import us_states


def main() -> None:
    dry = "--dry-run" in sys.argv
    env = load_env()
    key = env["SUPABASE_PUBLISHABLE_KEY"]
    h = {"apikey": key, "Authorization": f"Bearer {key}"}
    url = env["SUPABASE_URL"]
    last = int(next((a.split('=')[1] for a in sys.argv if a.startswith('--from=')), 0))
    seen, stats, batch = 0, Counter(), []

    def flush() -> None:
        if dry or not batch:
            batch.clear()
            return
        for _ in range(5):
            try:
                r = httpx.post(f"{url}/rest/v1/rpc/set_states", headers=h, timeout=120,
                               json={"p_secret": env["INGEST_SECRET"], "p_rows": batch})
            except httpx.HTTPError:  # timeouts: the update is idempotent, so just try again
                time.sleep(5)
                continue
            if r.status_code == 200:
                stats["updated"] += r.json()
                break
            time.sleep(5)
        else:
            raise SystemExit(f"set_states failed after 5 tries (last id {last})")
        batch.clear()

    while True:
        try:
            r = httpx.get(f"{url}/rest/v1/jobs", headers=h, timeout=60, params={
                "select": "id,location,allowed,worldwide,states", "closed_at": "is.null", "workplace": "eq.3",
                "id": f"gt.{last}", "order": "id", "limit": "500"})
        except httpx.HTTPError:
            time.sleep(3)
            continue
        if r.status_code != 200:
            time.sleep(3)
            continue
        rows = r.json()
        if not rows:
            break
        last = rows[-1]["id"]
        for x in rows:
            seen += 1
            allowed = set(x["allowed"] or [])
            s = None if x["worldwide"] else us_states(x["location"] or "", "", allowed)
            stats["limited" if s else "open"] += "US" in allowed
            if s != x["states"]:
                batch.append({"id": x["id"], "states": s})
        if len(batch) >= 500:
            flush()
    flush()
    print({"remote_rows": seen, **stats, "dry_run": dry})


if __name__ == "__main__":
    main()
