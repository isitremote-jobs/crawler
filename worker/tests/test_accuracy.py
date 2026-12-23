from irw.accuracy import GOLD, evaluate, key, load_gold
from irw.eligibility import classify


def test_gold_file_parses():
    rows = load_gold(GOLD)
    assert len(rows) >= 150
    assert len({key(r) for r in rows}) == len(rows)
    for r in rows:
        g = r["gold"]
        assert len(r["evidence"].split()) <= 21
        assert all(len(c) == 2 and c.isupper() for c in g["allowed"])
        if g["worldwide"] or g["workplace"] != 3:
            assert g["allowed"] == []


def _row(ext_id, wp, ww, allowed):
    return {"ats": "greenhouse", "token": "acme", "ext_id": ext_id, "title": ext_id, "location": "",
            "gold": {"workplace": wp, "worldwide": ww, "allowed": allowed}}


def _posting(ext_id, location, description="", hint=None):
    return {"ext_id": ext_id, "title": "Engineer", "url": "https://example.com/" + ext_id, "location": location,
            "description": description, "workplace_hint": hint}


def test_scorer_on_fixture_rows():
    gold = [_row("a", 3, True, []), _row("b", 3, False, ["US"]), _row("c", 1, False, [])]
    inputs = {
        "greenhouse:acme:a": _posting("a", "Remote (Anywhere)"),           # right: worldwide
        "greenhouse:acme:b": _posting("b", "Remote", "Work from anywhere in the world!"),  # wrong: says worldwide
        "greenhouse:acme:c": _posting("c", "Berlin, Germany", hint="onsite"),  # right: on-site
    }
    rep = evaluate(gold, inputs)
    assert rep["scored"] == 3 and rep["missing"] == 0 and rep["exact"] == 2
    ww = rep["classes"]["worldwide=yes"]
    assert (ww["tp"], ww["fp"], ww["fn"]) == (1, 1, 0) and ww["precision"] == 0.5 and ww["recall"] == 1.0
    us = rep["classes"]["can apply from US"]
    assert (us["tp"], us["fp"], us["fn"]) == (2, 0, 0)
    india = rep["classes"]["can apply from IN"]
    assert (india["tp"], india["fp"]) == (1, 1)
    assert [m["key"] for m in rep["misses"]] == ["greenhouse:acme:b"]
    assert evaluate(gold, {})["missing"] == 3


# Rule fixes found with the gold set (job 9730 and friends).
def test_us_state_name_location_is_us_not_worldwide():
    e = classify(title="1099 Telemedicine Nurse Practitioner", location="Virginia", workplace_hint="remote",
                 description="Fully Remote: Work from anywhere in the U.S.")
    assert not e.worldwide and e.allowed() == {"US"}


def test_new_mexico_is_not_mexico():
    e = classify(title="Consultant", location="Remote, Santa Fe, New Mexico, United States", remote_hint=True)
    assert e.allowed() == {"US"}


def test_anywhere_in_a_region_narrows():
    e = classify(title="DevOps", location="Remote", description="Fully remote setup, work from anywhere in Europe.")
    assert not e.worldwide and e.eligible("DE") is True and e.eligible("IN") is False


def test_workation_perk_is_not_worldwide():
    e = classify(title="QA", location="Cairo; Amman", workplace_hint="remote",
                 description="Spend up to 25 days per year working from anywhere in the world!")
    assert not e.worldwide


def test_us_only_terms_beat_anywhere():
    e = classify(title="Vehicle Operations", location="Anywhere",
                 description="The person hired must therefore either be a U.S. person as defined by ITAR.")
    assert not e.worldwide and e.allowed() == {"US"}
    e = classify(title="Dermatologist", location="Remote", description="This is a remote, 1099 (contractor) position.")
    assert e.allowed() == {"US"}


def test_region_in_title_when_location_is_global():
    e = classify(title="Staff Product Engineer, Backend (LATAM)", location="Remote - Global", workplace_hint="remote")
    assert not e.worldwide and e.eligible("BR") is True and e.eligible("IN") is False
