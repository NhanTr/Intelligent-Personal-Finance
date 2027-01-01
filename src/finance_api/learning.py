"""How well the smart features do for one person, month by month, from what they corrected or confirmed.

Every number is counted from stored suggestions, answers and finished forecasts. Nothing is estimated,
and a suggestion the owner never touched is reported as "not corrected", not as "correct".
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime
import json
from typing import Literal

from fastapi import Depends, Request, Response
from pydantic import Field

from finance_ml.schema import VN_TZ, ForecastPeriod

from .forecast_learning import MIN_PERIODS, live_periods, personalize, read_history, replay_periods
from .models import ErrorResponse, StrictModel
from .month_outlook import month_reviews, read_log
from .recurring import read_payments

MONTHS = 6


class SortingMonth(StrictModel):
    month: date
    total: int = Field(ge=1)
    automatic: int = Field(ge=0)
    corrected: int = Field(ge=0)


class SortingReport(StrictModel):
    """`automatic`: category chosen without asking. `corrected`: of those, the owner picked another one."""

    months: list[SortingMonth]
    from_your_choices: int = Field(ge=0)
    choices_kept: int = Field(ge=0)


class AlertMonth(StrictModel):
    month: date
    answered: int = Field(ge=1)
    useful: int = Field(ge=0)


class BillAnswers(StrictModel):
    confirmed: int = Field(ge=0)
    rejected: int = Field(ge=0)


class ForecastTrack(StrictModel):
    """`live`: issued before the week happened. `replay`: today's model run again on past weeks."""

    source: Literal["live", "replay"]
    error_percent: float | None = Field(default=None, ge=0)
    usual_error_percent: float | None = Field(default=None, ge=0)
    within_range: int = Field(ge=0)
    weeks: list[ForecastPeriod]


class ForecastReport(StrictModel):
    method: Literal["model", "usual_week"]
    correction_factor: float = Field(gt=0)
    weeks_needed: int = Field(ge=0)
    tracks: list[ForecastTrack]


class QuestionMonth(StrictModel):
    """`understood`: answered at once and not corrected afterwards. The rest had to be asked or corrected."""

    month: date
    total: int = Field(ge=1)
    understood: int = Field(ge=0)


class QuestionReport(StrictModel):
    months: list[QuestionMonth]
    sentences_taught: int = Field(ge=0)
    from_your_sentences: int = Field(ge=0, description="Answered at once because of what this owner taught.")


class WarningReport(StrictModel):
    """Finished months whose budget warning can be compared with what was really spent."""

    months: int = Field(ge=0)
    right: int = Field(ge=0)


class RiskAnswers(StrictModel):
    """Bank payments the owner was asked about. `adjusted`: scores lowered by confirmed habits; no model is retrained."""

    confirmed: int = Field(ge=0)
    reported: int = Field(ge=0)
    adjusted: int = Field(ge=0)


class LearningReport(StrictModel):
    sorting: SortingReport
    alerts: list[AlertMonth]
    bills: BillAnswers
    questions: QuestionReport
    warnings: WarningReport
    risk: RiskAnswers
    forecast: ForecastReport | None = None


def sorting_report(conn, user_id: str) -> SortingReport:
    rows = conn.execute("""SELECT t.timestamp,p.result_json,f.category AS chosen
        FROM classification_predictions p JOIN transactions t USING(user_id,transaction_id)
        LEFT JOIN classification_feedback f ON f.user_id=p.user_id AND f.transaction_id=p.transaction_id
            AND f.content=p.input_text AND f.type=p.type
        LEFT JOIN transaction_details d ON d.user_id=p.user_id AND d.transaction_id=p.transaction_id
        WHERE p.user_id=? AND p.input_text<>'' AND t.type=p.type AND d.transfer_id IS NULL
        AND (t.is_internal_transfer=0 OR d.source='sepay')""", (user_id,)).fetchall()
    months, own = defaultdict(Counter), 0
    for row in rows:
        suggestion = json.loads(row["result_json"])
        count = months[date.fromisoformat(row["timestamp"][:10]).replace(day=1)]
        count["total"] += 1
        if not suggestion["needs_review"]:
            count["automatic"] += 1
            count["corrected"] += row["chosen"] is not None and row["chosen"] != suggestion["category"]
            own += suggestion["source"] == "memory" or suggestion["reason"] == "personal_rule"
    kept = conn.execute("SELECT COUNT(*) FROM classification_feedback WHERE user_id=?", (user_id,)).fetchone()[0]
    return SortingReport(from_your_choices=own, choices_kept=kept, months=[
        SortingMonth(month=month, total=c["total"], automatic=c["automatic"], corrected=c["corrected"])
        for month, c in sorted(months.items())[-MONTHS:]])


