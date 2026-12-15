"""Các ca D4-02 còn thiếu bằng chứng từ bộ nghiệm thu K3-02."""

import hashlib
import json
import shutil
import subprocess
import sys

import httpx
from playwright.sync_api import expect
import pytest

from acceptance.test_browser import ROOT, button, db_rows, login, nav, stats_period, upload

STAMP = "2026-11-01T12:00:00+07:00"
CSV_HEADER = b"transaction_id,timestamp,type,amount_vnd,category,is_internal_transfer\n"


def transaction_row(txid, *, day="2026-11-01", kind="expense", amount=1000, category="food"):
    return {
        "transaction_id": txid, "timestamp": f"{day}T12:00:00+07:00",
        "type": kind, "amount_vnd": amount, "category": category,
        "is_internal_transfer": False, "note": None,
    }


def observe(record_property, **outcome):
    record_property("observed", json.dumps(outcome, ensure_ascii=False))


def import_http(api, content):
    return api.post("/transactions/import", files={"file": ("qa.csv", content, "text/csv")})


def transaction_count(services):
    return db_rows(services, "SELECT count(*) FROM transactions")[0][0]


@pytest.mark.parametrize(
    "field,value",
    [("amount_vnd", 0), ("amount_vnd", -1), ("category", None)],
    ids=["T02", "T03", "T04"],
)
def test_transaction_validation(services, record_property, field, value):
    row = transaction_row("qa26-invalid")
    if value is None:
        row.pop(field)
    else:
        row[field] = value
    with services.api() as api:
        response = api.post("/transactions", json=row)
    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert field in {detail["field"] for detail in error["details"]}
    assert not db_rows(services, "SELECT 1 FROM transactions WHERE transaction_id='qa26-invalid'")
    observe(record_property, status=response.status_code, field=field, persisted=False)


def test_T07_combined_filters(page, services, record_property):
    with services.api() as api:
        for row in (
            transaction_row("qa26-match"),
            transaction_row("qa26-other-day", day="2026-11-02"),
            transaction_row("qa26-other-type", kind="income"),
            transaction_row("qa26-other-category", category="shopping"),
        ):
            response = api.post("/transactions", json=row)
            assert response.status_code == 201, response.text
    login(page)
    nav(page, "Thu chi")
    page.get_by_label("Từ ngày (YYYY-MM-DD)", exact=True).fill("2026-11-01")
    page.get_by_label("Đến ngày (YYYY-MM-DD)", exact=True).fill("2026-11-01")
    page.get_by_label("Lọc loại", exact=True).click()
    page.get_by_role("option", name="expense", exact=True).click()
    page.get_by_label("Lọc danh mục", exact=True).click()
    page.get_by_role("option", name="Ăn uống", exact=True).click()
    button(page, "Áp dụng bộ lọc")
    table = page.get_by_role("table", name="Giao dịch", exact=True)
    expect(table).to_contain_text("qa26-match")
    expect(table.get_by_role("row")).to_have_count(2)  # Header and matching data.
    expect(page.get_by_text("Tổng 1 giao dịch", exact=False)).to_be_visible()
    observe(record_property, total=1, transaction_id="qa26-match")


def test_T09_csv_three_row_errors(services, record_property):
    content = CSV_HEADER + (
        f"qa26-valid,{STAMP},expense,100,food,false\n"
        "qa26-bad-date,bad,expense,100,food,false\n"
        f"qa26-negative,{STAMP},expense,-1,food,false\n"
        f"qa26-no-category,{STAMP},expense,100,,false\n"
    ).encode()
    baseline = transaction_count(services)
    with services.api() as api:
        response = import_http(api, content)
    assert response.status_code == 422, response.text
    result = response.json()
    errors = {(item["line"], item["field"]) for item in result["errors"]}
    assert {(3, "timestamp"), (4, "amount_vnd"), (5, "category")} <= errors
    assert result["accepted"] == 0 and transaction_count(services) == baseline
    assert not db_rows(services, "SELECT 1 FROM transactions WHERE transaction_id='qa26-valid'")
    observe(record_property, accepted=0, line_fields=sorted(errors), count=baseline)


