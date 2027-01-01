"""The two commands behind the numbers in docs/issue-29."""

import subprocess
import sys
from pathlib import Path

import pytest

from scripts.check_alert_groups import measure
from scripts.score_labels import kappa, read

ROOT = Path(__file__).resolve().parents[1]


def test_grouping_bills_keeps_most_injected_anomalies():
    assert measure(ROOT / "artifacts/synthetic/models/v1.0.0") == {"injected": 48, "found_before": 45, "wrong_before": 28, "found_after": 43, "wrong_after": 22}


def test_kappa():
    assert kappa([]) is None
    assert kappa([("food", "food"), ("health", "health")]) == 1
    assert kappa([("food", "food"), ("food", "health"), ("health", "food"), ("health", "health")]) == 0


def test_labels_are_checked_before_scoring(tmp_path):
    path = tmp_path / "a.csv"
    path.write_text("loai,noi_dung,danh_muc\nexpense,Bún chả,food\nexpense,bun cha,food\n", encoding="utf-8")
    assert read(path) == {("expense", "bun cha"): "food"}
    path.write_text("loai,noi_dung,danh_muc\nexpense,Bún chả,food\nexpense,bun cha,health\nincome,Lương,food\n", encoding="utf-8")
    with pytest.raises(ValueError, match="dòng 3.*dòng 4"):
        read(path)


def test_score_labels_leaves_out_training_contents_and_disagreements(tmp_path):
    header = "loai,noi_dung,danh_muc\n"
    (tmp_path / "a.csv").write_text(header + "expense,bún bò bữa trưa,food\nexpense,mua vé xem kịch,entertainment\n"
                                    "expense,quà cho bạn,shopping\n", encoding="utf-8")
    (tmp_path / "b.csv").write_text(header + "expense,quà cho bạn,other\nexpense,mua ve xem kich,entertainment\n", encoding="utf-8")
    done = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "scripts/score_labels.py"), str(tmp_path / "a.csv"),
                           str(tmp_path / "b.csv")], capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    assert "1 nội dung độc lập" in done.stdout
    assert "1 câu trùng dữ liệu huấn luyện, 1 câu hai người gán khác nhau" in done.stdout
    assert "Đồng thuận giữa người gán: 1/2 (50%)" in done.stdout
