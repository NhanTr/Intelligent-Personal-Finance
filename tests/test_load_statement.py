"""The statement loader, on an invented statement: every name, number and code here is made up."""

from datetime import date
import os
import re
import sqlite3
import sys
import zipfile

import pytest

from scripts import load_statement as loader
from scripts.load_statement import StatementError, bank_line, hide_people, interval, read_labels, read_statement, replay, score, write_labels

ME, LAN, TUAN = "LE VAN MAU", "TRAN THI BICH LAN", "PHAM VAN TUAN"
SEND = f"MBCT {ME} chuyen tien D 2AAAAAA/123456"
# (day, time, debit, credit, content, other side)
LINES = [
    ("01/04/2026", "08:00:00", 50_000, 0, SEND, LAN),
    ("01/04/2026", "09:00:00", 0, 2_000_000, f"CUSTOMER {TUAN} chuyen tien. TU: {TUAN}", TUAN),
    ("02/04/2026", "08:00:00", 60_000, 0, SEND, "QUAN COM BA SAU NGUYEN VAN TAM"),
    ("02/04/2026", "09:00:00", 200_000, 0, "MOMO-CASHIN-0900000001-OQCIabCDefGh-100000000001", "CONG TY CO PHAN DICH VU DI DONG TRUC TUYEN"),
    ("03/04/2026", "08:00:00", 70_000, 0, SEND, TUAN),
    ("03/04/2026", "09:00:00", 55_000, 0, SEND, LAN),
    ("04/04/2026", "08:00:00", 90_000, 0, f"{ME} qua sinh nhat bi mat zxw chuyen tien", LAN),
    ("05/04/2026", "08:00:00", 100_000, 0, f"{ME} chuyen tien", ME),
    ("05/04/2026", "09:00:00", 0, 1_000, "Tra lai tien gui, so TK: 0900000001-20260405", ""),
]


def book(path, lines=LINES, closing=None, total_out=None):
    """The smallest file with the same layout as an MB statement."""
    balance, rows = 500_000, [["Số dư đầu kỳ/ Opening balance: 500,000 VND"], ["Ngày giao dịch", "", "", "Nợ", "Có"]]
    for day, clock, out, into, content, other in lines:
        balance += into - out
        # One reference repeats, as it does in real statements.
        rows.append([f"{day} {clock}", day, "FT26000000000001", f"{out:,}" if out else "", f"{into:,}" if into else "", f"{balance:,}", content, other])
    rows.append(["Cộng phát sinh trong kỳ / Total", "", "", f"{total_out or sum(line[2] for line in lines):,}", f"{sum(line[3] for line in lines):,}"])
    rows.append([f"Số dư cuối kỳ / Closing balance: {balance if closing is None else closing:,} VND"])
    cells = [text for row in rows for text in row]
    space = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
    shared = "".join(f"<si><t>{text}</t></si>" for text in cells)
    sheet, index = "", 0
    for number, row in enumerate(rows, 1):
        sheet += f'<row r="{number}">'
        for column, _ in enumerate(row):
            sheet += f'<c r="{"ABCDEFGH"[column]}{number}" t="s"><v>{index}</v></c>'
            index += 1
        sheet += "</row>"
    with zipfile.ZipFile(path, "w") as file:
        file.writestr("xl/sharedStrings.xml", f"<sst {space}>{shared}</sst>")
        file.writestr("xl/worksheets/sheet1.xml", f"<worksheet {space}><sheetData>{sheet}</sheetData></worksheet>")
    return path


@pytest.fixture
def statement(tmp_path):
    return read_statement(book(tmp_path / "statement.xlsx"))


def test_a_statement_is_read_exactly_or_refused(tmp_path, statement):
    assert (statement.opening, statement.closing, len(statement.rows)) == (500_000, 1_876_000, 9)
    assert [row.kind for row in statement.rows[:2]] == ["expense", "income"]
    assert len({row.provider_id for row in statement.rows}) == 9  # the shared reference does not merge two payments
    with pytest.raises(StatementError):
        read_statement(book(tmp_path / "closing.xlsx", closing=1))
    with pytest.raises(StatementError):
        read_statement(book(tmp_path / "total.xlsx", total_out=7))


def test_sepay_has_no_payee_and_the_comparison_adds_it(statement):
    assert bank_line(statement.rows[1], False) == f"{TUAN} chuyen tien"
    assert bank_line(statement.rows[0], True).endswith(f". DEN: {LAN}")
    assert bank_line(statement.rows[8], True) == statement.rows[8].content


def test_people_messages_and_numbers_are_hidden_but_the_meaning_stays(statement):
    lines, dropped = hide_people(statement.rows)
    shown = "\n".join(lines)
    for secret in (*ME.split(), "BICH", "TUAN", "TAM", "mat", "zxw", "0900000001", "123456"):
        assert not re.search(rf"\b{secret}\b", shown, re.IGNORECASE), secret
    assert lines[0] == lines[5] == "CHUYEN TIEN. DEN: CA NHAN 01"
    assert lines[1] == "CHUYEN TIEN. TU: CA NHAN 02" and lines[4] == "CHUYEN TIEN. DEN: CA NHAN 02"
    assert lines[2] == "CHUYEN TIEN. DEN: QUAN COM BA SAU" and lines[3] == "MOMO-CASHIN"
    assert lines[6] == "CHUYEN TIEN ***. DEN: CA NHAN 01" and dropped == 1
    assert lines[7] == f"CHUYEN TIEN. DEN: {loader.OWNER}"


