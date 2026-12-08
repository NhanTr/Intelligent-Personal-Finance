"""F2 statistics from the API and F5 scenarios from explicit saved assumptions."""

import streamlit as st

from core import money, savings
from ui_components import Share, data_table


def dashboard_page(client) -> None:
    st.title("Tổng quan tài chính")
    with st.form("stats_period"):
        start = st.text_input("Kỳ từ ngày (YYYY-MM-DD)")
        end = st.text_input("Kỳ đến ngày (YYYY-MM-DD)")
        if st.form_submit_button("Xem thống kê"):
            st.session_state.applied_stats_period = (start or None, end or None)
    result = client.stats(*st.session_state.get("applied_stats_period", (None, None)))
    labels = {item["code"]: item["label"] for item in client.categories()}
    period = result["period"]
    if period["start_date"] is None:
        st.info("Tài khoản chưa có giao dịch.")
    else:
        st.caption(f"Kỳ {period['start_date']} – {period['end_date']} · VND · UTC+7")
    totals = result["totals"]
    columns = st.columns(3)
    for column, (label, field) in zip(columns, (("Tổng thu", "income_vnd"), ("Tổng chi", "expense_vnd"), ("Chênh lệch thu − chi", "balance_vnd"))):
        column.metric(label, money(totals[field]))
    st.caption("Chênh lệch là thu trừ chi trong kỳ. Chuyển nội bộ không tính vào tổng thu hoặc chi. Đây là thống kê mô tả.")
    if result["categories"]:
        data_table("Chi theo danh mục", ["Danh mục", "Chi (VND)", "Tỷ trọng"],
                   [(labels[row["category"]], money(row["expense_vnd"]), Share(row["share"] * 100)) for row in result["categories"]], numeric=(1, 2))
    elif period["start_date"]:
        st.info("Không phát sinh chi trong kỳ.")
    if result["weeks"]:
        st.subheader("Xu hướng tuần")
        st.caption("Tuần ISO từ thứ Hai; cắt ở ranh giới kỳ, tuần không phát sinh bằng 0.")
        st.bar_chart(result["weeks"], x="week_start_date", y=["income_vnd", "expense_vnd"])
    comparison = result["comparison"]
    if comparison:
        st.subheader("So sánh kỳ cùng số ngày")
        previous = comparison["previous_period"]
        st.caption(f"Kỳ trước {previous['start_date']} – {previous['end_date']}")
        st.write(f"Chi kỳ trước: {money(comparison['previous_expense_vnd'])} · Chi kỳ này: {money(comparison['current_expense_vnd'])}")
        if comparison["change_percent"] is None:
            st.info("Phát sinh chi mới; kỳ trước bằng 0." if comparison["status"] == "new_spending" else "Hai kỳ không có chi.")
        else:
            st.write(f"Thay đổi: {comparison['change_percent']:+.2f}%")
        data_table("Thay đổi danh mục", ["Danh mục", "Kỳ trước", "Kỳ này", "Thay đổi", "Ghi nhận"],
                   [(labels[row["category"]], money(row["previous_expense_vnd"]), money(row["current_expense_vnd"]),
                     "—" if row["change_percent"] is None else f"{row['change_percent']:+.2f}%",
                     "Chi mới" if row["status"] == "new_spending" else "Tăng ≥20%" if row["is_strong_increase"] else "")
                    for row in comparison["categories"]], numeric=(1, 2, 3))


BUDGET_FIELDS = (
    ("target_vnd", "Mục tiêu (VND)", 12000000),
    ("current_savings_vnd", "Đã tiết kiệm (VND)", 2000000),
    ("monthly_income_vnd", "Thu nhập mỗi tháng (VND)", 8000000),
    ("essential_expense_vnd", "Chi thiết yếu mỗi tháng (VND)", 4000000),
    ("discretionary_expense_vnd", "Chi tùy chọn mỗi tháng (VND)", 3000000),
)


def savings_page(client) -> None:
    st.title("Kế hoạch tiết kiệm")
    result = client.budget()
    budget = result["budget"] or {}
    if result["status"] == "not_configured":
        st.info("Chưa lưu giả định. Các giá trị mẫu bên dưới có thể sửa; bấm Lưu để ghi vào tài khoản.")
    else:
        st.caption(f"Giả định đã lưu · Cập nhật {budget['updated_at']}")
    with st.form("budget"):
        values = {key: st.number_input(label, min_value=0, max_value=9_007_199_254_740_991,
                                       value=budget.get(key, example), step=100000, key="budget_" + key)
                  for key, label, example in BUDGET_FIELDS}
        if st.form_submit_button("Lưu và so sánh kịch bản"):
            client.save_budget(values)
            st.session_state.notice = "Đã lưu giả định ngân sách vào SQLite."
            st.rerun()
    if budget:
        rows = savings(budget["target_vnd"], budget["current_savings_vnd"], budget["monthly_income_vnd"],
                       budget["essential_expense_vnd"], budget["discretionary_expense_vnd"])
        for row in rows:
            with st.container(border=True):
                st.subheader(row["scenario"])
                st.write(f"Chi {money(row['cost'])}/tháng · Tiết kiệm {money(row['monthly'])}/tháng")
                st.metric("Thời gian đạt mục tiêu", f"{row['months']} tháng" if row["months"] is not None else "Chưa thể đạt")
        st.caption("Chi tùy chọn sau giảm 0%/10%/20% làm tròn lên VND nguyên; thời gian làm tròn lên tháng. Đã đủ mục tiêu → 0 tháng; thiếu mục tiêu và tiết kiệm không dương → chưa thể đạt. Không tính lãi suất.")
    st.caption("Đây là mô phỏng từ giả định tháng do bạn nhập. Dự báo tổng chi 7 ngày được hiển thị riêng.")