def alert_report(conn, user_id: str) -> list[AlertMonth]:
    months = defaultdict(list)
    for row in conn.execute("SELECT created_at,is_confirmed_anomaly FROM anomaly_feedback WHERE user_id=?", (user_id,)):
        moment = datetime.fromisoformat(row["created_at"]).astimezone(VN_TZ).date()
        months[moment.replace(day=1)].append(bool(row["is_confirmed_anomaly"]))
    return [AlertMonth(month=month, answered=len(answers), useful=sum(answers))
            for month, answers in sorted(months.items())[-MONTHS:]]


def question_report(conn, user_id: str) -> QuestionReport:
    months, own = defaultdict(Counter), 0
    for row in conn.execute("SELECT asked_at,source,outcome FROM assistant_questions WHERE user_id=?", (user_id,)):
        count = months[datetime.fromisoformat(row["asked_at"]).astimezone(VN_TZ).date().replace(day=1)]
        count["total"] += 1
        if row["outcome"] == "direct":
            count["understood"] += 1
            own += row["source"] != "shared"
    taught = conn.execute("SELECT COUNT(*) FROM assistant_examples WHERE user_id=?", (user_id,)).fetchone()[0]
    return QuestionReport(sentences_taught=taught, from_your_sentences=own, months=[
        QuestionMonth(month=month, total=c["total"], understood=c["understood"]) for month, c in sorted(months.items())[-MONTHS:]])


def warning_report(conn, user_id: str, today: date) -> WarningReport:
    reviews = month_reviews(read_log(conn, user_id), read_payments(conn, user_id, today), today)
    return WarningReport(months=len(reviews), right=sum(review.result in ("warned", "calm") for review in reviews))


def risk_answers(conn, user_id: str) -> RiskAnswers:
    said = Counter(row[0] for row in conn.execute("SELECT feedback_type FROM transaction_risk_feedback WHERE user_id=?", (user_id,)))
    adjusted = conn.execute("SELECT COUNT(*) FROM transaction_risk_assessments WHERE user_id=? AND personalization_applied=1",
                            (user_id,)).fetchone()[0]
    return RiskAnswers(confirmed=said["CONFIRMED_LEGITIMATE"], reported=said["REPORTED_UNAUTHORIZED"], adjusted=adjusted)


def track(source: str, periods: list) -> ForecastTrack:
    spent = sum(p.actual for p in periods)

    def percent(errors) -> float | None:
        return round(100 * sum(errors) / spent, 1) if spent > 0 else None

    return ForecastTrack(
        source=source, error_percent=percent(abs(p.predicted - p.actual) for p in periods),
        usual_error_percent=percent(abs(p.usual_week - p.actual) for p in periods),
        within_range=sum(p.low <= p.actual <= p.high for p in periods),
        weeks=[ForecastPeriod(as_of_date=p.as_of, predicted_total_vnd=round(p.predicted), actual_total_vnd=round(p.actual),
                              within_range=p.low <= p.actual <= p.high) for p in sorted(periods, key=lambda p: p.as_of)])


def forecast_report(history, forecaster) -> ForecastReport | None:
    if forecaster is None or history.daily is None:
        return None
    live = live_periods(history, forecaster.version)
    method, factor = personalize(live)
    tracks = [track(name, periods) for name, periods in (("live", live), ("replay", replay_periods(history, forecaster)))
              if periods]
    return ForecastReport(method=method, correction_factor=round(factor, 3),
                          weeks_needed=max(0, MIN_PERIODS - len(live)), tracks=tracks)


def register_learning(app, current_user, bearer):
    @app.get("/learning", response_model=LearningReport, operation_id="getLearningReport", tags=["ML"],
             responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}}, dependencies=[Depends(bearer)])
    def learning(request: Request, response: Response, owner=Depends(current_user)) -> LearningReport:
        from .ml_service import history_frame
        response.headers["Cache-Control"] = "no-store"
        today, history = app.state.clock.now().astimezone(VN_TZ).date(), None
        with app.state.db.connect() as conn, conn:
            conn.execute("BEGIN")
            if owner.user.demo_context is None:
                history = read_history(conn, owner.user_id, owner.user.tracking_window, today, today, history_frame)
            answers = Counter(row[0] for row in conn.execute(
                "SELECT confirmed FROM recurring_decisions WHERE user_id=?", (owner.user_id,)))
            report = LearningReport(sorting=sorting_report(conn, owner.user_id), alerts=alert_report(conn, owner.user_id),
                                    bills=BillAnswers(confirmed=answers[1], rejected=answers[0]),
                                    questions=question_report(conn, owner.user_id),
                                    warnings=warning_report(conn, owner.user_id, today),
                                    risk=risk_answers(conn, owner.user_id))
        if history is not None:
            report.forecast = forecast_report(history, request.app.state.forecaster)
        return report
