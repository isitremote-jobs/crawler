"""Eligibility accuracy as a regression check, offline: the gold set scored on tests/data/eligibility_fixture.jsonl.

After a deliberate rule change, run `uv run python -m irw.accuracy --write-fixture` (refetches anything missing,
then rewrites the fixture) and raise EXACT_FLOOR if the score went up.
"""

from irw.accuracy import FIXTURE, GOLD, SNIPPET_CAP, evaluate, key, load_fixture, load_gold

EXACT_FLOOR = 191  # all-labels-right on the 201 gold jobs when the fixture was written


def _report():
    gold = load_gold(GOLD)
    inputs, was_right = load_fixture(FIXTURE)
    return gold, inputs, was_right, evaluate(gold, inputs)


def test_fixture_covers_gold_and_stays_compact():
    gold, inputs, _, _ = _report()
    assert {key(r) for r in gold} == set(inputs)
    assert all(len(p["description"]) <= SNIPPET_CAP for p in inputs.values())


def test_all_labels_right_does_not_drop():
    *_, rep = _report()
    assert rep["missing"] == 0
    assert rep["exact"] >= EXACT_FLOOR, f"all-labels-right fell to {rep['exact']}/{rep['scored']} (floor {EXACT_FLOOR})"


def test_no_previously_right_job_regresses():
    _, _, was_right, rep = _report()
    regressed = sorted(m["key"] for m in rep["misses"] if m["key"] in was_right)
    assert not regressed, f"previously right, now wrong: {regressed}"
