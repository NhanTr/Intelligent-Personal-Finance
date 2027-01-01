"""Reading one sentence: amounts, days, periods, and what teaching may and may not change."""

from datetime import date

import pytest

from finance_ml.models import assistant as model
from finance_ml.models.assistant import (
    MEANINGS, SENTENCES, load_assistant, mask, read_amounts, read_day, read_note, read_period, read_sentences,
)

FRIDAY = date(2027, 1, 1)


@pytest.mark.parametrize(("text", "amount"), [
    ("ăn bún 45k", 45_000), ("45 nghìn", 45_000), ("600 ngàn", 600_000), ("199.000đ", 199_000), ("199000", 199_000),
    ("3.500.000 đồng", 3_500_000), ("1tr2", 1_200_000), ("1tr350", 1_350_000), ("2 triệu rưỡi", 2_500_000),
    ("1,5 triệu", 1_500_000), ("2 triệu 300 nghìn", 2_300_000), ("nửa triệu", 500_000), ("5 củ", 5_000_000),
    ("năm mươi nghìn", 50_000), ("một trăm hai mươi nghìn", 120_000), ("ba triệu", 3_000_000), ("hai trăm rưỡi", 250_000),
    ("4 trăm", 400_000), ("3 lít xăng 60k", 60_000), ("5/12 mua giày 890.000", 890_000), ("an bun 45k", 45_000),
])
def test_amounts(text, amount):
    found = read_amounts(text)
    assert [item.value for item in found] == [amount] and not found[0].assumed


def test_a_short_number_is_read_as_thousands_and_says_so():
    found = read_amounts("bữa trưa hết 40")
    assert (found[0].value, found[0].assumed) == (40_000, True)
    for text in ("chi tiêu tháng 12", "hôm nay thứ mấy", "top 3 khoản lớn", "ngày 30 chi bao nhiêu"):
        assert read_amounts(text) == [], text


@pytest.mark.parametrize(("text", "day"), [
    ("trưa nay ăn bún 45k", date(2027, 1, 1)), ("hôm qua đi grab", date(2026, 12, 31)), ("hôm kia", date(2026, 12, 30)),
    ("thứ hai đi siêu thị", date(2026, 12, 28)), ("thứ sáu", FRIDAY), ("chủ nhật đi chơi", date(2026, 12, 27)),
    ("chủ nhật tuần trước", date(2026, 12, 27)), ("5/12 mua giày", date(2026, 12, 5)), ("ngày 30 ăn tối", date(2026, 12, 30)),
    ("ngày 5 tháng 12", date(2026, 12, 5)), ("mua sách 2/1/2026", date(2026, 1, 2)), ("mai đóng tiền", date(2027, 1, 2)),
    ("mua cái này 50k", None), ("31/2 ăn bún", None), ("tháng này tiêu gì", None),
])
def test_days_are_the_latest_ones_that_passed(text, day):
    assert read_day(text, FRIDAY)[0] == day


def test_note_keeps_only_what_the_money_was_for():
    for text, note in (("trưa nay ăn bún 45k", "Ăn bún"), ("vừa trả 1 triệu 2 tiền nhà", "Trả tiền nhà"), ("bữa trưa hết 40", "Bữa trưa"),
                       ("chị hai cho 300k tiêu vặt", "Chị hai cho tiêu vặt"), ("hom qua di grab 38k", "Di grab"), ("50k", "")):
        assert read_note(text, FRIDAY) == note


@pytest.mark.parametrize(("text", "start", "end"), [
    ("tháng này ăn uống", date(2027, 1, 1), FRIDAY), ("ăn uống hết bao nhiêu", date(2027, 1, 1), FRIDAY),
    ("tháng trước", date(2026, 12, 1), date(2026, 12, 31)), ("tháng 11 chi bao nhiêu", date(2026, 11, 1), date(2026, 11, 30)),
    ("tuần này", date(2026, 12, 28), FRIDAY), ("tuần rồi", date(2026, 12, 21), date(2026, 12, 27)),
    ("7 ngày qua", date(2026, 12, 26), FRIDAY), ("hôm qua tiêu gì", date(2026, 12, 31), date(2026, 12, 31)),
    ("so với tháng trước có nhiều hơn không", date(2027, 1, 1), FRIDAY), ("món đắt nhất từng mua", None, FRIDAY),
])
def test_periods(text, start, end):
    period = read_period(text, FRIDAY)
    assert (period.start, period.end) == (start, end)


def test_month_to_date_is_compared_with_the_same_days_even_in_february():
    period = read_period("tháng này chi bao nhiêu", date(2026, 3, 31))
    assert period.previous == (date(2026, 2, 1), date(2026, 2, 28))


def test_published_model_matches_its_sentences_and_knows_every_meaning():
    loaded = load_assistant()
    rows = read_sentences()
    assert loaded is not None and {row["loai"] for row in rows} == set(MEANINGS)
    assert len({row["cau"] for row in rows}) == len(rows)
    # The sentence used to show learning must stay unknown, or the demonstration would be staged.
    assert not any("cháy túi" in row["cau"] for row in rows)
    assert loaded.understand("trưa nay ăn bún 45k").meaning == "expense"
    assert loaded.understand("mua tai nghe 1 triệu được không").meaning == "afford"
    unknown = loaded.understand("sắp cháy túi chưa")
    assert not unknown.sure and unknown.source == "shared" and len(unknown.ranked) == len(MEANINGS)
    assert not loaded.understand("???").sure
    assert not loaded.understand("thời tiết hôm nay thế nào").sure  # It never refuses on its own.


def test_teaching_one_sentence_helps_similar_ones_for_that_owner_only():
    loaded = load_assistant()
    own = {mask("sắp cháy túi chưa"): "left"}
    assert loaded.understand("sắp cháy túi chưa", own).source == "memory"
    similar = loaded.understand("cháy túi chưa ta", own)
    assert (similar.meaning, similar.sure, similar.source) == ("left", True, "personal")
    assert not loaded.understand("cháy túi chưa ta").sure
    again = loaded.understand("trưa nay ăn bún 45k", own)
    assert (again.meaning, again.source) == ("expense", "shared")


def test_harmful_teaching_is_remembered_but_does_not_change_other_sentences():
    loaded = load_assistant()
    wrong = {mask(row["cau"]): "unusual" for row in read_sentences() if row["loai"] == "balance" and row["dung_de"] == "mau"}
    assert loaded.personal(tuple(wrong.items())) is None
    assert loaded.understand("số dư hiện tại", wrong).meaning == "unusual"  # The owner's own choice always stands.
    for row in read_sentences():
        if row["dung_de"] == "doi_chieu":
            assert loaded.understand(row["cau"], wrong) == loaded.understand(row["cau"])


def test_a_changed_sentence_file_is_refused(tmp_path, monkeypatch):
    changed = tmp_path / "cau.csv"
    changed.write_bytes(SENTENCES.read_bytes() + "câu lạ,other,mau\n".encode())
    monkeypatch.setattr(model, "SENTENCES", changed)
    load_assistant.cache_clear()
    assert load_assistant() is None
    load_assistant.cache_clear()
