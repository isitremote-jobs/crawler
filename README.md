# IsItRemote crawler

The crawler behind [isitremote.com](https://isitremote.com). It reads public job-board APIs (Greenhouse, Lever,
Ashby, Workable, SmartRecruiters, Recruitee, Personio, Teamtailor, Workday, BambooHR and others) and labels every
job: remote, hybrid or on-site, who can apply from which country, level, role, employment type and salary.

Public posting APIs only. Never LinkedIn, Indeed or Glassdoor. Requests are paced per host and send a User-Agent
with a contact URL.

## Layout

- `worker/irw/fetchers.py`, `worker/irw/sources/`: one fetcher per job-board API, all returning one `Posting` shape.
- `worker/irw/eligibility.py`: remote and country/region eligibility rules with confidence.
- `worker/irw/facts.py`: level, role family, employment type, salary, job-location country.
- `worker/irw/crawl.py`: the crawl CLI. `freshness.py` checks the crawl kept up, `logos.py` and `logos_wiki.py`
  find company logos, `reseed.py` validates new boards.

## Run

```bash
cd worker
uv sync
mkdir -p data/seed && curl -sL -o data/seed/boards.csv https://raw.githubusercontent.com/storesignalhq/ats-job-boards/main/boards.csv
uv run pytest -q && uv run ruff check irw tests
uv run python -m irw.crawl --dry-run --limit 200   # fetch and classify, write nothing
```

Seed boards: [storesignalhq/ats-job-boards](https://github.com/storesignalhq/ats-job-boards) (CC BY 4.0).

This repository is published so its scheduled runs are visible. The code is not licensed for reuse.
