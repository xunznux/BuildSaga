"""Reuse exactly the checks copied into the independent receipt project."""

from pathlib import Path
from runpy import run_path

import pytest


checks = run_path(str(Path(__file__).resolve().parents[1] / "examples/inventory/checks.py"))
test_no_duplicates = checks["test_no_duplicates"]
test_quantity_change = checks["test_quantity_change"]
test_retry_lines = checks["test_retry_lines"]


@pytest.mark.parametrize("invalid", [
    "bad,header\n",
    "receipt,line,sku,quantity\n",
    "receipt,line,sku,quantity\nR100,1,TEA,3\nR100,2,TEA,-1\n",
    "receipt,line,sku,quantity\nR100,0,TEA,1\n",
    "receipt,line,sku,quantity\nR100,1,,4\n",
    "receipt,line,sku,quantity\nR100,1,TEA,2.5\n",
    "receipt,line,sku,quantity\nR100,1,TEA,99999999999999999999\n",
])
def test_invalid_receipts(tmp_path, invalid):
    csv = tmp_path / "receipts.csv"
    csv.write_text(invalid, encoding="utf-8")
    with pytest.raises(ValueError):
        checks["read_receipts"](csv)


def test_same_line_different_sku(tmp_path):
    path = tmp_path / "stock.db"
    first = ("R100", 1, "TEA", 3)
    replacement = ("R100", 1, "CUP", 3)
    report = checks["import_rows"](path, [first, first, replacement])
    assert report == {
        "inserted": 1, "skipped": 1,
        "conflicts": [{"existing": first, "incoming": replacement}],
    }
    assert checks["persisted"](path) == [first]


def test_cli_persistent_ledger(tmp_path):
    import json
    import subprocess
    import sys

    app = Path(__file__).resolve().parents[1] / "examples/inventory"
    command = [sys.executable, str(app / "inventory.py"), "--db", str(tmp_path / "stock.db")]

    def run(*args, expected_code=0):
        process = subprocess.run([*command, *args], capture_output=True, text=True, timeout=10)
        assert process.returncode == expected_code, process.stderr
        return json.loads(process.stdout)

    assert run()["inserted"] == 3
    assert run()["skipped"] == 3
    csv = tmp_path / "change.csv"
    csv.write_text("receipt,line,sku,quantity\nR100,1,TEA,4\n", encoding="utf-8")
    conflict = run(csv, expected_code=1)
    assert conflict["conflicts"][0]["existing"] == ["R100", 1, "TEA", 3]
    assert conflict["total"] == 10
