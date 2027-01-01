from datetime import date

import numpy as np
import pytest

from finance_ml.data import vietnam
from finance_ml.data.population import DAILY_COLUMNS
from finance_ml.schema import EXPENSE_CATEGORIES

START = date(2025, 1, 6)


@pytest.mark.parametrize("table, groups", [("6.10", ("all", *vietnam.AREAS)), ("6.14", ("all", *vietnam.QUINTILES))])
def test_survey_items_add_up_to_the_published_total(table, groups):
    for group in groups:
        # Published numbers are rounded to 100 VND.
        assert vietnam.blocks(table, group).sum() == pytest.approx(vietnam.survey()[table, group, "total"] * 1000, abs=600)


def test_known_numbers_from_the_book():
    survey = vietnam.survey()
    assert survey["6.14", "quintile_1", "total"] == 1464.9
    assert survey["6.14", "quintile_5", "education"] == 353.0
    assert survey["6.10", "urban", "food_drink"] == 1709.9
    assert survey["6.25", "all", "health_over_10_percent"] == 9.0


def test_group_budgets_keep_both_published_margins():
    budgets = vietnam.budgets()
    assert tuple(budgets) == vietnam.GROUPS
    for area in vietnam.AREAS:
        rows = np.array([budgets[f"{area}/{quintile}"] for quintile in vietnam.QUINTILES])
        assert rows.min() > 0
        assert rows.sum(axis=1) == pytest.approx([vietnam.survey()["6.7", f"{area}/{q}", "total"] * 1000 for q in vietnam.QUINTILES])
        wanted = vietnam.blocks("6.10", area)
        assert rows.sum(axis=0) / rows.sum() == pytest.approx(wanted / wanted.sum(), abs=1e-6)


def test_poorer_groups_spend_a_larger_part_on_food():
    for area in vietnam.AREAS:
        food = [vietnam.budgets()[f"{area}/{q}"][0] / vietnam.budgets()[f"{area}/{q}"].sum() for q in vietnam.QUINTILES]
        assert food[0] > food[-1]


def test_sample_people_match_their_group_and_the_app_format():
    daily, payments = vietnam.simulate_vietnam(5, 20, 182, START)
    assert list(daily.columns) == DAILY_COLUMNS
    assert len(payments) == 200 and len(daily) == 200 * 182
    for group, budget in vietnam.budgets().items():
        own = daily[daily["user_id"].str.startswith(f"vn_{group.replace('/quintile_', '_')}_")]
        assert own["total_expense_vnd"].sum() / 20 / 182 * vietnam.DAYS_PER_MONTH == pytest.approx(budget.sum(), rel=0.01)
    for user, own in payments.items():
        assert all(p.category in EXPENSE_CATEGORIES and p.amount >= 1000 and p.amount % 1000 == 0 for p in own)
        assert sum(p.amount for p in own) == pytest.approx(daily.loc[daily["user_id"] == user, "total_expense_vnd"].sum())


def test_same_seed_gives_the_same_people():
    first, again, other = (vietnam.simulate_vietnam(seed, 2, 60, START)[0] for seed in (5, 5, 6))
    assert first.equals(again)
    assert not first["total_expense_vnd"].equals(other["total_expense_vnd"])


def test_rhythm_file_holds_only_aggregates():
    rhythm = vietnam.rhythm()
    assert rhythm["customers"] > 1000
    assert "customer_id" not in str(rhythm) and "account_id" not in str(rhythm)
    assert sum(kind["share"] for kind in rhythm["kinds"].values()) == pytest.approx(1, abs=0.001)
