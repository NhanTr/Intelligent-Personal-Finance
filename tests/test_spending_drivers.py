"""F2.1 checks on synthetic ledgers only."""
from datetime import date
from pathlib import Path
import json

import pytest

from finance_api.spending_drivers import analyse, change, signal, windows


@pytest.mark.parametrize("year,count", [(2024, 29), (2026, 28)])
def test_short_february_and_new_year(year, count):
    assert windows(date(year, 3, 31), None)[2:] == (count, [])
    assert windows(date(year, 1, 1), None)[:3] == (date(year-1, 12, 1), date(year, 1, 1), 1)


def test_frequency_and_amount_exact():
    rows = lambda values: [dict(amount_vnd=x, needs_review=False) for x in values]
    before, after = rows([90_000]*21+[240_000]), rows([100_000]*25+[355_000])
    result = change(before, after, [])
    assert (result["frequency_vnd"], result["average_effect_vnd"]) == (413252, 311748)
    assert change([], after, [])["change_percent"] is None
    assert change(before, [], [])["frequency_vnd"] is None
    for a, b in [(before, after), (after, before), (before, before), (rows([2**53-1]*3), after)]:
        result = change(a, b, [])
        assert result["delta_vnd"] == result["frequency_vnd"] + result["average_effect_vnd"]


def test_cold_start_and_mad():
    for history in ([], [10]*6, [5, 15, 30, 40, 20]):
        assert signal(100, 1, history).level == "insufficient"
    assert signal(1000, 1001, [1, 2, 3, 4, 5, 6]).level == "normal"


def test_shared_offline_case():
    case = json.loads((Path(__file__).parents[1]/"mobile/test/fixtures/drivers.json").read_text())
    rows = [dict(transaction_id=e["id"], amount_vnd=e["amount"], timestamp=e["date"], category="food",
                 needs_review=False, note=e.get("note"), provider_content=None) for e in case]
    report = analyse(date(2026, 7, 5), date(2026, 1, 1), rows, "1")
    assert (report.summary.delta_vnd, report.summary.frequency_vnd, report.summary.average_effect_vnd) == (305000, 121250, 183750)
    assert report.summary.anomaly.level == "unusual"
    assert report.drivers[0].evidence[0].service == "GrabFood"
    assert report.drivers[0].evidence[0].current_ids == ["g"]


def test_only_explicit_evidence():
    rows = [dict(transaction_id=str(i), amount_vnd=100, timestamp="2026-07-01", category="food",
                 needs_review=i == 4, note=note, provider_content=bank)
            for i, (note, bank) in enumerate([("chuyển tiền", ""), ("", "SHOPEE FOOD"),
                                             ("grab", ""), ("GrabFood", "befood"), ("GrabFood", "")])]
    r = analyse(date(2026,7,1), None, rows, "0")
    assert not r.comparison_ready
    assert r.summary.pending_count == 1
    assert {e.service: e.current_ids for e in r.drivers[0].evidence} == {None:["0","2","3","4"], "ShopeeFood":["1"]}
