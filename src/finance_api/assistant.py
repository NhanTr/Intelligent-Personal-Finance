"""Hỏi Sổ Mây (F6): one sentence in, one answer from the owner's own ledger out.

Loop: the sentence is understood, or the app asks "Ý bạn là…?" -> the owner picks a meaning -> that
sentence becomes an example for this account only -> similar sentences are understood next time.

Every number comes from the same functions as the other screens, and every sentence is a fixed
template. Nothing is written to the ledger here: a payment is only prepared for the owner to save.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import logging
import re
import sqlite3
from typing import Literal

from fastapi import Depends, Request, Response
from pydantic import Field, field_validator

from finance_ml.models.assistant import (
    MAX_OWN, MEANINGS, OUTSIDE, Assistant, Period, Understood, clean, mask, plain, read_amounts, read_day, read_hour, read_note,
    read_period,
)
from finance_ml.models.personal_forecast import bills_due
from finance_ml.recurring import Payment
from finance_ml.schema import CANONICAL_CATEGORIES, VN_TZ

from .advice import SavingsAdvice, read_incomes, savings_advice
from .ml_service import OwnedMl
from .models import ErrorResponse, StrictModel
from .month_outlook import MonthView, read_view
from .recurring import read_payments
from .risk.repository import pending_alerts
from .wallets import OwnedWallets

logger = logging.getLogger(__name__)
Meaning = Literal["expense", "income", "spent", "left", "balance", "forecast", "bills", "unusual", "largest",
                  "savings", "afford", "other"]
Screen = Literal["ledger", "wallets", "forecast", "alerts", "savings"]
LABELS = {
    "expense": "Ghi một khoản chi", "income": "Ghi một khoản thu", "spent": "Xem đã chi, đã thu bao nhiêu",
    "left": "Xem còn được tiêu bao nhiêu", "balance": "Xem số dư các ví", "forecast": "Dự báo chi tiêu sắp tới",
    "bills": "Xem khoản sắp đến hạn", "unusual": "Xem khoản chi bất thường", "largest": "Xem khoản chi lớn nhất",
    "savings": "Tìm cách tiết kiệm", "afford": "Tính thử có mua được không", "other": "Chuyện khác",
}
OUT_OF_SCOPE = "Câu này có vẻ ngoài phạm vi của Sổ Mây. Nếu không phải vậy, chọn một ý dưới đây."
# Names people use for a category, without accents. The category's own name always comes first.
CATEGORY_WORDS = {
    "food": r"an uong|tien an|do an|an|com|quan xa", "transport": r"di chuyen|di lai|xang|xe co", "housing": r"nha o|tien nha|tien tro|thue nha",
    "utilities": r"dien nuoc|tien dien|tien nuoc|tien mang", "shopping": r"mua sam", "entertainment": r"giai tri|vui choi",
    "health": r"suc khoe|thuoc men|kham benh", "education": r"giao duc|hoc hanh|hoc phi", "other": r"khoan khac|muc khac",
}
# Words of the question itself. What is left may be the wording of a payment, such as "trà sữa".
QUESTION_WORDS = set("""thang nay truoc roi qua vua tuan nam ngay hom kia nua den toi gio dau cuoi tu bao nhieu may dong trieu tram
nghin het ton tieu xai chi dot mat tien khoan cac nhung cai gi nao la cho vao da duoc co khong chua minh em toi tui cua voi so
hon tong cong tat ca xem thong ke bao cao ket trong vay nhi the ha a oi sap han dong tra phai bi moi lan nhat lon dat mac cao nhieu
it to top giao dich mua mon hoa don khi bao nhac lich con hai ba bon bay tam chin muoi mot thu nhap kiem giup gium liet
danh sach dinh ky co ve thi ma va hay de so sanh tang giam do day duoi tren gan""".split())
# Look like question words without their accent, but name things people buy.
THINGS = {"trà", "chợ", "vé", "máy", "cà", "cá", "quà", "váy", "cỗ", "mì", "bảy"}


class Ask(StrictModel):
    text: str = Field(min_length=1, max_length=200)
    meaning: Meaning | None = Field(default=None, description="What the owner says it means. Remembered for this account.")
    question_id: int | None = Field(default=None, ge=1, description="The earlier answer that `meaning` corrects.")

    @field_validator("text")
    @classmethod
    def words(cls, value: str) -> str:
        value = " ".join(value.split())
        if not value:
            raise ValueError("Empty sentence")
        return value


class Fact(StrictModel):
    label: str
    value: str


class Choice(StrictModel):
    meaning: Meaning
    label: str


class Draft(StrictModel):
    """A payment for the owner to check and save. Not in the ledger yet."""

    type: Literal["income", "expense"]
    amount_vnd: int = Field(gt=0)
    timestamp: str
    note: str


class AssistantReply(StrictModel):
    question_id: int | None = None
    status: Literal["answer", "draft", "choose"]
    meaning: Meaning | None = None
    understood_as: str = ""
    learned: bool = Field(default=False, description="Understood because of what this owner taught.")
    title: str = ""
    message: str = ""
    warning: bool = False
    facts: list[Fact] = Field(default_factory=list)
    draft: Draft | None = None
    open: Screen | None = None
    choices: list[Choice] = Field(default_factory=list, description="Other meanings to offer, most likely first.")


def money(amount: float) -> str:
    return f"{round(amount):,} ₫".replace(",", ".")


def about(amount: float) -> str:
    """Estimates to the nearest thousand: exact digits would suggest false precision."""
    return money(round(amount / 1000) * 1000)


def short_day(day: date) -> str:
    return f"{day.day}/{day.month}"


@dataclass(frozen=True)
class Scope:
    """Which payments a question is about."""

    payments: list[Payment]
    label: str  # "" for all of them


class Answers:
    """One template per meaning, for one owner."""

    def __init__(self, app, owner, now: datetime, text: str):
        self.app, self.db, self.owner, self.now, self.text = app, app.state.db, owner, now, text
        self.flat = plain(clean(text))
        self._view: MonthView | None = None

    @property
    def view(self) -> MonthView:
        if self._view is None:
            with self.db.connect() as conn:
                self._view = read_view(conn, self.owner.user, self.now, self.app.state.month_forecaster)
        return self._view

    @property
    def today(self) -> date:
        return self.view.today

    def answer(self, meaning: str) -> dict:
        return getattr(self, f"_{meaning}")()

    # Writing down -----------------------------------------------------------------

    def _expense(self) -> dict:
        return self._record("expense")

    def _income(self) -> dict:
        return self._record("income")

    def _record(self, kind: str) -> dict:
        amounts = read_amounts(self.text)
        if not amounts:
            return dict(title="Câu này chưa có số tiền", message="Viết thêm số tiền, ví dụ: trưa nay ăn bún 45k.")
        day = read_day(self.text, self.today)[0] or self.today
        if day > self.today:
            return dict(title="Khoản này chưa diễn ra", message="Sổ chỉ ghi khoản đã chi hoặc đã nhận. Đến ngày đó hãy ghi lại nhé.")
        hour = read_hour(self.text)
        local = self.now.astimezone(VN_TZ)
        moment = datetime.combine(day, time(hour if hour is not None else 12), VN_TZ)
        if day == local.date() and (hour is None or moment > local):
            moment = local.replace(second=0, microsecond=0)
        notes = []
        if amounts[0].assumed:
            notes.append(f"Hiểu số {amounts[0].value // 1000} là {money(amounts[0].value)}.")
        if len(amounts) > 1:
            notes.append(f"Câu có {len(amounts)} số tiền, chỉ lấy số đầu. Mỗi câu nên ghi một khoản.")
        return dict(status="draft", title="Kiểm tra rồi bấm Lưu", message=" ".join(notes), draft=Draft(
            type=kind, amount_vnd=amounts[0].value, timestamp=moment.isoformat(), note=read_note(self.text, self.today)))

    # Looking back -----------------------------------------------------------------

    def _payments(self, kind: str = "expense") -> list[Payment]:
        if kind == "expense":
            return self.view.payments
        with self.db.connect() as conn:
            return [Payment(str(i), day, amount, category) for i, (day, amount, category) in enumerate(
                read_incomes(conn, self.owner.user_id, self.today))]

    def _scope(self, payments: list[Payment]) -> Scope:
        """A category, or the wording of earlier payments, when the question names one."""
        from .app import CATEGORY_LABELS
        with self.db.connect() as conn:
            own = {row["transaction_id"]: row["name"] for row in conn.execute(
                """SELECT t.transaction_id,c.name FROM transaction_categories t JOIN custom_categories c
                   ON c.user_id=t.user_id AND c.category_id=t.custom_category_id WHERE t.user_id=?""", (self.owner.user_id,))}
        for name in sorted(set(own.values()), key=len, reverse=True):
            if re.search(rf"\b{re.escape(plain(clean(name)))}\b", self.flat):
                return Scope([p for p in payments if own.get(p.transaction_id) == name], name)
        for code in CANONICAL_CATEGORIES:
            if code != "other" and re.search(rf"\b{plain(clean(CATEGORY_LABELS[code]))}\b", self.flat):
                return Scope([p for p in payments if p.category == code], CATEGORY_LABELS[code])
        typed = clean(self.text)
        words = [(m[0], typed[m.start():m.end()]) for m in re.finditer(r"[a-z]+", self.flat)
                 if m[0] not in QUESTION_WORDS or typed[m.start():m.end()] in THINGS]
        if words:
            wanted = re.compile(rf"\b{' '.join(word for word, _ in words)}\b")
            same = [p for p in payments if wanted.search(plain(clean(p.content)))]
            if same:
                return Scope(same, f"“{' '.join(word for _, word in words)}”")
        for code, pattern in CATEGORY_WORDS.items():
            if re.search(rf"\b(?:{pattern})\b", self.flat):
                return Scope([p for p in payments if p.category == code], CATEGORY_LABELS[code])
        return Scope(payments, "")

    @staticmethod
    def _inside(payments: list[Payment], start: date | None, end: date) -> list[Payment]:
        return [p for p in payments if (start is None or p.day >= start) and p.day <= end]

    def _spent(self) -> dict:
        from .app import CATEGORY_LABELS
        income = re.search(r"\b(?:thu nhap|thu duoc|kiem duoc|tong thu|thu ve|nhan duoc|luong|thuong duoc)\b", self.flat)
        verb, scope = ("thu", Scope(self._payments("income"), "")) if income else ("chi", self._scope(self._payments()))
        period = read_period(self.text, self.today)
        now = self._inside(scope.payments, period.start, period.end)
        total, facts = sum(p.amount for p in now), []
        if period.previous:
            before = sum(p.amount for p in self._inside(scope.payments, *period.previous))
            gap = total - before
            more = "bằng nhau" if gap == 0 else f"{'nhiều' if gap > 0 else 'ít'} hơn {money(abs(gap))}"
            facts.append(Fact(label=period.previous_label.capitalize(), value=f"{money(before)}, {'kỳ này ' if gap else ''}{more}"))
        if not scope.label and not income:
            groups = Counter()
            for payment in now:
                groups[payment.category] += payment.amount
            facts += [Fact(label=CATEGORY_LABELS[code], value=money(amount)) for code, amount in groups.most_common(3)]
        about_what = f" cho {scope.label}" if scope.label else ""
        label = period.label[0].upper() + period.label[1:]
        return dict(title=f"{label}: đã {verb} {money(total)}{about_what}",
                    message=f"Tính từ {len(now)} giao dịch trong sổ." if now else "Chưa có giao dịch nào như vậy trong sổ.",
                    facts=facts, open="ledger")

    def _largest(self) -> dict:
        period = read_period(self.text, self.today)
        scope = self._scope(self._payments())
        found = sorted(self._inside(scope.payments, period.start, period.end), key=lambda p: p.amount, reverse=True)[:3]
        label = period.label[0].upper() + period.label[1:]
        if not found:
            return dict(title=f"{label}: chưa có khoản chi nào", open="ledger")
        return dict(title=f"{label}: khoản lớn nhất là {money(found[0].amount)}", open="ledger",
                    facts=[Fact(label=f"{self._name(p)} · {short_day(p.day)}", value=money(p.amount)) for p in found])

    @staticmethod
    def _name(payment: Payment) -> str:
        from .app import CATEGORY_LABELS
        text = payment.content.strip()
        return (text if len(text) <= 60 else text[:57] + "…") or CATEGORY_LABELS[payment.category]

    def _balance(self) -> dict:
        data = OwnedWallets(self.db, self.owner, self.app.state.clock.now).balances()
        known = [wallet for wallet in data["items"] if wallet["balance_vnd"] is not None]
        if not known:
            return dict(title="Chưa biết số dư", message="Nhập số dư ban đầu của ví để hệ thống tính tiếp.", open="wallets")
        missing = len(data["items"]) - len(known)
        return dict(title=f"Đang có {money(sum(w['balance_vnd'] for w in known))}", open="wallets",
                    message=f"Chưa tính {missing} ví vì chưa có số dư ban đầu." if missing else
                    "" if data["complete"] else "Có ví ngân hàng chưa đồng bộ xong, số này có thể cũ.",
                    facts=[Fact(label=w["name"], value=money(w["balance_vnd"])) for w in known])

    def _unusual(self) -> dict:
        with self.db.connect() as conn:
            waiting = pending_alerts(conn, self.owner.user_id, 3) if self.db.risk_enabled else []
        if waiting:
            return dict(title="Có giao dịch ngân hàng cần bạn xác nhận", open="alerts", warning=True,
                        message="Mở Cảnh báo để trả lời bạn có thực hiện hay không.",
                        facts=[Fact(label=f"{w['bank_code']} · {short_day(date.fromisoformat(w['timestamp'][:10]))}",
                                    value=money(w["amount_vnd"])) for w in waiting])
        found, _ = OwnedMl(self.db, self.owner, self.app.state.ml_bundle).anomalies(None)
        if found.status != "ok":
            return dict(title="Chưa kiểm tra được khoản bất thường", message="Mô hình chưa sẵn sàng.", open="alerts")
        with self.db.connect() as conn:
            answered = {row[0] for row in conn.execute("SELECT transaction_id FROM anomaly_feedback WHERE user_id=?",
                                                       (self.owner.user_id,))}
        payments = {p.transaction_id: p for p in self.view.payments}
        review = [(payments[i.transaction_id], i.reasons) for i in found.items if i.is_anomaly and i.review_group == "review"
                  and i.transaction_id not in answered and i.risk_alert_id is None and i.transaction_id in payments]
        if not review:
            return dict(title="Không có khoản nào cần xem lại", message="Mọi khoản khác thường đã được bạn trả lời hoặc là khoản định kỳ.",
                        open="alerts")
        review.sort(key=lambda item: item[0].day, reverse=True)
        return dict(title=f"Có {len(review)} khoản nên xem lại", open="alerts", warning=True,
                    message=f"Khoản mới nhất: {review[0][1][0]}." if review[0][1] else "",
                    facts=[Fact(label=f"{self._name(p)} · {short_day(p.day)}", value=money(p.amount)) for p, _ in review[:3]])

    # Looking ahead ----------------------------------------------------------------

    def _left(self) -> dict:
        room = self.view.room
        if room.status == "not_configured":
            return dict(title="Chưa có ngân sách tháng", open="savings",
                        message=f"Tháng này đã chi {money(room.spent_vnd)}. Đặt ngân sách để biết còn được tiêu bao nhiêu.")
        facts = [Fact(label="Ngân sách tháng", value=money(room.budget_vnd)), Fact(label="Đã chi", value=money(room.spent_vnd)),
                 Fact(label="Khoản định kỳ sắp tới", value=money(room.bills_vnd))]
        if room.status == "over":
            return dict(title=f"Không còn phần để tiêu thêm, thiếu {money(-room.left_vnd)}", warning=True, open="forecast",
                        message="Đã trừ các khoản định kỳ còn phải trả trong tháng.", facts=facts)
        level = self.view.level()
        return dict(title=f"Còn {money(room.left_vnd)}, mỗi ngày nên tối đa {about(room.per_day_vnd)}", facts=facts, open="forecast",
                    warning=level == "likely", message=f"Tính cho {room.days_left} ngày còn lại của tháng"
                    + (f", khả năng vượt khoảng {round(self.view.shown() * 100)}%." if level else "."))

    def _forecast(self) -> dict:
        if re.search(r"\btuan\b|\b(?:7|bay|may) ngay\b", self.flat):
            return self._week()
        expected, room = self.view.expected(), self.view.room
        if expected is None:
            return dict(title="Chưa ước tính được cuối tháng này", open="forecast",
                        message="Cần ghi đủ ít nhất một tháng, từ ngày 1, để so với tháng này.")
        facts = [Fact(label="Có thể từ", value=f"{about(expected.low_vnd)} đến {about(expected.high_vnd)}"),
                 Fact(label="Đã chi", value=money(room.spent_vnd))]
        message = "Đặt ngân sách để biết khả năng vượt."
        if expected.level:
            facts.append(Fact(label="Ngân sách tháng", value=money(room.budget_vnd)))
            message = {"over": "Đã vượt ngân sách.", "unsure": "Chưa rõ có vượt ngân sách không", "watch": "Vẫn cần để ý ngân sách",
                       "likely": "Nhiều khả năng vượt ngân sách", "unlikely": "Nhiều khả năng trong ngân sách"}[expected.level]
            if expected.level != "over":
                message += f": khả năng vượt khoảng {round(expected.chance_over * 100)}%."
        return dict(title=f"Cả tháng {self.today.month} dự kiến chi {about(expected.predicted_vnd)}", message=message, facts=facts,
                    warning=expected.level in ("over", "likely", "watch"), open="forecast")

    def _week(self) -> dict:
        result = OwnedMl(self.db, self.owner, self.app.state.ml_bundle, self.app.state.forecaster).forecast(self.today, self.now)
        if result.predicted_total_vnd is None:
            return dict(title="Chưa đủ lịch sử để dự báo 7 ngày", open="forecast",
                        message="Ghi thu chi thêm vài ngày nữa để hệ thống có dữ liệu.")
        personal, facts = result.personal, []
        if personal and personal.low_vnd is not None and personal.high_vnd is not None:
            facts.append(Fact(label="Có thể từ", value=f"{about(personal.low_vnd)} đến {about(personal.high_vnd)}"))
        return dict(title=f"7 ngày tới dự kiến chi {about(result.predicted_total_vnd)}", facts=facts, open="forecast",
                    message=f"Từ {short_day(result.forecast_start_date)} đến {short_day(result.forecast_end_date)}.")

    def _bills(self) -> dict:
        days = 1 if re.search(r"\b(?:hom nay|mai)\b", self.flat) else 7 if re.search(r"\btuan\b|\b7 ngay\b", self.flat) else 30
        due = bills_due(self.view.bills, self.today, days)
        only = self._scope([bill.last for bill, _ in due]) if due else Scope([], "")
        if only.label and only.payments:
            ids = {p.transaction_id for p in only.payments}
            due = [(bill, day) for bill, day in due if bill.last.transaction_id in ids]
        when = {1: "Hôm nay và ngày mai", 7: "7 ngày tới", 30: "30 ngày tới"}[days]
        if not due:
            return dict(title=f"{when}: không có khoản định kỳ nào đến hạn", open="forecast",
                        message="Hệ thống tự nhận ra khoản định kỳ sau hai đến ba tháng trả đều.")
        return dict(title=f"{when}: cần khoảng {about(sum(bill.last.amount for bill, _ in due))}", open="forecast",
                    facts=[Fact(label=f"{self._name(bill.last)} · khoảng {short_day(day)}", value=money(bill.last.amount)) for bill, day in due[:5]])

    # Deciding ---------------------------------------------------------------------

    def _budget(self) -> dict | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM budgets WHERE user_id=?", (self.owner.user_id,)).fetchone()
        return dict(row) if row else None

    def _savings(self) -> dict:
        from .app import CATEGORY_LABELS
        with self.db.connect() as conn:
            plan: SavingsAdvice = savings_advice(self.view.start, self.today, [
                (day, amount) for day, amount, _ in read_incomes(conn, self.owner.user_id, self.today)], read_payments(
                    conn, self.owner.user_id, self.today))
        option = next((o for o in plan.options if o.key == plan.recommended), None)
        if option is None:
            return dict(title="Chưa đủ dữ liệu để gợi ý" if plan.status != "ready" else "Chi tiêu đang cao hơn thu nhập", open="savings",
                        message={"short_history": f"Đã có {plan.months_used}/{plan.months_required} tháng ghi trọn vẹn.",
                                 "no_income": "Các tháng gần đây chưa ghi khoản thu nào.",
                                 "ready": "Mở Tiết kiệm để xem từng danh mục có thể giảm."}[plan.status])
        kept = plan.income_vnd - option.essential_vnd - option.optional_vnd
        cuts = sorted((c for c in option.categories if c.usual_vnd > c.planned_vnd), key=lambda c: c.planned_vnd - c.usual_vnd)
        facts = [Fact(label=f"{CATEGORY_LABELS[c.category]}", value=f"{money(c.usual_vnd)} còn {money(c.planned_vnd)}") for c in cuts[:3]]
        budget = self._budget()
        months = months_to_goal(budget["target_vnd"] - budget["current_savings_vnd"], kept) if budget and budget["target_vnd"] else None
        return dict(title=f"Mỗi tháng có thể để dành khoảng {about(kept)}", facts=facts, open="savings",
                    message="Tính từ chi tiêu thật của bạn, bằng cách bớt các khoản dưới đây."
                    + (f" Khoảng {months} tháng nữa đạt mục tiêu." if months else ""))

    def _afford(self) -> dict:
        amounts = read_amounts(self.text)
        if not amounts:
            return dict(title="Món đó giá bao nhiêu?", message="Viết kèm giá, ví dụ: mua tai nghe 1 triệu được không?")
        price, view = amounts[0].value, self.view
        room, balances = view.room, OwnedWallets(self.db, self.owner, self.app.state.clock.now).balances()
        held = balances["total_vnd"]
        if held is not None and price > held:
            return dict(title="Chưa đủ tiền", warning=True, open="wallets",
                        message=f"Các ví đang có {money(held)}, thiếu {money(price - held)}.")
        if room.status == "not_configured":
            message = "Đặt ngân sách tháng để hệ thống tính khả năng vượt."
            if view.seen:
                message = f"Bằng {price / view.seen.usual:.0%} mức chi cả tháng thường ngày của bạn. " + message
            return dict(title="Chưa có ngân sách để so", message=message, open="savings")
        after = max(0, room.left_vnd - price) // room.days_left
        facts = [Fact(label="Chi thường ngày tối đa", value=f"{about(room.per_day_vnd)} còn {about(after)} mỗi ngày")]
        before, chance = view.shown(), view.shown(price)
        if chance is not None:
            facts.append(Fact(label="Khả năng vượt ngân sách", value=f"{round(before * 100)}% lên {round(chance * 100)}%"))
        budget = self._budget()
        extra = extra_overspend(view, price)
        surplus = budget["monthly_income_vnd"] - budget["essential_expense_vnd"] - budget["discretionary_expense_vnd"]
        missing = budget["target_vnd"] - budget["current_savings_vnd"]
        now_months, then_months = months_to_goal(missing, surplus), months_to_goal(missing + extra, surplus)
        if now_months:
            facts.append(Fact(label="Thời gian đạt mục tiêu", value=f"{now_months} tháng" if then_months == now_months
                              else f"{now_months} lên {then_months} tháng"))
        fine = comfortable_price(view)
        next_month = (self.today.replace(day=28) + timedelta(days=4)).replace(day=1)
        level = view.level(price) if chance is not None else ("over" if price > room.left_vnd else None)
        if level in (None, "unlikely"):
            return dict(title="Mua được", facts=facts, open="forecast",
                        message=f"Nhớ giữ chi thường ngày dưới {about(after)} mỗi ngày." if after else "")
        wait = f"Đợi sang {short_day(next_month)} để tính vào ngân sách tháng sau"
        cut = f"Nếu vẫn mua, chi thường ngày chỉ còn {about(after)} mỗi ngày." if after else "Nếu vẫn mua, sẽ không còn phần cho chi thường ngày."
        cheaper = f", hoặc chọn món khoảng {about(fine)} trở xuống" if fine >= 50_000 and fine >= price * 0.2 else ""
        return dict(title="Nên cân nhắc" if level == "unsure" else "Nên đợi", warning=level != "unsure", facts=facts, open="forecast",
                    message=f"{wait}{cheaper}. {cut}")

    def _other(self) -> dict:
        return dict(title="Câu này ngoài phạm vi của Sổ Mây",
                    message="Hệ thống chỉ trả lời về thu chi của bạn: ghi khoản chi, xem đã chi, còn được tiêu, số dư, dự báo, "
                            "khoản đến hạn, khoản bất thường, cách tiết kiệm và tính thử trước khi mua.")


def months_to_goal(missing: int, monthly: int) -> int | None:
    if missing <= 0 or monthly <= 0:
        return None
    return -(-missing // monthly)


def extra_overspend(view: MonthView, price: int) -> int:
    """How much more the month would exceed the budget because of this purchase."""
    room, expected = view.room, view.expected()
    if expected is None:
        return max(0, price - max(0, room.left_vnd))
    return max(0, expected.predicted_vnd + price - room.budget_vnd) - max(0, expected.predicted_vnd - room.budget_vnd)


def comfortable_price(view: MonthView, step: int = 50_000) -> int:
    """The largest purchase that still most likely stays within the budget."""
    if view.chance_over() is None or view.level() != "unlikely":
        return 0
    low, high = 0, max(0, view.room.budget_vnd - view.room.spent_vnd) // step + 1
    while high - low > 1:
        middle = (low + high) // 2
        low, high = (middle, high) if view.level(middle * step) == "unlikely" else (low, middle)
    return low * step


def read_examples(conn, user_id: str) -> dict[str, str]:
    rows = conn.execute("SELECT sentence,meaning FROM assistant_examples WHERE user_id=? ORDER BY taught_at DESC,sentence LIMIT ?",
                        (user_id, MAX_OWN)).fetchall()
    return {row["sentence"]: row["meaning"] for row in reversed(rows)}


def understand(assistant: Assistant | None, text: str, own: dict[str, str]) -> Understood:
    if assistant is not None:
        return assistant.understand(text, own)
    # Without the model, sentences that were taught still work and everything else is asked.
    known, rest = own.get(mask(text)), tuple((m, 0.0) for m in MEANINGS)
    return Understood(((known, 1.0), *(r for r in rest if r[0] != known)), True, "memory") if known else Understood(rest, False, "shared")


def register_assistant(app, current_user, bearer):
    @app.post("/assistant/ask", response_model=AssistantReply, operation_id="askAssistant", tags=["Assistant"],
              responses={status: {"model": ErrorResponse} for status in (401, 403, 422)}, dependencies=[Depends(bearer)])
    def ask(payload: Ask, request: Request, response: Response, owner=Depends(current_user)) -> AssistantReply:
        """Answer one sentence, or offer choices when unsure. Never changes the ledger."""
        response.headers["Cache-Control"] = "no-store"
        now, db, sentence = app.state.clock.now(), app.state.db, mask(payload.text)
        with db.connect() as conn:
            own = read_examples(conn, owner.user_id)
        if payload.meaning is not None and sentence:
            own.pop(sentence, None)
            own[sentence] = payload.meaning
            with db.connect() as conn, conn:
                conn.execute("""INSERT INTO assistant_examples(user_id,sentence,meaning,taught_at) VALUES (?,?,?,?)
                    ON CONFLICT(user_id,sentence) DO UPDATE SET meaning=excluded.meaning,taught_at=excluded.taught_at""",
                             (owner.user_id, sentence, payload.meaning, now.isoformat()))
        found = understand(app.state.assistant, payload.text, own)
        meaning = payload.meaning or (found.meaning if found.sure else None)
        question_id = payload.question_id
        try:
            with db.connect() as conn, conn:
                if payload.meaning is None:
                    question_id = conn.execute(
                        "INSERT INTO assistant_questions(user_id,asked_at,meaning,source,outcome) VALUES (?,?,?,?,?)",
                        (owner.user_id, now.isoformat(), meaning, found.source, "direct" if meaning else "asked")).lastrowid
                elif question_id is not None:
                    conn.execute("""UPDATE assistant_questions SET outcome=CASE WHEN outcome='direct' AND meaning<>? THEN 'corrected'
                        ELSE outcome END, meaning=? WHERE question_id=? AND user_id=?""",
                                 (payload.meaning, payload.meaning, question_id, owner.user_id))
        except sqlite3.OperationalError:
            # A busy database must not hide the answer.
            logger.warning("Could not store the question", exc_info=True)
        choices = [Choice(meaning=m, label=LABELS[m]) for m, _ in found.ranked]
        if meaning is None:
            outside = found.meaning == OUTSIDE and found.ranked[0][1] > 0
            return AssistantReply(question_id=question_id, status="choose", title="Ý bạn là…?",
                                  message=OUT_OF_SCOPE if outside else "", choices=[c for c in choices if not outside or c.meaning != OUTSIDE])
        answer = Answers(app, owner, now, payload.text).answer(meaning)
        return AssistantReply(**{"status": "answer", "question_id": question_id, "meaning": meaning, "understood_as": LABELS[meaning],
                                 "learned": payload.meaning is None and found.source != "shared", "choices": choices, **answer})