def test_T12_ui_wrong_password(page, record_property):
    page.get_by_label("Mật khẩu", exact=True).fill("not-the-demo-password")
    button(page, "Đăng nhập")
    expect(page.get_by_text("INVALID_CREDENTIALS", exact=False)).to_be_visible()
    expect(page.get_by_role("button", name="Đăng nhập", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Đăng xuất / đổi tài khoản")).to_have_count(0)
    observe(record_property, error="INVALID_CREDENTIALS", remains_on_login=True)


def test_T15_api_without_session(services, record_property):
    paths = ["/transactions", "/stats", "/forecast?as_of_date=2026-08-21", "/anomalies"]
    with httpx.Client(base_url=services.api_url, timeout=10, trust_env=False) as anonymous:
        results = {path: anonymous.get(path) for path in paths}
    for response in results.values():
        assert response.status_code == 401
        assert response.json()["error"]["code"] == "UNAUTHENTICATED"
    observe(record_property, statuses={path: response.status_code for path, response in results.items()})


def set_budget(page, *, target, saved, optional):
    nav(page, "Tiết kiệm")
    fields = {
        "Mục tiêu (VND)": target, "Đã tiết kiệm (VND)": saved,
        "Thu nhập mỗi tháng (VND)": 8000000, "Chi thiết yếu mỗi tháng (VND)": 4000000,
        "Chi tùy chọn mỗi tháng (VND)": optional,
    }
    for label, amount in fields.items():
        page.get_by_label(label, exact=True).fill(str(amount))
    button(page, "Lưu và so sánh kịch bản")


def test_T18_five_months(page, services, record_property):
    login(page)
    set_budget(page, target=12000000, saved=2000000, optional=2000000)
    expect(page.get_by_test_id("stMetricValue").first).to_have_text("5 tháng")
    with services.api() as api:
        response = api.get("/budget")
    assert response.status_code == 200, response.text
    budget = response.json()["budget"]
    assert (
        budget["target_vnd"] - budget["current_savings_vnd"],
        budget["monthly_income_vnd"] - budget["essential_expense_vnd"] - budget["discretionary_expense_vnd"],
    ) == (10000000, 2000000)
    observe(record_property, remaining_vnd=10000000, monthly_savings_vnd=2000000, months=5)


def test_T19_target_already_reached(page, record_property):
    login(page)
    set_budget(page, target=2000000, saved=2000000, optional=3000000)
    expect(page.get_by_test_id("stMetricValue")).to_have_text(["0 tháng"] * 3)
    observe(record_property, goal_vnd=2000000, saved_vnd=2000000, months=[0, 0, 0])


def test_T22_forecast_range_and_amount(page, services, record_property):
    login(page)
    nav(page, "Dự báo")
    with services.api() as api:
        response = api.get("/forecast", params={"as_of_date": "2026-08-21"})
    assert response.status_code == 200, response.text
    result = response.json()
    assert (
        result["status"], result["as_of_date"], result["forecast_start_date"], result["forecast_end_date"],
        result["horizon_days"], result["model_version"],
    ) == ("ok", "2026-08-21", "2026-08-22", "2026-08-28", 7, "v1.0.0")
    assert round(result["predicted_total_vnd"]) == 709187
    expect(page.get_by_text("Khoảng 2026-08-22 – 2026-08-28", exact=False)).to_be_visible()
    expect(page.get_by_test_id("stMetricValue")).to_have_text("709.187 VND")
    observe(record_property, **{k: result[k] for k in (
        "status", "as_of_date", "forecast_start_date", "forecast_end_date",
        "horizon_days", "model_version", "predicted_total_vnd",
    )})


def test_T24_flagged_transaction_context(page, services, record_property):
    login(page)
    nav(page, "Cảnh báo")
    button(page, "Mở / tải lại chi tiết")
    with services.api() as api:
        response = api.get("/anomalies")
    assert response.status_code == 200, response.text
    batch = response.json()
    first = next(item for item in batch["items"] if item["is_anomaly"])
    assert first["reasons"]
    expect(page.get_by_role("heading", name=first["transaction_id"], exact=False)).to_be_visible()
    expect(page.get_by_text(f"{first['timestamp']} · {first['category']}", exact=True)).to_be_visible()
    expect(page.get_by_text(
        f"Điểm bất thường {first['anomaly_score']:.5f} · Ngưỡng {first['threshold']:.5f}", exact=True,
    )).to_be_visible()
    for reason in first["reasons"]:
        expect(page.get_by_text(reason, exact=True).first).to_be_visible()
    observe(record_property, id=first["transaction_id"], score=first["anomaly_score"],
            threshold=first["threshold"], reasons=len(first["reasons"]))


def test_T28_missing_seed_data(tmp_path, template_db, record_property):
    db = tmp_path / "qa.sqlite3"
    shutil.copyfile(template_db, db)
    manifest = tmp_path / "manifest.json"
    shutil.copyfile(ROOT / "data/demo/k1_demo_manifest.json", manifest)
    before = hashlib.sha256(db.read_bytes()).hexdigest()
    result = subprocess.run(
        [sys.executable, "-m", "finance_api", "--db-path", str(db), "seed-demo", "--manifest", str(manifest)],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", timeout=30,
    )
    assert result.returncode == 1 and "k1_demo_transactions.csv" in result.stderr, result.stderr
    assert hashlib.sha256(db.read_bytes()).hexdigest() == before
    (tmp_path / "startup.log").write_text(result.stderr, encoding="utf-8")
    observe(record_property, returncode=result.returncode, missing_file="k1_demo_transactions.csv",
            database_sha256_unchanged=True)


def test_T29_ui_invalid_utf8(page, services, record_property):
    login(page)
    baseline = transaction_count(services)
    upload(page, b"\xff\xfeinvalid", "invalid-encoding.csv")
    expect(page.get_by_text("CSV bị từ chối toàn bộ.", exact=False)).to_be_visible()
    expect(page.get_by_text("Số dòng chấp nhận: 0", exact=True)).to_be_visible()
    expect(page.get_by_test_id("stException")).to_have_count(0)
    page.screenshot(path=str(services.directory / "invalid-csv.png"), full_page=True)
    nav(page, "Dashboard")
    expect(page.get_by_role("heading", name="Tổng quan tài chính")).to_be_visible()
    assert transaction_count(services) == baseline
    observe(record_property, accepted=0, dashboard_reachable=True, count=baseline)


def test_T32_duplicate_same_file(services, record_property):
    body = CSV_HEADER + (
        f"qa26-duplicate,{STAMP},expense,100,food,false\n"
        f"qa26-duplicate,{STAMP},expense,999,food,false\n"
    ).encode()
    with services.api() as api:
        response = import_http(api, body)
    assert response.status_code == 422, response.text
    result = response.json()
    lines = {item["line"] for item in result["errors"] if item["code"] == "DUPLICATE_TRANSACTION"}
    assert result["accepted"] == 0 and lines == {2, 3}
    assert not db_rows(services, "SELECT 1 FROM transactions WHERE transaction_id='qa26-duplicate'")
    observe(record_property, accepted=0, duplicate_lines=sorted(lines))


def test_T34_csv_without_note(services, record_property):
    body = CSV_HEADER + f"qa26-no-note,{STAMP},expense,100,food,false\n".encode()
    with services.api() as api:
        response = import_http(api, body)
    assert response.status_code == 200 and response.json()["accepted"] == 1, response.text
    assert db_rows(
        services, "SELECT user_id,note FROM transactions WHERE transaction_id='qa26-no-note'",
    ) == [("user_001", None)]
    observe(record_property, accepted=1, owner="user_001", note=None)


def test_T35_csv_file_shape(services, record_property):
    variants = {
        "empty": b"", "wrong_header": b"a,b\n", "invalid_utf8": b"\xff\xfeabc",
        "semicolon": CSV_HEADER.replace(b",", b";"),
    }
    baseline = transaction_count(services)
    with services.api() as api:
        for raw in variants.values():
            response = import_http(api, raw)
            assert response.status_code == 422, response.text
            assert response.json()["accepted"] == 0 and response.json()["errors"]
    assert transaction_count(services) == baseline
    observe(record_property, statuses={name: 422 for name in variants}, accepted=0, count=baseline)


def test_T36_amount_group_separator(services, record_property):
    body = CSV_HEADER + f'qa26-grouped,{STAMP},expense,"1,000",food,false\n'.encode()
    with services.api() as api:
        response = import_http(api, body)
    assert response.status_code == 422, response.text
    result = response.json()
    assert result["accepted"] == 0
    assert any(item["field"] == "amount_vnd" and item["line"] == 2 for item in result["errors"])
    assert not db_rows(services, "SELECT 1 FROM transactions WHERE transaction_id='qa26-grouped'")
    observe(record_property, status=422, accepted=0, field="amount_vnd", line=2)


def test_T37_new_spending_when_previous_is_zero(page, services, record_property):
    login(page)
    upload(page)
    stats_period(page)
    expect(page.get_by_text("Phát sinh chi mới; kỳ trước bằng 0.", exact=True)).to_be_visible()
    with services.api() as api:
        response = api.get("/stats", params={"start_date": "2026-11-01", "end_date": "2026-11-30"})
    assert response.status_code == 200, response.text
    comparison = response.json()["comparison"]
    assert (
        comparison["status"], comparison["previous_expense_vnd"],
        comparison["current_expense_vnd"], comparison["change_percent"],
    ) == ("new_spending", 0, 750000, None)
    observe(record_property, status="new_spending", previous_expense_vnd=0, current_expense_vnd=750000, change_percent=None)
