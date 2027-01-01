"""F4.1 scoring without a database: points, boundaries and the habit adjustment (TC01–TC07, TC15, TC16, TC18).

These check that the policy is applied as written. They say nothing about how well real fraud is found.
"""

from datetime import datetime, timedelta, timezone

from pydantic import ValidationError
import pytest

from finance_api.risk.personalization import Answer, personalize
from finance_api.risk.policy import RiskPolicy, load_policy
from finance_api.risk.rules import Context, Signal, evaluate
from finance_api.risk.scoring import total
from finance_ml.schema import VN_TZ

POLICY = RiskPolicy()


def at(text: str) -> datetime:
    return datetime.fromisoformat(f"2026-12-14T{text}+07:00")


def context(time="12:00:00", amount=50_000, history=10, median=100_000, in_window=1, ml=False, recipient=None) -> Context:
    return Context(amount, at(time), history, median, in_window, ml, recipient)


def points(ctx: Context) -> dict[str, int]:
    return {s.code: s.points for s in evaluate(ctx, POLICY) if s.status == "triggered"}


@pytest.mark.parametrize("ctx, fired, score, level", [
    pytest.param(context(), {}, 0, "LOW", id="TC01-normal"),
    pytest.param(context("00:03:00"), {"R01": 15}, 15, "LOW", id="TC02-small-at-night"),
    pytest.param(context("00:03:00", 20_000_000), {"R01": 15, "R02": 25, "R06": 25}, 40, "HIGH", id="TC03-large-at-night"),
    pytest.param(context("00:03:00", 20_000_000, ml=True), {"R01": 15, "R02": 25, "R05": 30, "R06": 25}, 70, "CRITICAL",
                 id="TC04-large-at-night-and-model"),
    pytest.param(context(in_window=5), {"R03": 30}, 30, "MEDIUM", id="TC05-many-in-a-row"),
    pytest.param(context("00:03:00", 20_000_000, in_window=5, ml=True, recipient=True),
                 {"R01": 15, "R02": 25, "R03": 30, "R04": 15, "R05": 30, "R06": 25}, 100, "CRITICAL", id="TC06-everything"),
    pytest.param(context("00:03:00", 20_000_000, history=0, median=None, ml=None), {"R01": 15, "R06": 25}, 40, "HIGH",
                 id="TC07-new-owner"),
])
def test_points_and_levels(ctx, fired, score, level):
    assert points(ctx) == fired
    signals = evaluate(ctx, POLICY)
    assert total(signals) == score and POLICY.level(score) == level
    # Both reasons about the amount stay visible although only one of them counts.
    assert all(s.reason for s in signals if s.status == "triggered")
    assert all(s.points == 0 and s.reason is None for s in signals if s.status != "triggered")


def test_missing_data_is_reported_and_never_scored():
    status = {s.code: s.status for s in evaluate(context(history=4, ml=None), POLICY)}
    assert status["R02"] == "insufficient_history" and status["R04"] == status["R05"] == "unavailable"
    assert {s.code: s.status for s in evaluate(context(median=0), POLICY)}["R02"] == "insufficient_history"
    assert {s.code: s.status for s in evaluate(context(history=5, amount=500_000), POLICY)}["R02"] == "triggered"
    assert {s.code: s.status for s in evaluate(context(history=5, amount=499_999), POLICY)}["R02"] == "not_triggered"


@pytest.mark.parametrize("time, night", [("23:59:59", False), ("00:00:00", True), ("04:59:59", True), ("05:00:00", False)])
def test_tc15_night_boundaries_also_from_utc(time, night):
    local = at(time)
    for moment in (local, local.astimezone(timezone.utc)):
        ctx = Context(50_000, moment, 10, 100_000, 1, False)
        assert ("R01" in points(ctx)) is night


@pytest.mark.parametrize("amount, fired", [(9_999_999, False), (10_000_000, True)])
def test_absolute_amount_boundary(amount, fired):
    assert ("R06" in points(context(amount=amount, history=0))) is fired


@pytest.mark.parametrize("score, level", [(0, "LOW"), (24, "LOW"), (25, "MEDIUM"), (39, "MEDIUM"), (40, "HIGH"), (69, "HIGH"),
                                          (70, "CRITICAL"), (100, "CRITICAL")])
def test_tc18_level_boundaries(score, level):
    assert POLICY.level(score) == level


