"""Monthly bills: the rule, the owner's answers, and their effect on alerts."""
from datetime import date, timedelta

import pytest

from finance_ml.recurring import Decision, Payment, bill_key, find_bills, increase_over_bill
from test_api_auth import assert_schema, bearer, clock, db, login, template_db  # noqa: F401
from test_api_ml import client  # noqa: F401


def pay(day, amount=3_000_000, category="housing", content="Tiền nhà"):
    return Payment(f"{category}-{day}-{amount}", date.fromisoformat(day), amount, category, content)


def monthly(*days, **values):
    return [pay(day, **values) for day in days]


def test_monthly_payment_is_found_and_next_date_follows_the_calendar():
    bill, = find_bills(monthly("2026-10-05", "2026-11-05", "2026-12-05"))
    assert (bill.status, bill.last.amount, bill.next_date) == ("detected", 3_000_000, date(2027, 1, 5))
    # 31st -> 28th in February -> back to the 31st in March.
    bill, = find_bills(monthly("2026-12-31", "2027-01-31", "2027-02-28"))
    assert bill.next_date == date(2027, 3, 31)
    bill, = find_bills(monthly("2027-11-30", "2027-12-30", "2028-01-30"))
    assert bill.next_date == date(2028, 2, 29)
    assert bill.active(date(2028, 3, 10)) and not bill.active(date(2028, 4, 1))


def test_wording_ignores_accents_dates_and_codes():
    assert bill_key("utilities", "Tiền điện T8/2026 KH00123") == bill_key("utilities", "tien dien t9/2026 KH00999")
    assert bill_key("utilities", "Tiền điện") != bill_key("housing", "Tiền điện")


@pytest.mark.parametrize("step", [1, 7, 14])
def test_everyday_and_weekly_spending_is_not_a_bill(step):
    start = date(2026, 9, 1)
    assert find_bills([pay(str(start + timedelta(days=i)), 60_000, "food", "Ăn trưa")
                       for i in range(0, 90, step)]) == []


def test_two_payments_need_the_owner_unless_the_amount_is_the_same():
    assert find_bills(monthly("2026-10-05", "2026-11-05"))[0].status == "detected"
    changed = [pay("2026-10-05", 400_000, "utilities", "Điện"), pay("2026-11-05", 460_000, "utilities", "Điện")]
    bill, = find_bills(changed)
    assert bill.status == "suggested" and not bill.recognized
    for confirmed, status in ((True, "confirmed"), (False, "dismissed")):
        decision = Decision(bill.key, 460_000, confirmed)
        answered, = find_bills(changed, [decision])
        assert answered.status == status and answered.recognized is confirmed
    # The answer is about this bill, not about everything with the same wording.
    assert find_bills(changed, [Decision(bill.key, 5_000_000, False)])[0].status == "suggested"


def test_no_wording_needs_three_steady_payments():
    blank = {"category": "other", "content": ""}
    assert find_bills(monthly("2026-10-05", "2026-11-05", **blank)) == []
    assert find_bills(monthly("2026-10-05", "2026-11-05", "2026-12-05", **blank))[0].status == "detected"


def test_clear_increase_is_not_hidden_as_a_normal_bill():
    history = [pay(day, 400_000, "utilities", "Điện") for day in ("2026-09-20", "2026-10-20", "2026-11-20")]
    spike = pay("2026-12-20", 900_000, "utilities", "Điện")
    bills = find_bills([*history, spike])
    assert all(spike not in bill.payments for bill in bills)
    assert increase_over_bill(spike, bills) == pytest.approx(1.25)
    assert increase_over_bill(pay("2026-12-20", 420_000, "utilities", "Điện"), bills) is None


def flagged(client, headers, group):
    batch = client.get("/anomalies", headers=headers).json()
    return [item for item in batch["items"] if item["is_anomaly"] and item["review_group"] == group]


def test_demo_rent_is_grouped_and_dismissing_brings_the_alerts_back(client, db):
    headers = bearer(login(client))
    listed = client.get("/recurring", headers=headers)
    assert listed.status_code == 200 and listed.headers["cache-control"] == "no-store"
    assert_schema(listed, "RecurringResult")
    rent = next(item for item in listed.json()["items"] if item["category"] == "housing")
    assert (rent["status"], rent["payments"], rent["next_date"]) == ("detected", 8, "2026-09-02")
    batch = client.get("/anomalies", headers=headers)
    assert_schema(batch, "AnomalyBatchResult")
    before = flagged(client, headers, "review")
    assert not {"housing", "utilities"} & {item["category"] for item in before}
    grouped = len([i for i in flagged(client, headers, "recurring") if i["category"] == "housing"])
    assert grouped >= 7  # A model that only knows own habits has nothing to compare the very first rent with.
    assert len(before) < batch.json()["flagged_count"] / 2

    url = f"/recurring/{rent['transaction_id']}"
    reply = client.put(url, headers=headers, json={"status": "dismissed"})
    assert reply.status_code == 200, reply.text
    assert_schema(reply, "RecurringResult")
    assert next(i for i in reply.json()["items"] if i["category"] == "housing")["status"] == "dismissed"
    assert len([i for i in flagged(client, headers, "review") if i["category"] == "housing"]) == grouped
    assert client.put(url, headers=headers, json={"status": "confirmed"}).status_code == 200
    assert not [i for i in flagged(client, headers, "review") if i["category"] == "housing"]
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM recurring_decisions").fetchone()[0] == 1

    # Another account neither sees nor can change this answer.
    other = bearer(login(client, "user_002"))
    assert client.put(url, headers=other, json={"status": "dismissed"}).status_code == 404
    assert all(i["status"] != "confirmed" for i in client.get("/recurring", headers=other).json()["items"])


def test_bill_decision_validates_input(client):
    assert client.get("/recurring").status_code == 401
    headers = bearer(login(client))
    assert client.put("/recurring/missing", headers=headers, json={"status": "confirmed"}).status_code == 404
    assert client.put("/recurring/missing", headers=headers, json={"status": "maybe"}).status_code == 422


def test_answering_normal_quiets_similar_spending_only(client):
    headers = bearer(login(client))
    for name, day, amount, text in (("base", 10, 6_000_000, "Mua laptop"), ("near", 20, 6_300_000, "Mua laptop"),
                                    ("other", 20, 6_300_000, "Quà cưới bạn"), ("far", 21, 20_000_000, "Mua laptop")):
        reply = client.post("/transactions", headers=headers, json={
            "transaction_id": name, "timestamp": f"2026-08-{day}T12:00:00+07:00", "type": "expense", "note": text,
            "amount_vnd": amount, "category": "shopping", "is_internal_transfer": False})
        assert reply.status_code == 201, reply.text

    def answer(value):
        detail = client.get("/anomalies", params={"transaction_id": "base"}, headers=headers)
        reply = client.post("/anomalies/base/feedback", headers=headers, json={
            "is_confirmed_anomaly": value, "model_version": detail.json()["model_version"],
            "transaction_fingerprint": detail.headers["Transaction-Fingerprint"]})
        assert reply.status_code == 200, reply.text

    def groups():
        items = client.get("/anomalies", headers=headers).json()["items"]
        return {i["transaction_id"]: i["review_group"] for i in items if i["is_anomaly"]}

    start = groups()
    assert {start[name] for name in ("base", "near", "other", "far")} == {"review"}
    answer(True)
    assert groups() == start
    answer(False)
    after = groups()
    assert after == start | {"near": "known"}
