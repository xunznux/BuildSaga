"""The reference run must preserve each receipt line, not just the aggregate."""

import json
from pathlib import Path
import subprocess
import sys


def test_inventory_transfer():
    completed = subprocess.run(
        [sys.executable, "examples/transfer.py", "--json"],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=60,
    )
    assert completed.returncode == 0, completed.stderr
    evidence = json.loads(completed.stdout)
    lesson = evidence["lesson"]
    first, fixed = evidence["runs"]
    assert lesson["state"] == "paired"
    assert lesson["failed_run"] == first["run_id"] != fixed["run_id"]
    assert lesson["passed_run"] == fixed["run_id"]
    assert first["result"]["cases"][lesson["required"]] == "failed"
    assert fixed["result"]["passed"]
    tea = ["R100", 1, "TEA", 3]
    more_tea = ["R100", 2, "TEA", 5]
    cups = ["R101", 1, "CUP", 2]
    assert evidence["before"][0]["entries"] == evidence["after"][0]["entries"] == [tea]
    for report in evidence["before"][1:]:
        assert report["entries"] == [tea, cups]
        assert report["conflicts"] == [{"existing": None, "incoming": more_tea}]
        assert report["total"] == 5
    for report in evidence["after"][1:]:
        assert report["entries"] == [tea, more_tea, cups]
        assert not report["conflicts"] and report["total"] == 10
