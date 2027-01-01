"""One sentence in, one answer from the owner's own ledger out. Nothing is saved without the owner."""

from datetime import date, datetime, timedelta
import sqlite3

import pytest

from finance_api import db as schema
from finance_api.assistant import LABELS, months_to_goal
from finance_api.db import Database
from finance_ml.models.assistant import MEANINGS
from test_api_auth import assert_schema
from personal_accounts import OPENED, add_wallet, env, spend  # noqa: F401

TODAY = date(2027, 1, 12)
BUDGET = {"monthly_income_vnd": 9_000_000, "essential_expense_vnd": 3_000_000, "discretionary_expense_vnd": 2_000_000,
          "target_vnd": 20_000_000, "current_savings_vnd": 0}


@pytest.fixture
def chat(env):  # noqa: F811
    db, clock, client, sign_in = env
    add_wallet(db, "alice", "cash", OPENED)
    day = date(2026, 12, 1)
    while day <= TODAY:
        spend(db, "alice", day, 100_000 + day.day % 5 * 10_000)
        day += timedelta(days=1)
    clock.on(TODAY)
    headers = {uid: sign_in(uid) for uid in ("alice", "bob")}
    client.put("/budget", headers=headers["alice"], json=BUDGET)

    def say(text, uid="alice", **extra):
        reply = client.post("/assistant/ask", headers=headers[uid], json={"text": text, **extra})
        assert reply.status_code == 200, reply.text
        assert reply.headers["Cache-Control"] == "no-store"
        assert_schema(reply, "AssistantReply")
        return reply.json()
    say.db, say.client, say.headers, say.clock = db, client, headers, clock
    return say


def rows(db, query):
    with db.connect() as conn:
        return [tuple(row) for row in conn.execute(query)]


def note(db, day, text, amount, category="food"):
    with db.connect() as conn, conn:
        conn.execute("INSERT INTO transactions VALUES ('alice',?,?,'expense',?,?,0,?)",
                     (f"note-{text}-{day}", f"{day}T12:00:00+07:00", amount, category, text))


def test_a_payment_is_prepared_but_never_saved(chat):
    before = rows(chat.db, "SELECT count(*),sum(amount_vnd) FROM transactions")
    reply = chat("hôm qua ăn tối với bạn 250k")
    assert (reply["status"], reply["meaning"]) == ("draft", "expense")
    draft = reply["draft"]
    assert (draft["type"], draft["amount_vnd"], draft["note"]) == ("expense", 250_000, "Ăn tối với bạn")
    assert datetime.fromisoformat(draft["timestamp"]) == datetime.fromisoformat("2027-01-11T20:00:00+07:00")
    assert rows(chat.db, "SELECT count(*),sum(amount_vnd) FROM transactions") == before


def test_what_cannot_be_recorded_is_explained(chat):
    assert chat("ăn bún", meaning="expense")["title"] == "Câu này chưa có số tiền"
    assert "chưa diễn ra" in chat("mai đóng học phí 2 triệu", meaning="expense")["title"]
    two = chat("ăn bún 45k và cà phê 30k", meaning="expense")
    assert two["draft"]["amount_vnd"] == 45_000 and "2 số tiền" in two["message"]
    # A payment "today at noon" must not lie in the future when it is still morning.
    draft = chat("tối nay ăn lẩu 200k", meaning="expense")["draft"]
    assert datetime.fromisoformat(draft["timestamp"]) <= chat.clock.now()


def test_spending_matches_the_statistics_screen(chat):
    note(chat.db, TODAY, "Trà sữa Gong", 55_000, "other")
    stats = chat.client.get("/stats", headers=chat.headers["alice"], params={"start_date": "2027-01-01", "end_date": "2027-01-12"}).json()
    total = f"{stats['totals']['expense_vnd']:,} ₫".replace(",", ".")
    reply = chat("tháng này đã chi bao nhiêu rồi")
    assert reply["meaning"] == "spent" and total in reply["title"] and reply["open"] == "ledger"
    assert reply["facts"][0]["label"] == "Cùng thời điểm tháng 12" and "bằng" not in reply["facts"][0]["value"]
    only = chat("tiền trà sữa tháng này hết bao nhiêu", meaning="spent")
    assert "55.000 ₫ cho “trà sữa”" in only["title"]
    food = chat("tháng này ăn uống hết bao nhiêu?")
    assert f"{stats['totals']['expense_vnd'] - 55_000:,}".replace(",", ".") in food["title"] and "Ăn uống" in food["title"]


def test_looking_ahead_uses_the_same_numbers_as_the_other_screens(chat):
    room = chat.client.get("/advice/today", headers=chat.headers["alice"]).json()["room"]
    left = chat("còn được tiêu bao nhiêu")
    assert left["meaning"] == "left" and f"{room['left_vnd']:,}".replace(",", ".") in left["title"]
    month = chat.client.get("/forecast/month", headers=chat.headers["alice"]).json()["expected"]
    forecast = chat("cuối tháng này hết khoảng bao nhiêu", meaning="forecast")
    assert f"{round(month['predicted_vnd'] / 1000) * 1000:,}".replace(",", ".") in forecast["title"]
    week = chat("tuần tới sẽ tiêu bao nhiêu", meaning="forecast")
    assert week["title"] == forecast["title"] and week["message"].startswith("Sổ Mây chỉ dự báo cả tháng")
    assert not forecast["message"].startswith("Sổ Mây chỉ")
    assert chat("số dư hiện tại")["open"] == "wallets"


