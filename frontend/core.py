from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP
import re
import pandas as pd

REQUIRED = ["transaction_id", "date", "type", "amount", "category"]


def validate_transaction(item, existing=()):
    missing = [key for key in REQUIRED if key not in item or pd.isna(item[key]) or not str(item[key]).strip()]
    if missing:
        raise ValueError("Thiếu trường: " + ", ".join(missing))
    record = item.copy()
    day = str(record["date"]).strip()
    if (not day.isascii() or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day)
            or pd.isna(pd.to_datetime(day, format="%Y-%m-%d", errors="coerce"))):
        raise ValueError("ngày phải theo YYYY-MM-DD")
    amount = str(record["amount"]).strip()
    if not re.fullmatch(r"[0-9]+", amount) or len(amount) > 16 or not 0 < int(amount) <= 2**53:
        raise ValueError("Số tiền phải là số nguyên VND dương, không có dấu phân cách; ví dụ 150.000 nhập thành 150000")
    if record["type"] not in ("income", "expense", "transfer"):
        raise ValueError("type phải là income, expense hoặc transfer")
    if record["transaction_id"] in existing:
        raise ValueError("trùng transaction_id trong tài khoản")
    record["date"] = day
    record["amount"] = int(amount)
    record["note"] = "" if pd.isna(record.get("note")) else str(record.get("note", ""))
    return record


def savings(goal, saved, income, essential, optional):
    # Decimal prevents floating-point error from rounding a whole-month result up.
    goal, saved, income, essential, optional = (
        Decimal(str(value)) for value in (goal, saved, income, essential, optional)
    )
    rows = []
    for label, pct in [("Giữ nguyên", Decimal("0")), ("Giảm 10% chi tùy chọn", Decimal("0.1")), ("Giảm 20% chi tùy chọn", Decimal("0.2"))]:
        discounted_optional = (optional * (1 - pct)).to_integral_value(rounding=ROUND_CEILING)
        cost = essential + discounted_optional
        monthly = income - cost
        remaining = max(Decimal(0), goal - saved)
        months = 0 if remaining == 0 else int((remaining / monthly).to_integral_value(rounding=ROUND_CEILING)) if monthly > 0 else None
        rows.append({"scenario": label, "cost": cost, "monthly": monthly, "months": months})
    return rows


def money(n):
    rounded = Decimal(str(n)).quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    return f"{rounded:,.0f}".replace(",", ".") + " VND"
