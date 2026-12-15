"""The acceptance gate must reject missing, skipped and duplicate receipts."""

import pytest

from scripts.ci.run_acceptance import MANDATORY_CASES, mandatory_cases_pass


def cases():
    return [{"test_ref": ref, "state": "passed"} for ref in sorted(MANDATORY_CASES)]


def test_all_mandatory_cases_must_pass():
    assert mandatory_cases_pass(cases())


@pytest.mark.parametrize("state", ["failed", "skipped", "error"])
def test_no_mandatory_failure_or_skip_can_pass(state):
    evidence = cases()
    evidence[0]["state"] = state
    assert not mandatory_cases_pass(evidence)


def test_filtered_empty_and_duplicate_suites_cannot_pass():
    evidence = cases()
    assert not mandatory_cases_pass([])
    assert not mandatory_cases_pass(evidence[1:])
    assert not mandatory_cases_pass(evidence + [evidence[0]])
