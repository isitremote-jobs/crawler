"""Score the eligibility classifier against the hand-labelled gold set.

    uv run python -m irw.accuracy                 # fetch missing inputs (cached in data/gold_cache/), score
    uv run python -m irw.accuracy --offline       # score only what is cached
    uv run python -m irw.accuracy --misses 25     # longer list of worst misses
    uv run python -m irw.accuracy --offline --write-fixture   # refresh tests/data/eligibility_fixture.jsonl

Gold rows live in ``tests/data/eligibility_gold.jsonl``: one job per line with the TRUE labels read from the posting
(``gold.workplace`` 0 unknown / 1 onsite / 2 hybrid / 3 remote, ``gold.worldwide``, ``gold.allowed`` ISO-2 codes with
regions expanded as ``eligibility.REGIONS`` does). The classifier is re-run on exactly what the crawler sees: the
board is fetched with the crawler's own fetcher and the posting's title, location, description and ATS hints are
passed through ``crawl.to_row``. "Can apply from X" is true only for a remote job that is worldwide or lists X.

CI needs no network: ``--write-fixture`` writes ``tests/data/eligibility_fixture.jsonl``, one row per gold job with
the classifier inputs only (title, location, ATS hints) and, instead of the description, the few short snippets the
eligibility rules actually match on (at most ``SNIPPET_CAP`` chars per job). Each row is checked to classify exactly
as the full posting does, and carries ``was_right`` so ``tests/test_accuracy_fixture.py`` can fail on any regression.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
from collections import defaultdict
from dataclasses import asdict, fields
from pathlib import Path
from typing import Any

from irw import eligibility as el
from irw.crawl import UA, load_boards, merge_duplicates, to_row
from irw.fetchers import FETCHERS, Board, Posting
from irw.sources.http import HttpClient

ROOT = Path(__file__).resolve().parent.parent
GOLD = ROOT / "tests" / "data" / "eligibility_gold.jsonl"
CACHE = ROOT / "data" / "gold_cache"
SEED = ROOT / "data" / "seed" / "boards.csv"
COUNTRIES = ("IN", "US", "GB", "DE", "PH", "BR", "NG")
WORKPLACES = {0: "unknown", 1: "onsite", 2: "hybrid", 3: "remote"}
POSTING_FIELDS = {f.name for f in fields(Posting)}
FIXTURE = ROOT / "tests" / "data" / "eligibility_fixture.jsonl"
SNIPPET_CAP = 300  # chars of description text kept per job in the fixture (never the full description)
# Inputs ``classify`` reads besides the description; everything else in a Posting is irrelevant to eligibility.
FIXTURE_FIELDS = ("ext_id", "title", "location", "workplace_hint", "remote_hint", "always_remote", "allowed_hint")


def key(row: dict[str, Any]) -> str:
    return f"{row['ats']}:{row['token']}:{row['ext_id']}"


def load_gold(path: Path = GOLD) -> list[dict[str, Any]]:
    rows = []
    for n, line in enumerate(path.read_text().splitlines(), 1):
        if not line.strip():
            continue
        r = json.loads(line)
        g = r.get("gold") or {}
        if not all(k in r for k in ("ats", "token", "ext_id")) or g.get("workplace") not in WORKPLACES:
            raise ValueError(f"{path.name}:{n}: needs ats, token, ext_id and gold.workplace 0-3")
        if not isinstance(g.get("worldwide"), bool) or not isinstance(g.get("allowed"), list):
            raise ValueError(f"{path.name}:{n}: gold.worldwide must be bool and gold.allowed a list")
        rows.append(r)
    return rows


# ------------------------------------------------------------------ inputs (fetched with the crawler's fetchers)
def _cache_file(ats: str, token: str, cache: Path) -> Path:
    return cache / ats / f"{token.replace('/', '_')}.json"


def load_cached(rows: list[dict[str, Any]], cache: Path = CACHE) -> dict[str, dict[str, Any] | None]:
    """key -> posting dict (None = the board no longer lists this job)."""
    out: dict[str, dict[str, Any] | None] = {}
    for (ats, token), group in _by_board(rows).items():
        f = _cache_file(ats, token, cache)
        if not f.exists():
            continue
        data = json.loads(f.read_text())
        for r in group:
            if r["ext_id"] in data:
                out[key(r)] = data[r["ext_id"]]
    return out


def _by_board(rows: list[dict[str, Any]]) -> dict[tuple[str, str], list[dict[str, Any]]]:
    by: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by[(r["ats"], r["token"])].append(r)
    return by


def fetch_missing(rows: list[dict[str, Any]], cache: Path = CACHE, seed: Path = SEED) -> None:
    """Fetch each board that has an uncached gold job, once, politely (1 req/s per host), and cache its gold jobs."""
    have = load_cached(rows, cache)
    todo = {b: g for b, g in _by_board(rows).items() if any(key(r) not in have for r in g)}
    if not todo:
        return
    seeds = {(b.ats, b.slug): b for b in load_boards(seed)} if seed.exists() else {}
    print(f"fetching {len(todo)} boards…")
    for (ats, token), found in asyncio.run(_fetch(todo, seeds)).items():
        f = _cache_file(ats, token, cache)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(found))


async def _fetch(todo: dict[tuple[str, str], list[dict[str, Any]]],
                 seeds: dict[tuple[str, str], Board]) -> dict[tuple[str, str], dict[str, Any]]:
    http = HttpClient(timeout=30, retries=2, user_agent=UA, min_interval_seconds=1.0,
                      host_groups={"jobs.personio.de": "personio", "jobs.personio.com": "personio"})
    sem = asyncio.Semaphore(4)
    out: dict[tuple[str, str], dict[str, Any]] = {}

    async def one(ats: str, token: str, group: list[dict[str, Any]]) -> None:
        b = seeds.get((ats, token))
        if b is None or ats not in FETCHERS:
            print(f"  skip {ats}:{token}: not in seed list")
            return
        async with sem:
            try:
                res = await FETCHERS[ats](http, b)
            except Exception as exc:  # noqa: BLE001 - one dead board must not stop the run
                print(f"  fail {ats}:{token}: {exc}"[:160])
                return
        want = {r["ext_id"] for r in group}
        out[(ats, token)] = {str(p.ext_id): {k: v for k, v in asdict(p).items() if k in POSTING_FIELDS}
                             for p in merge_duplicates(res.postings) if str(p.ext_id) in want}

    await asyncio.gather(*(one(a, t, g) for (a, t), g in todo.items()))
    await http.close()
    return out


# ------------------------------------------------------------------ scoring
def predict(row: dict[str, Any], posting: dict[str, Any]) -> dict[str, Any]:
    p = Posting(**{k: v for k, v in posting.items() if k in POSTING_FIELDS})
    out = to_row(p, Board(ats=row["ats"], slug=row["token"], company=row.get("company") or row["token"], api_url="", board_url=""))
    if out is None:
        return {"workplace": 0, "worldwide": False, "allowed": []}
    return {"workplace": out["workplace"], "worldwide": bool(out["worldwide"]) and out["workplace"] == 3,
            "allowed": out["allowed"] or []}


def can_apply(labels: dict[str, Any], country: str) -> bool:
    return labels["workplace"] == 3 and (labels["worldwide"] or country in labels["allowed"])


def _pr(tp: int, fp: int, fn: int) -> tuple[float | None, float | None]:
    return (tp / (tp + fp) if tp + fp else None, tp / (tp + fn) if tp + fn else None)


def evaluate(gold_rows: list[dict[str, Any]], inputs: dict[str, dict[str, Any] | None]) -> dict[str, Any]:
    """Precision/recall per class plus the worst misses. Rows without inputs are counted as ``missing``."""
    pairs = []
    for r in gold_rows:
        posting = inputs.get(key(r))
        if posting:
            pairs.append((r, r["gold"], predict(r, posting)))
    classes: dict[str, tuple[int, int, int]] = {}

    def add(name: str, gold_flags: list[bool], pred_flags: list[bool]) -> None:
        tp = sum(g and p for g, p in zip(gold_flags, pred_flags, strict=True))
        fp = sum(p and not g for g, p in zip(gold_flags, pred_flags, strict=True))
        fn = sum(g and not p for g, p in zip(gold_flags, pred_flags, strict=True))
        classes[name] = (tp, fp, fn)

    for code, name in WORKPLACES.items():
        add(f"workplace={name}", [g["workplace"] == code for _, g, _ in pairs], [p["workplace"] == code for _, _, p in pairs])
    add("worldwide=yes", [g["worldwide"] for _, g, _ in pairs], [p["worldwide"] for _, _, p in pairs])
    add("worldwide=no", [not g["worldwide"] for _, g, _ in pairs], [not p["worldwide"] for _, _, p in pairs])
    for c in COUNTRIES:
        add(f"can apply from {c}", [can_apply(g, c) for _, g, _ in pairs], [can_apply(p, c) for _, _, p in pairs])

    misses = []
    for r, g, p in pairs:
        wrong_c = [c for c in COUNTRIES if can_apply(g, c) != can_apply(p, c)]
        score = (3 if p["worldwide"] and not g["worldwide"] else 0) + (2 if g["workplace"] != p["workplace"] else 0) + len(wrong_c)
        if score:
            misses.append({"score": score, "key": key(r), "title": r.get("title", ""), "location": r.get("location", ""),
                           "gold": g, "pred": p, "countries": wrong_c})
    misses.sort(key=lambda m: -m["score"])
    exact = sum(1 for _, g, p in pairs if g["workplace"] == p["workplace"]
                and all(can_apply(g, c) == can_apply(p, c) for c in COUNTRIES))
    return {"scored": len(pairs), "missing": len(gold_rows) - len(pairs), "exact": exact,
            "classes": {k: {"tp": tp, "fp": fp, "fn": fn, "precision": _pr(tp, fp, fn)[0], "recall": _pr(tp, fp, fn)[1]}
                        for k, (tp, fp, fn) in classes.items()},
            "misses": misses}


# ------------------------------------------------------------------ offline fixture for CI
# (regex, chars kept before, chars kept after) for every rule ``eligibility.classify`` runs on the description.
_BODY_RULES = (
    (el.NOT_REMOTE, 10, 10), (el.RESTRICT, 10, 10), (el.RESTRICT_ONLY, 40, 5), (el.WORLDWIDE_BODY, 60, 45),
    (el.TIMEZONE_US, 5, 5), (el.TIMEZONE_EU, 5, 5), (el.US_ONLY, 5, 35), (el.VISA, 0, 0), (el.NO_VISA, 0, 0),
    (re.compile(r"\b(?:fully|100%) remote\b|\bthis (?:is a|role is) remote\b", re.IGNORECASE), 0, 0),
    (el.HYBRID_BODY, 0, 0), (el.OFFICE_DAYS, 0, 0), (el.REMOTE_OPTION, 0, 0), (el.JOB_ANYWHERE, 60, 40),
    (el.REMOTE, 60, 40),
)


def _verdict(posting: dict[str, Any]) -> tuple[Any, ...]:
    e = el.classify(title=str(posting.get("title") or "").strip(), location=str(posting.get("location") or ""),
                    description=str(posting.get("description") or ""),
                    workplace_hint="remote" if posting.get("always_remote") else posting.get("workplace_hint"),
                    remote_hint=posting.get("remote_hint"))
    return e.workplace, e.worldwide, sorted(e.countries), sorted(e.regions), e.timezone


def snippets(posting: dict[str, Any], cap: int = SNIPPET_CAP) -> str | None:
    """The shortest set of description snippets (joined by newlines) that ``classify`` reads exactly like the full
    description, or None if no set within ``cap`` chars does. Windows go round every rule match."""
    body = str(posting.get("description") or "")[:6000]
    want = _verdict(posting)
    spans: list[list[int]] = []
    for rx, before, after in _BODY_RULES:
        for m in rx.finditer(body):
            spans.append([max(0, m.start() - before), min(len(body), m.end() + after)])
    spans.sort()
    merged: list[list[int]] = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    parts = [body[a:b].strip() for a, b in merged]

    def same(ps: list[str]) -> bool:
        return _verdict({**posting, "description": "\n".join(ps)}) == want

    if not same(parts):
        parts = []  # the windows misread together (rare): fall back to what the verdict needs, if anything
        if not same(parts):
            return None
    # Keep every window (so guards like "25 days a year from anywhere" stay tested) unless over the cap: then drop
    # windows the verdict doesn't need, longest first.
    for p in sorted(parts, key=len, reverse=True):
        if len("\n".join(parts)) <= cap:
            break
        rest = [x for x in parts if x is not p]
        if same(rest):
            parts = rest
    text = "\n".join(parts)
    return text if len(text) <= cap else None


def build_fixture(rows: list[dict[str, Any]], inputs: dict[str, dict[str, Any] | None]) -> tuple[list[dict[str, Any]], list[str]]:
    """Fixture rows for every gold job with cached inputs, plus the keys that could not be reduced faithfully."""
    right = {key(r) for r in rows} - {m["key"] for m in evaluate(rows, inputs)["misses"]}
    out, bad = [], []
    for r in rows:
        posting = inputs.get(key(r))
        if not posting:
            continue
        text = snippets(posting)
        if text is None:
            bad.append(key(r))
            continue
        out.append({"ats": r["ats"], "token": r["token"], **{k: posting.get(k) for k in FIXTURE_FIELDS},
                    "snippets": text, "was_right": key(r) in right})
    return out, bad


def load_fixture(path: Path = FIXTURE) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """key -> posting dict for ``evaluate``, and the keys that were right when the fixture was written."""
    inputs, right = {}, set()
    for line in path.read_text().splitlines():
        if line.strip():
            f = json.loads(line)
            k = f"{f['ats']}:{f['token']}:{f['ext_id']}"
            inputs[k] = {**{x: f.get(x) for x in FIXTURE_FIELDS}, "url": "https://fixture.invalid/", "description": f["snippets"]}
            if f["was_right"]:
                right.add(k)
    return inputs, right


def _fmt(x: float | None) -> str:
    return "  -  " if x is None else f"{x:5.2f}"


def print_report(rep: dict[str, Any], n_misses: int) -> None:
    print(f"scored {rep['scored']} (missing inputs: {rep['missing']}), all-labels-right {rep['exact']}/{rep['scored']}")
    print(f"{'class':24} {'prec':>5} {'rec':>5}   tp  fp  fn")
    for name, c in rep["classes"].items():
        print(f"{name:24} {_fmt(c['precision'])} {_fmt(c['recall'])}  {c['tp']:3} {c['fp']:3} {c['fn']:3}")
    print(f"\nworst misses ({len(rep['misses'])} rows wrong somewhere):")
    for m in rep["misses"][:n_misses]:
        g, p = m["gold"], m["pred"]
        print(f"  [{m['score']}] {m['key']}\n      {m['title'][:70]} | {m['location'][:60]}\n"
              f"      gold wp={g['workplace']} ww={g['worldwide']} {','.join(g['allowed'][:8])}"
              f"  pred wp={p['workplace']} ww={p['worldwide']} {','.join(p['allowed'][:8])}  off for {','.join(m['countries'])}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Eligibility accuracy on the gold set")
    ap.add_argument("--gold", default=str(GOLD))
    ap.add_argument("--offline", action="store_true", help="use cached inputs only")
    ap.add_argument("--misses", type=int, default=15)
    ap.add_argument("--json", action="store_true", help="print the full report as JSON")
    ap.add_argument("--write-fixture", action="store_true", help=f"rewrite {FIXTURE.relative_to(ROOT)} from the cache")
    args = ap.parse_args(argv)
    rows = load_gold(Path(args.gold))
    if not args.offline:
        fetch_missing(rows)
    inputs = load_cached(rows)
    if args.write_fixture:
        fix, bad = build_fixture(rows, inputs)
        FIXTURE.write_text("".join(json.dumps(f, ensure_ascii=False) + "\n" for f in fix))
        print(f"wrote {len(fix)} rows to {FIXTURE.relative_to(ROOT)} ({sum(f['was_right'] for f in fix)} right)"
              + (f"; could not reduce {len(bad)}: {', '.join(bad)}" if bad else ""))
    rep = evaluate(rows, inputs)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print_report(rep, args.misses)


if __name__ == "__main__":
    main()
