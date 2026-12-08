"""Integrated Sổ Mây UI. All account data comes from authenticated HTTP."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import uuid

import streamlit as st

from core import money
from http_client import HttpApiClient, HttpApiError
from http_reports import dashboard_page, savings_page
from http_ml import forecast_page, anomalies_page
from ui_components import data_table


VN_TZ = timezone(timedelta(hours=7))
st.set_page_config(page_title="Sổ Mây", page_icon=":material/account_balance_wallet:", layout="wide")
st.markdown("<style>" + Path(__file__).with_name("ui.css").read_text(encoding="utf-8") + "</style>", unsafe_allow_html=True)


def reset_view() -> None:
    for key in list(st.session_state):
        if key != "http_client":
            del st.session_state[key]


def show_error(exc: HttpApiError) -> None:
    if exc.status == 401 and exc.code != "INVALID_CREDENTIALS":
        reset_view()
        st.session_state.login_notice = "Phiên đã hết hạn. Vui lòng đăng nhập lại."
        st.rerun()
    st.error(f"{exc} ({exc.code})")
    if exc.retry_after:
        st.info(f"Thử lại sau {exc.retry_after} giây.")
    if exc.details:
        st.dataframe(exc.details, hide_index=True)
    if exc.csv_result:
        show_csv_result(exc.csv_result)


def show_csv_result(result: dict) -> None:
    st.write(f"Số dòng chấp nhận: {result['accepted']}")
    for name, label in (("errors", "Lỗi theo dòng"), ("warnings", "Cảnh báo")):
        if result[name]:
            st.write(label)
            st.dataframe(result[name], hide_index=True)


def transaction_fields(categories: list[dict], row: dict | None = None) -> dict:
    row = row or {}
    if not row:
        st.session_state.setdefault("create_timestamp", datetime.now(VN_TZ).isoformat(timespec="seconds"))
    timestamp = st.text_input("Thời điểm (ISO-8601, có múi giờ)",
                              value=row.get("timestamp", st.session_state.get("create_timestamp", "")),
                              key="edit_timestamp_" + row["transaction_id"] if row else "create_timestamp_input")
    kind = st.selectbox("Chiều giao dịch", ["expense", "income"],
                        index=["expense", "income"].index(row.get("type", "expense")),
                        format_func=lambda value: {"expense": "Chi", "income": "Thu"}[value])
    codes = [item["code"] for item in categories]
    labels = {item["code"]: item["label"] for item in categories}
    category = st.selectbox("Danh mục", codes, index=codes.index(row.get("category", "food")), format_func=labels.get)
    amount = st.number_input("Số tiền (VND)", min_value=1, max_value=9_007_199_254_740_991,
                             value=row.get("amount_vnd", 100000), step=1000)
    note = st.text_area("Ghi chú", value=row.get("note") or "", max_chars=2000)
    if category == "transfer":
        st.caption("Chuyển nội bộ: chiều Thu/Chi được giữ rõ ràng, không cộng vào thống kê thu chi.")
    return {"timestamp": timestamp, "type": kind, "amount_vnd": amount,
            "category": category, "is_internal_transfer": category == "transfer", "note": note or None}


def transactions_page(client: HttpApiClient) -> None:
    st.title("Thu chi")
    if st.session_state.pop("reset_create", False):
        for key in ("create_id", "create_timestamp", "create_id_input", "create_timestamp_input"):
            st.session_state.pop(key, None)
    if st.session_state.pop("reset_edit", False):
        st.session_state.pop("edit_transaction_id", None)
    categories = client.categories()
    labels = {item["code"]: item["label"] for item in categories}
    with st.form("filters"):
        start = st.text_input("Từ ngày (YYYY-MM-DD)")
        end = st.text_input("Đến ngày (YYYY-MM-DD)")
        kind = st.selectbox("Lọc loại", ["Tất cả", "expense", "income"])
        category = st.selectbox("Lọc danh mục", ["Tất cả", *labels], format_func=lambda value: labels.get(value, value))
        if st.form_submit_button("Áp dụng bộ lọc"):
            st.session_state.applied_transaction_filters = {key: value for key, value in
                                       (("start_date", start), ("end_date", end),
                                        ("type", "" if kind == "Tất cả" else kind),
                                        ("category", "" if category == "Tất cả" else category)) if value}
            st.session_state.page_offset = 0
    offset = st.session_state.get("page_offset", 0)
    page = client.transaction_page(st.session_state.get("applied_transaction_filters"), offset=offset)
    st.caption(f"Tổng {page['total']} giao dịch · Hiển thị {len(page['items'])} · VND · UTC+7")
    if page["items"]:
        data_table("Giao dịch", ["Mã", "Thời điểm", "Loại", "Danh mục", "Số tiền", "Ghi chú"],
                   [(row["transaction_id"], row["timestamp"], "Chuyển nội bộ" if row["is_internal_transfer"] else row["type"],
                     labels[row["category"]], money(row["amount_vnd"]), row["note"] or "") for row in page["items"]], numeric=(4,), scroll=True)
    else:
        st.info("Chưa có giao dịch trong khoảng đã chọn.")
    previous, following = st.columns(2)
    if previous.button("Trang trước", disabled=offset == 0):
        st.session_state.page_offset = max(0, offset - 50)
        st.rerun()
    if following.button("Trang sau", disabled=offset + 50 >= page["total"]):
        st.session_state.page_offset = offset + 50
        st.rerun()
    action = st.radio("Thao tác", ["Thêm", "Sửa / xóa", "Nhập CSV"], horizontal=True)
    if action == "Thêm":
        st.session_state.setdefault("create_id", uuid.uuid4().hex)
        with st.form("create"):
            txid = st.text_input("Mã giao dịch", value=st.session_state.create_id, key="create_id_input")
            fields = transaction_fields(categories)
            if st.form_submit_button("Lưu giao dịch"):
                client.create_transaction({"transaction_id": txid, **fields})
                st.session_state.reset_create = True
                st.session_state.notice = "Đã lưu giao dịch vào SQLite."
                st.rerun()
    elif action == "Sửa / xóa":
        txid = st.text_input("Mã giao dịch cần sửa / xóa", key="edit_transaction_id")
        if txid:
            row = client.transaction(txid)
            with st.form("edit_" + txid):
                fields = transaction_fields(categories, row)
                if st.form_submit_button("Lưu thay đổi"):
                    changes = {key: value for key, value in fields.items() if value != row.get(key)}
                    if changes:
                        client.patch_transaction(txid, changes)
                    st.session_state.notice = "Đã lưu thay đổi."
                    st.rerun()
            confirm = st.checkbox("Xác nhận xóa giao dịch và feedback liên quan", key="delete_" + txid)
            if st.button("Xóa giao dịch", disabled=not confirm):
                client.delete_transaction(txid)
                st.session_state.reset_edit = True
                st.session_state.notice = "Đã xóa giao dịch."
                st.rerun()
    else:
        st.caption("CSV UTF-8, tối đa 5 MiB / 10.000 dòng. Có lỗi hoặc trùng sẽ từ chối cả file.")
        st.code("transaction_id,timestamp,type,amount_vnd,category,is_internal_transfer,note")
        st.info("CSV chỉ có ngày cần bổ sung giờ/múi giờ; chuyển nội bộ cần chiều income/expense và category=transfer. Owner luôn lấy từ phiên.")
        upload = st.file_uploader("CSV canonical", type=["csv"])
        if st.button("Nhập toàn bộ CSV", disabled=upload is None):
            result = client.import_csv(upload.name, upload.getvalue())
            st.session_state.csv_result = result
            st.rerun()
        if "csv_result" in st.session_state:
            show_csv_result(st.session_state.csv_result)


if "http_client" not in st.session_state:
    st.session_state.http_client = HttpApiClient()
client = st.session_state.http_client
if "notice" in st.session_state:
    st.info(st.session_state.pop("notice"))
if "login_notice" in st.session_state:
    st.info(st.session_state.login_notice)

if client.user is None:
    st.title("Sổ Mây")
    st.caption("Demo kỹ thuật · Dữ liệu mô phỏng · Kết nối API và SQLite")
    with st.form("login"):
        account = st.selectbox("Tài khoản", ["U001", "U002", "U003"])
        password = st.text_input("Mật khẩu", type="password")
        submit = st.form_submit_button("Đăng nhập")
    if submit:
        try:
            client.login(account, password)
            reset_view()
            st.rerun()
        except HttpApiError as exc:
            show_error(exc)
    st.stop()

with st.sidebar:
    st.title("Sổ Mây")
    st.write(client.user["user_id"])
    page = st.radio("Điều hướng", ["Dashboard", "Thu chi", "Dự báo", "Cảnh báo", "Tiết kiệm"], key="navigation")
    if st.button("Đăng xuất / đổi tài khoản"):
        try:
            client.logout()
        except HttpApiError as exc:
            reset_view()
            st.session_state.notice = str(exc) + " Phiên trên máy đã được xóa."
            st.rerun()
        reset_view()
        st.rerun()

try:
    with st.spinner("Đang tải từ API…"):
        client.me()
        {"Dashboard": dashboard_page, "Thu chi": transactions_page, "Tiết kiệm": savings_page,
         "Dự báo": forecast_page, "Cảnh báo": anomalies_page}[page](client)
except HttpApiError as exc:
    show_error(exc)
