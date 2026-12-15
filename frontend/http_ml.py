"""F3/F4 pages backed by real model inference and SQLite feedback."""

from datetime import datetime, timedelta, timezone

import streamlit as st

from core import money
from http_client import HttpApiError


def forecast_page(client) -> None:
    st.title("Dự báo tổng chi 7 ngày")
    demo = client.user.get("demo_context")
    default = demo["forecast_as_of_date"] if demo else datetime.now(timezone(timedelta(hours=7))).date().isoformat()
    with st.form("forecast"):
        origin = st.text_input("Ngày gốc dự báo (YYYY-MM-DD)", value=default)
        if st.form_submit_button("Chạy dự báo"):
            st.session_state.forecast_origin = origin
    result = client.forecast(st.session_state.get("forecast_origin", default))
    st.caption(f"Ngày gốc {result['as_of_date']} · Khoảng {result['forecast_start_date']} – {result['forecast_end_date']} · {result['model_name']} · {result['model_version']}")
    if demo:
        st.caption("Ngày demo lấy từ metadata dữ liệu mô phỏng; kết quả không phải đánh giá độc lập trên dữ liệu thực.")
    if result["status"] == "insufficient_data":
        st.info(f"Chưa đủ lịch sử đã xác nhận: {result['days_available']} ngày; cần {result['min_days_required']} ngày.")
    else:
        if result["status"] == "fallback_baseline":
            st.info("Dự báo cơ sở: dùng tổng chi 7 ngày gần nhất.")
        st.metric("Tổng chi dự kiến (7 ngày)", money(result["predicted_total_vnd"]))
    st.write(result["limitations_note"])
    st.caption("Đơn vị VND · Ngày gốc là mốc lịch sử, không phải thời gian tạo dự báo. Không quy đổi thành dự báo tháng.")


def anomalies_page(client) -> None:
    st.title("Giao dịch cần xem xét")
    batch = client.anomalies()
    st.caption(batch["disclaimer"])
    if batch["status"] == "model_unavailable":
        st.info("Mô hình phát hiện bất thường chưa sẵn sàng. Các chức năng thu chi vẫn có thể sử dụng.")
        return
    alerts = [item for item in batch["items"] if item["is_anomaly"]]
    st.caption(f"Đã chấm {batch['total_evaluated']} giao dịch chi · Đánh dấu {batch['flagged_count']} · {batch['model_version']}")
    exported = client.feedback_export()
    records = client.feedback_records(exported)
    st.download_button("Xuất feedback CSV", exported, file_name="feedback.csv", mime="text/csv")
    if not alerts:
        st.info("Không có giao dịch được đánh dấu trong kết quả này.")
        st.session_state.pop("alert_snapshot", None)
        return
    selected = st.selectbox("Chọn cảnh báo", [item["transaction_id"] for item in alerts])
    if st.button("Mở / tải lại chi tiết"):
        detail, fingerprint = client.alert_detail(selected)
        st.session_state.alert_snapshot = (detail, fingerprint)
    snapshot = st.session_state.get("alert_snapshot")
    if snapshot is None or snapshot[0]["items"][0]["transaction_id"] != selected:
        st.info("Mở chi tiết để kiểm tra và xác nhận cảnh báo.")
        return
    detail, fingerprint = snapshot
    item = detail["items"][0]
    st.subheader(f"{item['transaction_id']} · {money(item['amount_vnd'])}")
    st.write(f"{item['timestamp']} · {item['category']}")
    st.write(f"Điểm bất thường {item['anomaly_score']:.5f} · Ngưỡng {item['threshold']:.5f}")
    st.caption("Điểm bất thường không phải xác suất gian lận.")
    for reason in item["reasons"]:
        st.write(reason)
    saved = next((row for row in records if row["transaction_id"] == selected and row["model_version"] == detail["model_version"]), None)
    if saved:
        st.success("Đã lưu SQLite: " + ("Đúng" if saved["is_confirmed_anomaly"] else "Sai"))
        st.caption(f"{saved['model_version']} · {saved['created_at']}")
    st.caption("Đúng: cần xem xét. Sai: không thấy bất thường. Bạn có thể đổi phản hồi.")
    yes, no = st.columns(2)
    clicked_yes = yes.button("Đúng", disabled=not item["is_anomaly"])
    clicked_no = no.button("Sai", disabled=not item["is_anomaly"])
    choice = True if clicked_yes else False if clicked_no else None
    if choice is not None:
        try:
            client.save_feedback(selected, choice, detail["model_version"], fingerprint)
        except HttpApiError as exc:
            if exc.status in (404, 409, 503):
                st.session_state.pop("alert_snapshot", None)
                st.warning("Chưa lưu phản hồi. Tải lại chi tiết và xác nhận mới.")
            raise
        st.session_state.notice = "Đã lưu feedback vào SQLite."
        st.rerun()
