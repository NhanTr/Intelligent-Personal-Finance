"""The presentation account is rebuilt safely and always ends with something to show."""

from collections import Counter
from datetime import date
import sqlite3
import sys

import pytest

from scripts.seed_showcase import EVERYDAY, MONTHLY, first_day, main, purchases, replaceable


@pytest.mark.parametrize("today", [date(2027, 1, 1), date(2027, 1, 31), date(2027, 3, 1), date(2027, 6, 15)])
def test_four_full_months_are_ready_on_any_presentation_day(today):
    rows = purchases(today, 2027)
    assert rows == purchases(today, 2027) == sorted(rows)
    assert rows[0][0].date() >= first_day(today) and rows[-1][0].date() == today
    months = Counter(row[0].strftime("%Y-%m") for row in rows if row[1] == "Tiền thuê nhà")
    assert sum(count == 1 for count in months.values()) >= 4
    assert all(row[4] > 0 for row in rows)
    assert {row[1] for row in rows} >= {"Sửa xe máy", "Phí phòng tập", "Shop Minh Anh", "Lương tháng"}


def test_wording_belongs_to_one_category():
    assert len({name for name, *_ in EVERYDAY + MONTHLY}) == len(EVERYDAY) + len(MONTHLY)


def test_a_database_from_elsewhere_is_never_replaced(tmp_path, monkeypatch, capsys):
    other = tmp_path / "personal.sqlite3"
    with sqlite3.connect(other) as conn:
        conn.execute("CREATE TABLE users(user_id TEXT)")
        conn.execute("INSERT INTO users VALUES ('real-person')")
    conn.close()
    before = other.read_bytes()
    assert not replaceable(other)
    monkeypatch.setattr(sys, "argv", ["seed_showcase.py", "--database", str(other), "--reset"])
    with pytest.raises(SystemExit):
        main()
    assert "left untouched" in capsys.readouterr().err and other.read_bytes() == before