def test_label_file_is_never_overwritten_and_never_guesses(tmp_path, statement):
    path = tmp_path / "labels.csv"
    assert write_labels(path, statement) == 8
    with pytest.raises(FileExistsError):
        write_labels(path, statement)
    assert read_labels(path, statement) == {4: ("transfer", True)}  # only the wallet top-up, as agreed
    text = path.read_text(encoding="utf-8-sig")
    assert text.splitlines()[-1].startswith("GD-0004")
    filled = re.sub(r"(GD-0001,.*),,", r"\1,an uong,", re.sub(r"(GD-0005,.*),,", r"\1,khong_nho,", text))
    path.write_text(filled.replace(",", ";"), encoding="utf-8-sig")  # Excel may save with semicolons
    assert read_labels(path, statement) == {1: ("food", False), 4: ("transfer", True), 5: (loader.UNKNOWN, False)}
    path.write_text(filled.replace("an uong", "linh tinh"), encoding="utf-8")
    with pytest.raises(StatementError, match="linh tinh"):
        read_labels(path, statement)
    path.write_text(filled.replace("an uong", "Học tập"), encoding="utf-8")  # a natural name for Giáo dục
    assert read_labels(path, statement)[1] == ("education", False)
    renamed = loader.Counter()
    path.write_text(re.sub(r"(,vào,.*),,", r"\1,Ăn uống,", filled.replace("an uong", "Trả nợ")), encoding="utf-8")
    answers = read_labels(path, statement, renamed)
    incoming = [row.number for row in statement.rows if row.kind == "income"]
    assert answers[1] == ("other", False) and all(answers[number][0] == "other" for number in incoming)
    assert renamed == {"tiền ra 'Trả nợ' → Khác": 1, "tiền vào 'Ăn uống' → Khác": len(incoming)}
    path.write_text(filled.replace("an uong", "Đầu tư"), encoding="utf-8")
    assert read_labels(path, statement)[1] == ("transfer", False)  # still the owner's money
    path.write_text(filled.replace("an uong", "Lương"), encoding="utf-8")
    with pytest.raises(StatementError, match="tiền ra chỉ nhận Ăn uống"):
        read_labels(path, statement)
    path.write_text(filled.replace("50000", "51000"), encoding="utf-8")
    with pytest.raises(StatementError, match="không khớp"):
        read_labels(path, statement)


def test_replay_learns_by_payee_and_ends_with_the_statement_balance(tmp_path, statement):
    target = tmp_path / "evidence.sqlite3"
    lines, _ = hide_people(statement.rows)
    labels = {1: ("food", False), 3: ("food", False), 4: ("transfer", True), 5: ("housing", False), 6: ("food", False), 8: ("transfer", False)}
    settings = {name: value for name, value in os.environ.items() if name.startswith("FINANCE_")}
    decisions = replay(target, statement, lines, loader.OWNER, labels, "test-password")["decisions"]
    assert {name: value for name, value in os.environ.items() if name.startswith("FINANCE_")} == settings  # later tests, or any other caller, keep their own settings
    assert decisions[1]["needs_review"]
    assert decisions[6]["source"] == "memory" and decisions[6]["category"] == "food"  # the same person as the first payment
    assert decisions[5]["needs_review"]  # someone else, with the same wording
    assert decisions[4]["reason"] == "wallet_topup" and decisions[4]["category"] == "transfer"
    assert decisions[8]["reason"] == "own_name" and decisions[8]["needs_review"]
    with sqlite3.connect(target) as conn:
        saved = dict(conn.execute("SELECT amount_vnd,category FROM transactions WHERE type='expense'").fetchall())
        assert saved[70_000] == "housing" and saved[200_000] == saved[100_000] == "transfer"
        assert conn.execute("SELECT status,token_cipher FROM sepay_connections").fetchone() == ("disconnected", None)
        # A wallet opened later would hide the whole statement from budget and savings calculations.
        opened = [row[0] for row in conn.execute("SELECT opening_at FROM wallets WHERE active=1")]
        assert opened and max(opened) < conn.execute("SELECT MIN(timestamp) FROM transactions").fetchone()[0]
        everything = "\n".join(conn.iterdump())
    conn.close()
    assert loader.replaceable(target, loader.USER) and not re.search("BICH|TUAN|MAU|0900000001", everything)
    counted = score([row for row in statement.rows if row.kind == "expense"], decisions, labels)
    # The top-up is right by definition, so it is not evidence of accuracy.
    assert counted["agreed"] == counted["agreed_followed"] == 1 and counted["labelled"] == 5
    assert counted["checked"] >= 1 and counted["right"] <= counted["checked"]


def test_small_counts_give_wide_intervals():
    low, high = interval(9, 10)
    assert low < .6 and high > .97 and interval(0, 0) == (0, 1)


def test_another_database_is_never_replaced(tmp_path, monkeypatch, capsys):
    other = tmp_path / "personal.sqlite3"
    with sqlite3.connect(other) as conn:
        conn.execute("CREATE TABLE users(user_id TEXT)")
        conn.execute("INSERT INTO users VALUES ('real-person')")
    conn.close()
    before = other.read_bytes()
    monkeypatch.setattr(sys, "argv", ["load_statement.py", str(book(tmp_path / "s.xlsx")), "--database", str(other), "--reset",
                                      "--labels", str(tmp_path / "none.csv"), "--report-from", str(date(2026, 4, 3))])
    with pytest.raises(SystemExit):
        loader.main()
    assert "left untouched" in capsys.readouterr().err and other.read_bytes() == before
