"""Exercise the statement sample over HTTP. Verify commits via a separate SQLite reader."""

from contextlib import closing, contextmanager
from http.client import HTTPConnection, RemoteDisconnected
import json
from pathlib import Path
from runpy import run_path
import sqlite3
from threading import Thread

import pytest


APP = Path(__file__).resolve().parents[1] / "examples/statement"
CSV = (APP / "sample.csv").read_bytes()
make_server = run_path(str(APP / "server.py"))["make_server"]
EXPECTED = [
    dict(id="A", time="2026-12-01 09:30", merchant="星光咖啡", cents=3000),
    dict(id="B", time="2026-12-01 09:30", merchant="星光咖啡", cents=3000),
    dict(id="C", time="2026-12-01 12:00", merchant="青禾书店", cents=5820),
]


@contextmanager
def serve(path, after_commit=None):
    with make_server(path, after_commit=after_commit) as server:
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield server.server_address
        finally:
            server.shutdown()
            thread.join()


def request(address, body=None, *, status=200, **headers):
    with closing(HTTPConnection(*address, timeout=5)) as client:
        if body is None:
            client.request("GET", "/api/entries", headers=headers)
        else:
            defaults = {"X-Statement": "1", "Content-Type": "text/csv; charset=utf-8"}
            client.request("POST", "/api/import", body, defaults | headers)
        response = client.getresponse()
        payload = json.load(response)
        assert response.status == status, payload
        return payload


def persisted(path):
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("SELECT id,time,merchant,cents FROM entries ORDER BY id")]


def test_retry_after_commit(tmp_path):
    path = tmp_path / "ledger.db"

    def disconnect(entry):
        raise ConnectionAbortedError

    with serve(path, disconnect) as address:
        with pytest.raises(RemoteDisconnected):
            request(address, CSV)
    assert persisted(path) == EXPECTED[:1]

    with serve(path) as address:
        for inserted, skipped in [(2, 1), (0, 3)]:
            assert request(address, CSV) == {
                "entries": EXPECTED, "inserted": inserted, "skipped": skipped, "conflicts": [],
            }
            assert persisted(path) == EXPECTED


def test_same_value_pair(tmp_path):
    path = tmp_path / "ledger.db"
    with serve(path) as address:
        request(address, CSV)
        assert request(address)["entries"][:2] == EXPECTED[:2]
    assert persisted(path)[:2] == EXPECTED[:2]


def test_conflict(tmp_path):
    path = tmp_path / "ledger.db"
    with serve(path) as address:
        request(address, CSV)
        report = request(address, CSV.replace(b"3000", b"3100", 1))
        assert report == {
            "entries": EXPECTED, "inserted": 0, "skipped": 2,
            "conflicts": [{"line": 2, "id": "A", "existing": EXPECTED[0],
                           "incoming": dict(EXPECTED[0], cents=3100)}],
        }
    assert persisted(path) == EXPECTED


def test_compare_persisted_fields(tmp_path):
    path = tmp_path / "ledger.db"
    with serve(path) as address:
        request(address, CSV)
    assert persisted(path) == EXPECTED
    with closing(sqlite3.connect(path)) as db:
        with db:
            db.execute("DELETE FROM entries WHERE id='C'")
        rows = persisted(path)
        ids = [row["id"] for row in rows]
        assert len(ids) == len(set(ids)) and {"A", "B"} <= set(ids)
        assert rows != EXPECTED
        with db:
            db.execute("INSERT INTO entries VALUES (:id,:time,:merchant,:cents)", EXPECTED[2])
            db.execute("UPDATE entries SET cents = 3100 WHERE id='A'")
        rows = persisted(path)
        assert [row["id"] for row in rows] == ["A", "B", "C"]
        assert rows != EXPECTED


def test_validation_precedes_writes(tmp_path):
    path = tmp_path / "ledger.db"
    with serve(path) as address:
        for invalid, expected in [
            (CSV.replace(b"5820", b"58.20"), "cents"),
            (CSV.replace(b"5820", b"1234567890123"), "cents"),
            (CSV.replace(b"C,", b" ,"), "id"),
            (CSV.replace(b"12:00", b"25:00"), "time"),
            (CSV.replace(b"5820", b'"5820'), "CSV"),
        ]:
            error = request(address, invalid, status=400)["error"]
            assert "4" in error and expected in error
        assert request(address, CSV + b"\xff", status=400)["error"]
        assert request(address, CSV.splitlines()[0], status=400)["error"]
        # Expect rejection at the header, before uploading the body.
        assert request(address, b"", status=413, **{"Content-Length": "1048577"})["error"]
        assert persisted(path) == []


def test_quotes_bom_and_in_file_duplicates(tmp_path):
    path = tmp_path / "ledger.db"
    data = ('\ufeffid,time,merchant,cents\r\n' + 'B,2026-12-01 09:30,"茶,咖啡",-100\r\n' * 2)
    with serve(path) as address:
        report = request(address, data.encode())
        assert (report["inserted"], report["skipped"]) == (1, 1)
    assert persisted(path) == [dict(EXPECTED[1], merchant="茶,咖啡", cents=-100)]


def test_local_import_only(tmp_path):
    path = tmp_path / "ledger.db"
    with serve(path) as address:
        for headers in [
            {"Origin": "https://example.org"}, {"Host": "example.org"},
            {"X-Statement": ""}, {"Sec-Fetch-Site": "cross-site"},
        ]:
            assert request(address, CSV, status=403, **headers)["error"]
        assert request(address, CSV, status=415, **{"Content-Type": "text/plain"})["error"]
        assert persisted(path) == []
