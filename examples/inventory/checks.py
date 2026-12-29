"""Copy alongside inventory.py and sample.csv as test_receipts.py for an isolated run."""

from contextlib import closing
from pathlib import Path
from runpy import run_path
import sqlite3

import pytest


APP = Path(__file__).parent
inventory = run_path(str(APP / "inventory.py"))
read_receipts = inventory["read_receipts"]
import_rows = inventory["import_rows"]
SAMPLE = APP / "sample.csv"
EXPECTED = [("R100", 1, "TEA", 3), ("R100", 2, "TEA", 5), ("R101", 1, "CUP", 2)]


def persisted(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute(
            "SELECT receipt,line,sku,quantity FROM entries ORDER BY receipt,line"
        ).fetchall()


def test_no_duplicates(tmp_path):
    path = tmp_path / "stock.db"
    rows = read_receipts(SAMPLE)
    import_rows(path, rows)
    first = persisted(path)
    import_rows(path, rows)
    actual = persisted(path)
    assert actual and actual == first
    assert len({row[:2] for row in actual}) == len(actual)


def test_quantity_change(tmp_path):
    path = tmp_path / "stock.db"
    original = EXPECTED[0]
    changed = ("R100", 1, "TEA", 4)
    import_rows(path, [original])
    report = import_rows(path, [changed])
    assert report["conflicts"] == [{"existing": original, "incoming": changed}]
    assert persisted(path) == [original]


def test_retry_lines(tmp_path):
    path = tmp_path / "stock.db"
    rows = read_receipts(SAMPLE)
    assert rows == EXPECTED

    def disconnect(row):
        raise ConnectionAbortedError

    with pytest.raises(ConnectionAbortedError):
        import_rows(path, rows, after_commit=disconnect)
    interrupted = persisted(path)
    print("interrupted", interrupted)
    assert interrupted == EXPECTED[:1]

    # Capture both retries before asserting so a faulty key leaves two observations.
    snapshots = []
    counts = []
    for retry, batch in enumerate((rows, list(reversed(rows))), 1):
        result = import_rows(path, batch)
        actual = persisted(path)
        print(f"retry {retry}", actual, "total", sum(row[3] for row in actual))
        snapshots.append(actual)
        counts.append((result["inserted"], result["skipped"], result["conflicts"]))
    assert snapshots == [EXPECTED, EXPECTED]
    assert counts == [(2, 1, []), (0, 3, [])]
