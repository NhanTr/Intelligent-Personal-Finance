"""Focused form regression; HTTP/browser integration is covered separately."""

from pathlib import Path
import time

from streamlit.testing.v1 import AppTest


ROOT = Path(__file__).resolve().parents[1]


def form_app():
    source = '''
import runpy, sys
import streamlit as st
sys.path.insert(0, str(ROOT / "frontend"))
class FormClient:
    user = {"user_id": "user_001"}
    def me(self): return self.user
    def categories(self): return [{"code":"food", "label":"Ăn uống", "is_essential":True}]
    def transaction_page(self, *args, **kwargs): return {"items":[], "total":0}
    def create_transaction(self, values): st.session_state.saved_payload = values
    def transaction(self, txid): return {"transaction_id":txid,"timestamp":"2026-01-01T12:00:00.123456+07:00","type":"expense","category":"food","amount_vnd":100,"note":None}
if "http_client" not in st.session_state:
    st.session_state.http_client = FormClient()
    st.session_state.navigation = "Thu chi"
runpy.run_path(str(ROOT / "frontend/app.py"), run_name="__main__")
'''
    return AppTest.from_string("from pathlib import Path\nROOT = Path(" + repr(str(ROOT)) + ")\n" + source).run()


def test_submitted_id_and_exact_timestamp_survive_form_rerun():
    app = form_app()
    assert not app.exception
    assert next(widget for widget in app.radio if widget.label == "Thao tác").options == ["Thêm", "Sửa / xóa"]
    assert not app.get("file_uploader")
    next(widget for widget in app.text_input if widget.label == "Mã giao dịch").set_value("requested-id")
    next(widget for widget in app.text_input if widget.label.startswith("Thời điểm")).set_value("2026-11-01T12:34:56.123456+07:00")
    time.sleep(1.1)
    next(button for button in app.button if button.label == "Lưu giao dịch").click().run()
    assert not app.exception
    assert app.session_state.saved_payload["transaction_id"] == "requested-id"
    assert app.session_state.saved_payload["timestamp"] == "2026-11-01T12:34:56.123456+07:00"


def test_editing_id_new_cannot_replace_create_timestamp():
    app = form_app()
    expected = app.session_state.create_timestamp
    next(widget for widget in app.radio if widget.label == "Thao tác").set_value("Sửa / xóa").run()
    next(widget for widget in app.text_input if widget.label == "Mã giao dịch cần sửa / xóa").set_value("new").run()
    assert not app.exception
    next(widget for widget in app.radio if widget.label == "Thao tác").set_value("Thêm").run()
    next(button for button in app.button if button.label == "Lưu giao dịch").click().run()
    assert not app.exception
    assert app.session_state.saved_payload["timestamp"] == expected