def test_buying_advice_gets_stricter_with_the_price(chat):
    with chat.db.connect() as conn, conn:
        conn.execute("DELETE FROM balance_checkpoints")
    small, large = chat("mua nón 50k được không?"), chat("mua tủ lạnh 4 triệu được không?")
    assert small["meaning"] == large["meaning"] == "afford"
    facts = {fact["label"]: fact["value"] for fact in large["facts"]}
    assert set(facts) == {"Chi thường ngày tối đa", "Khả năng vượt ngân sách", "Thời gian đạt mục tiêu"}
    assert large["title"] == "Nên đợi" and large["warning"] and "1/2" in large["message"]
    assert facts["Thời gian đạt mục tiêu"] == "5 lên 6 tháng"
    assert small["title"] in ("Mua được", "Nên cân nhắc") and not small["warning"]
    assert chat("mua tủ lạnh được không", meaning="afford")["title"] == "Món đó giá bao nhiêu?"


def test_every_meaning_answers_even_for_an_empty_account(chat):
    for meaning in MEANINGS:
        for uid in ("alice", "bob"):
            reply = chat("thử 100k", uid, meaning=meaning)
            assert reply["title"] and reply["understood_as"] == LABELS[meaning], (meaning, uid)


def test_unsure_asks_then_learns_for_that_owner_only(chat):
    first = chat("sắp cháy túi chưa")
    assert first["status"] == "choose" and first["meaning"] is None and len(first["choices"]) >= len(MEANINGS) - 1
    taught = chat("sắp cháy túi chưa", meaning="left", question_id=first["question_id"])
    assert (taught["status"], taught["meaning"], taught["learned"]) == ("answer", "left", False)
    similar = chat("cháy túi chưa ta")
    assert (similar["status"], similar["meaning"], similar["learned"]) == ("answer", "left", True)
    assert chat("sắp cháy túi chưa", "bob")["status"] == "choose"
    assert chat("cháy túi chưa ta", "bob")["status"] == "choose"
    assert rows(chat.db, "SELECT user_id,meaning,outcome FROM assistant_questions ORDER BY question_id") == [
        ("alice", "left", "asked"), ("alice", "left", "direct"), ("bob", None, "asked"), ("bob", None, "asked")]


def test_an_unrelated_sentence_is_named_as_such_but_can_still_be_taught(chat):
    reply = chat("thời tiết hôm nay thế nào")
    assert reply["status"] == "choose" and "ngoài phạm vi" in reply["message"]
    assert "other" not in [choice["meaning"] for choice in reply["choices"]]
    chat("thời tiết hôm nay thế nào", meaning="other")
    assert chat("thời tiết hôm nay thế nào")["title"] == "Câu này ngoài phạm vi của Sổ Mây"


def test_a_wrong_reading_can_be_corrected_and_corrected_again(chat):
    wrong = chat("số dư hiện tại")
    chat("số dư hiện tại", meaning="left", question_id=wrong["question_id"])
    assert chat("số dư hiện tại")["meaning"] == "left"
    chat("số dư hiện tại", meaning="balance")
    assert chat("Số dư hiện tại?")["meaning"] == "balance"
    assert rows(chat.db, "SELECT meaning FROM assistant_examples") == [("balance",)]
    assert rows(chat.db, "SELECT outcome FROM assistant_questions LIMIT 1") == [("corrected",)]
    # Nobody can change somebody else's question.
    chat("số dư hiện tại", "bob", meaning="left", question_id=wrong["question_id"])
    assert rows(chat.db, "SELECT user_id,meaning FROM assistant_questions LIMIT 1") == [("alice", "left")]


def test_without_the_model_it_asks_and_still_remembers(chat):
    chat.client.app.state.assistant = None
    assert chat("số dư hiện tại")["status"] == "choose"
    chat("số dư hiện tại", meaning="balance")
    assert chat("số dư hiện tại")["meaning"] == "balance"


def test_the_question_itself_is_not_kept(chat):
    chat("chuyện riêng của mình là gì")
    with chat.db.connect() as conn:
        assert "chuyen rieng" not in "\n".join(conn.iterdump())


@pytest.mark.parametrize("body", [{"text": ""}, {"text": "   "}, {"text": "a" * 201}, {"text": "a", "meaning": "hack"}, {}])
def test_bad_input_is_refused(chat, body):
    assert chat.client.post("/assistant/ask", headers=chat.headers["alice"], json=body).status_code == 422
    assert chat.client.post("/assistant/ask", json={"text": "a"}).status_code == 401


def test_months_to_goal():
    assert [months_to_goal(*case) for case in ((10, 5), (11, 5), (0, 5), (10, 0), (10, -1))] == [2, 3, None, None, None]


def test_upgrade_from_version_8_keeps_data(tmp_path, monkeypatch):
    path = tmp_path / "old.sqlite3"
    Database(path).initialize()
    with sqlite3.connect(path) as conn:
        # Undo everything added after version 8: F4.1 (version 10) and the assistant (version 9).
        conn.executescript("""DROP TRIGGER risk_job_bank_expense; DROP TRIGGER risk_job_transfer_changed;
            DROP TRIGGER risk_job_category_changed; DROP TABLE transaction_risk_feedback; DROP TABLE transaction_risk_alerts;
            DROP TABLE transaction_risk_assessments; DROP TABLE transaction_risk_jobs;
            DROP TABLE assistant_examples; DROP TABLE assistant_questions; PRAGMA user_version=8""")
        conn.execute("INSERT INTO users(user_id,password_hash,created_at) VALUES ('old','x','2026-01-01')")
    Database(path).initialize()
    with Database(path).connect() as conn:
        assert conn.execute("PRAGMA user_version").fetchone()[0] == schema.SCHEMA_VERSION
        assert conn.execute("SELECT user_id FROM users").fetchone()[0] == "old"
        assert conn.execute("SELECT count(*) FROM assistant_examples").fetchone()[0] == 0
