"""Wait for Streamlit's successful full run, including st.rerun chains."""

import time
from weakref import WeakKeyDictionary

from google.protobuf.message import DecodeError
from playwright.sync_api import expect
from streamlit.proto.ForwardMsg_pb2 import ForwardMsg


_finished = WeakKeyDictionary()


def watch(page) -> None:
    if page in _finished:
        return
    _finished[page] = 0

    def received(payload):
        if not isinstance(payload, bytes):
            return
        message = ForwardMsg()
        try:
            message.ParseFromString(payload)
        except DecodeError:
            return
        if message.WhichOneof("type") == "script_finished" and message.script_finished == ForwardMsg.FINISHED_SUCCESSFULLY:
            _finished[page] += 1

    page.on("websocket", lambda socket: socket.on("framereceived", received))


def idle(page) -> None:
    expect(page.get_by_test_id("stApp")).to_have_attribute("data-test-script-state", "notRunning", timeout=15000)


def act(page, action) -> None:
    watch(page)
    before = _finished[page]
    action()
    deadline = time.monotonic() + 20
    while _finished[page] <= before and time.monotonic() < deadline:
        page.wait_for_timeout(25)
    assert _finished[page] > before, "No successful Streamlit script-finished message after interaction"
    idle(page)
