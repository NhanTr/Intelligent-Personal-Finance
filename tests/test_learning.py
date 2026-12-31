"""The learning report counts only what one person really corrected, confirmed or spent."""

from datetime import date, timedelta

from test_api_auth import assert_schema
from test_personal_forecast_api import OPENED, add_wallet, env, fill, spend  # noqa: F401


def entry(key, note, **changes):
    return {"transaction_id": key, "timestamp": "2026-12-20T10:00:00+07:00", "type": "expense", "amount_vnd": 50_000,
            "category": "other", "is_internal_transfer": False, "note": note, **changes}


def test_sorting_counts_suggestions_even_when_the_person_chose_directly(env):  # noqa: F811
    db, clock, client, ask = env
    add_wallet(db, "alice", "cash", OPENED)
    _, headers = ask()
    _, other = ask("bob")

    def report(who=headers):
        reply = client.get("/learning", headers=who)
        assert reply.status_code == 200, reply.text
        assert_schema(reply, "LearningReport")
        return reply.json()

    assert report()["sorting"] == {"months": [], "from_your_choices": 0, "choices_kept": 0}
    # First time: nothing is known, the owner chooses. Same words again: chosen without asking.
    first = entry("a", "quan ba Tu dau hem", category="food")
    assert client.post("/transactions", headers=headers, json=first).status_code == 201
    second = client.post("/transactions", headers=headers, json={
        k: v for k, v in entry("b", "quan ba Tu dau hem", classification_mode="auto").items() if k != "category"})
    assert second.json()["category"] == "food" and second.json()["classification_source"] == "memory"
    assert report()["sorting"] == {"from_your_choices": 1, "choices_kept": 1,
                                   "months": [{"month": "2026-12-01", "total": 2, "automatic": 1, "corrected": 0}]}
    # Changing that automatic choice counts as one correction, whatever happens later.
    assert client.patch("/transactions/b", headers=headers, json={"category": "shopping"}).status_code == 200
    assert report()["sorting"]["months"] == [{"month": "2026-12-01", "total": 2, "automatic": 1, "corrected": 1}]
    # No wording and transfers say nothing about sorting.
    assert client.post("/transactions", headers=headers, json=entry("c", None, category="food")).status_code == 201
    assert report()["sorting"]["months"][0]["total"] == 2
    assert report(other)["sorting"]["months"] == []
    assert client.get("/learning").status_code == 401


def test_alerts_and_bills_are_counted_per_person(env):  # noqa: F811
    db, clock, client, ask = env
    _, headers = ask()
    _, other = ask("bob")
    for index in range(3):
        spend(db, "alice", date(2026, 12, 1 + index), 100_000, str(index))
    with db.connect() as conn, conn:
        for index, (unusual, moment) in enumerate(((1, "2026-11-30T18:00:00+00:00"), (0, "2026-12-05T09:00:00+07:00"),
                                                   (0, "2027-01-01T09:00:00+07:00"))):
            conn.execute("INSERT INTO anomaly_feedback VALUES ('alice',?,'v1.0.0',?,?)",
                         (f"2026-12-0{index + 1}-{index}", unusual, moment))
        conn.execute("INSERT INTO recurring_decisions VALUES ('alice','housing|rent',3000000,1,?)", (OPENED,))
    data = client.get("/learning", headers=headers).json()
    # 18:00 UTC on 30 November is already December in Vietnam.
    assert data["alerts"] == [{"month": "2026-12-01", "answered": 2, "useful": 1}, {"month": "2027-01-01", "answered": 1, "useful": 0}]
    assert data["bills"] == {"confirmed": 1, "rejected": 0}
    empty = client.get("/learning", headers=other).json()
    assert empty["alerts"] == [] and empty["bills"] == {"confirmed": 0, "rejected": 0} and empty["forecast"] is None


def test_forecast_tracks_keep_live_and_replayed_weeks_apart(env):  # noqa: F811
    db, clock, client, ask = env
    add_wallet(db, "alice", "cash", OPENED)
    fill(db, days=50)
    for week in range(3):
        clock.on(date(2026, 12, 28) + timedelta(days=7 * week))
        _, headers = ask()
    forecast = client.get("/learning", headers=headers).json()["forecast"]
    live, replay = forecast["tracks"]
    assert (live["source"], replay["source"]) == ("live", "replay")
    assert [week["as_of_date"] for week in live["weeks"]] == ["2026-12-28"]  # the week of 4 January ends today
    assert forecast["weeks_needed"] == 3 and forecast["correction_factor"] == 1
    assert live["error_percent"] >= 0 and live["usual_error_percent"] >= 0 and live["within_range"] <= 1
    assert [week["as_of_date"] for week in replay["weeks"]] == sorted(week["as_of_date"] for week in replay["weeks"])