def test_reasons_use_the_real_numbers():
    reasons = [s.reason for s in evaluate(context("00:03:00", 20_000_000), POLICY) if s.reason]
    assert reasons[0] == "Giao dịch phát sinh trong khung giờ 00:00–05:00."
    assert "gấp 200 lần" in reasons[1] and "100.000 đ" in reasons[1]
    assert not any("hack" in r.lower() for r in reasons)


# TC16 ---------------------------------------------------------------------------

NIGHT = at("00:30:00")


def habit(count=5, legitimate=True, amount=80_000, category="food", days=1, hour=None, answered=timedelta(hours=8)) -> list[Answer]:
    times = [(hour or NIGHT) - timedelta(days=days + n) for n in range(count)]
    return [Answer(t, amount, category, legitimate, t + answered) for t in times]


def adjust(answers, ctx=None):
    ctx = ctx or context("00:30:00", 80_000)
    return personalize(evaluate(ctx, POLICY), ctx.at, ctx.amount, "food", answers, POLICY)


def test_tc16_five_confirmed_night_payments_lower_the_night_points():
    before, after = adjust([]), adjust(habit())
    assert (before.raw, before.adjusted, before.applied, before.reason) == (15, 15, False, None)
    assert (after.raw, after.adjusted, after.applied) == (15, 10, True)
    assert "5 giao dịch" in after.reason and "15 còn 10" in after.reason


@pytest.mark.parametrize("answers", [
    pytest.param(habit(4), id="too-few"),
    pytest.param(habit(category="shopping"), id="other-category"),
    pytest.param(habit(amount=300_000), id="other-amount"),
    pytest.param(habit(days=31), id="older-than-30-days"),
    pytest.param(habit(hour=at("12:00:00")), id="daytime"),
    pytest.param(habit(answered=timedelta(days=60)), id="answered-after-this-payment"),
    pytest.param(habit() + habit(1, legitimate=False, days=8), id="one-not-me"),
    pytest.param(habit() + habit(1, legitimate=False, days=90), id="old-not-me"),
])
def test_habit_is_not_used(answers):
    result = adjust(answers)
    assert not result.applied and result.adjusted == result.raw


@pytest.mark.parametrize("ctx", [
    pytest.param(context("00:30:00", 80_000, in_window=5), id="many-in-a-row"),
    pytest.param(context("00:30:00", 80_000, median=10_000), id="large-for-this-owner"),
])
def test_habit_never_lowers_a_payment_with_a_stronger_sign(ctx):
    result = adjust(habit(), ctx)
    assert not result.applied and result.adjusted == result.raw


def test_habit_ignores_absolute_amount_and_never_lowers_an_important_level():
    large = context("00:30:00", 12_000_000, history=0)
    assert not adjust(habit(amount=12_000_000), large).applied
    # Night + model = 45 stays HIGH after the change, so lowering it to 40 is allowed.
    both = adjust(habit(), context("00:30:00", 80_000, ml=True))
    assert (both.raw, both.adjusted, both.applied) == (45, 40, True) and POLICY.level(both.adjusted) == "HIGH"
    # With a stricter policy the same change would drop below HIGH, so it is refused.
    strict = RiskPolicy(high_from=41)
    ctx = context("00:30:00", 80_000, ml=True)
    kept = personalize(evaluate(ctx, strict), ctx.at, ctx.amount, "food", habit(), strict)
    assert not kept.applied and kept.adjusted == 45


# Policy -------------------------------------------------------------------------

def test_policy_file_changes_values_and_a_wrong_one_is_refused(tmp_path):
    path = tmp_path / "policy.json"
    path.write_text('{"version": "risk-v2", "night_points": 20, "night_end": "04:00"}', encoding="utf-8")
    policy = load_policy(str(path))
    assert policy.version == "risk-v2" and policy.night_points == 20 and policy.night_end.hour == 4
    for wrong in ('{"night_pionts": 20}', '{"high_from": 80}', '{"night_end": "00:00"}', '{"night_points": 5}'):
        path.write_text(wrong, encoding="utf-8")
        with pytest.raises(ValidationError):
            load_policy(str(path))


def test_total_is_capped_and_counts_the_amount_once():
    assert total([Signal("R02", "triggered", 25), Signal("R06", "triggered", 40)]) == 40
    assert total([Signal(code, "triggered", 90) for code in ("R01", "R03")]) == 100


def test_night_uses_vietnam_time():
    assert at("00:03:00").astimezone(VN_TZ).hour == 0
