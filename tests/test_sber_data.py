"""The public Sber card payments used for spending rhythm and alert validation. No download needed."""
from datetime import date
from pathlib import Path
import sys

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import prepare_sber_data as sber
from finance_ml.recurring import stable_wording
from finance_ml.schema import EXPENSE_CATEGORIES


def payments(*rows):
    return pd.DataFrame(rows, columns=["client_id", "trans_date", "small_group", "amount_rur"])


def test_every_group_has_one_known_category():
    listed = [group for groups in sber.GROUPS.values() for group in groups]
    assert len(listed) == len(set(listed)) and set(listed) <= set(range(204))
    assert set(sber.GROUPS) <= set(EXPENSE_CATEGORIES)


def test_group_names_stay_different_for_the_bill_rule():
    assert len({stable_wording(sber.group_name(group)) for group in range(204)}) == 204


def test_payments_get_real_dates_categories_and_only_the_asked_customers():
    frame = payments((105, 66, 1, 20.0), (105, 0, 64, 90.0), (105, 3, 45, 500.0), (105, 4, 26, 7.0), (212, 1, 1, 5.0))
    debits = sber.to_debits(frame, (5,))
    assert debits["account_id"].unique().tolist() == [105]
    assert debits["date"].dt.date.tolist() == [date(2017, 1, 1), date(2017, 1, 5), date(2017, 3, 8)]
    assert debits["category"].tolist() == ["utilities", "other", "food"]  # Buying currency is not spending.
    assert debits["essential"].tolist() == [True, False, True]


def test_calendar_is_checked_against_flower_sales():
    flowers = [(1, 66, sber.FLOWERS, 1.0)] * 3 + [(1, 431, sber.FLOWERS, 1.0)] * 3
    assert list(sber.check_calendar(payments(*flowers, (1, 200, sber.FLOWERS, 1.0))).values()) == [date(2017, 3, 8), date(2018, 3, 8)]
    with pytest.raises(SystemExit):
        sber.check_calendar(payments(*flowers, *[(1, 200, sber.FLOWERS, 1.0)] * 9))


def test_rhythm_check_and_final_people_never_overlap():
    from train_alerts_vietnam import PEOPLE as alert_people
    from validate_vietnam import PEOPLE, RHYTHM

    used = [RHYTHM, PEOPLE["check"]["sber"], PEOPLE["final"]["sber"]]
    assert len(set().union(*used)) == sum(map(len, used))
    for dataset in ("sber", "berka"):
        assert set(alert_people["check"][dataset]).isdisjoint(alert_people["final"][dataset])
    assert PEOPLE["check"]["seed"] != PEOPLE["final"]["seed"]
