"""Real API/UI processes, isolated SQLite snapshots and Chromium contexts."""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time

import httpx
from playwright.sync_api import sync_playwright
import pytest

from finance_api.db import Database
from finance_api.seed import seed_demo
from acceptance.browser_sync import watch


ROOT = Path(__file__).resolve().parents[1]


def unused_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Services:
    def __init__(self, directory: Path, template: Path, model: str):
        self.directory = directory
        self.db = directory / "finance.sqlite3"
        shutil.copyfile(template, self.db)
        self.api_port, self.ui_port = unused_port(), unused_port()
        self.api_url = f"http://127.0.0.1:{self.api_port}"
        self.ui_url = f"http://127.0.0.1:{self.ui_port}"
        self.env = {**os.environ, "FINANCE_DB_PATH": str(self.db), "FINANCE_API_BASE_URL": self.api_url,
                    "PYTHONPATH": os.pathsep.join([str(ROOT / "src"), str(ROOT)]),
                    "FINANCE_MODEL_POINTER": str(ROOT / "artifacts/models/active.json")}
        if model != "real":
            pointer = directory / "model.json"
            if model == "corrupt":
                pointer.write_text("{broken", encoding="utf-8")
            self.env["FINANCE_MODEL_POINTER"] = str(pointer)
        self.processes = {}
        self.ledger = []

    def start(self, name: str) -> None:
        if name == "api":
            command = [sys.executable, "-c", "from finance_api.app import create_app; import uvicorn; "
                       f"uvicorn.run(create_app(), host='127.0.0.1', port={self.api_port}, proxy_headers=False, log_level='warning')"]
            url = self.api_url + "/health"
        else:
            command = [sys.executable, "-m", "streamlit", "run", str(ROOT / "frontend/app.py"),
                       "--server.address", "127.0.0.1", "--server.port", str(self.ui_port),
                       "--server.headless", "true", "--browser.gatherUsageStats", "false"]
            url = self.ui_url + "/_stcore/health"
        log = (self.directory / (name + ".log")).open("ab")
        process = subprocess.Popen(command, cwd=ROOT, env=self.env, stdout=log, stderr=subprocess.STDOUT,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        self.processes[name] = (process, log)
        self.ledger.append({"name": name, "pid": process.pid, "argv": command, "state": "started"})
        deadline = time.monotonic() + 40
        with httpx.Client(timeout=1, trust_env=False) as probe:
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    raise RuntimeError(f"{name} exited; see {log.name}")
                try:
                    if probe.get(url).status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(0.1)
        raise RuntimeError(f"{name} readiness timeout; see {log.name}")

    def stop(self, name: str) -> None:
        if name not in self.processes:
            return
        process, log = self.processes.pop(name)
        process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
        log.close()
        self.ledger.append({"name": name, "pid": process.pid, "state": "stopped", "exit_code": process.returncode})

    def restart(self, name: str) -> None:
        self.stop(name)
        self.start(name)

    @contextmanager
    def api(self, owner="user_001"):
        with httpx.Client(base_url=self.api_url, timeout=15, trust_env=False) as client:
            reply = client.post("/auth/login", json={"user_id": owner, "password": "demo"})
            assert reply.status_code == 200, reply.text
            client.headers["Authorization"] = "Bearer " + reply.json()["access_token"]
            yield client


@pytest.fixture(scope="session")
def template_db(tmp_path_factory):
    db = Database(tmp_path_factory.mktemp("acceptance-template") / "template.sqlite3")
    db.initialize()
    assert seed_demo(db, ROOT / "data/demo/k1_demo_manifest.json") == 1191
    return db.path


@pytest.fixture
def services(request, tmp_path, template_db):
    root = Path(os.environ.get("FINANCE_ACCEPTANCE_OUTPUT", ROOT / ".cache/acceptance"))
    directory = root / request.node.name.replace("[", "-").replace("]", "")
    directory.mkdir(parents=True, exist_ok=True)
    service = Services(tmp_path, template_db, getattr(request, "param", "real"))
    try:
        service.start("api")
        service.start("ui")
        yield service
    finally:
        service.stop("ui")
        service.stop("api")
        for path in tmp_path.iterdir():
            if path.suffix in (".log", ".json", ".png"):
                shutil.copyfile(path, directory / path.name)
        (directory / "processes.json").write_text(json.dumps(service.ledger, indent=2), encoding="utf-8")


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as runtime:
        browser = runtime.chromium.launch(headless=True)
        yield browser
        browser.close()


@pytest.fixture
def page(request, browser, services):
    context = browser.new_context(viewport={"width": 1440, "height": 1000}, locale="vi-VN")
    page = context.new_page()
    watch(page)
    page.set_default_timeout(15000)
    try:
        page.goto(services.ui_url)
        yield page
    finally:
        output = Path(os.environ.get("FINANCE_ACCEPTANCE_OUTPUT", ROOT / ".cache/acceptance")) / request.node.name.replace("[", "-").replace("]", "")
        if not page.is_closed():
            page.screenshot(path=str(output / "final.png"), full_page=True)
        context.close()
