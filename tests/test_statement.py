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


def request(address, body=None, *, status=200, account=None, **headers):
    prefix = "/api" if account is None else f"/api/accounts/{account}"
    with closing(HTTPConnection(*address, timeout=5)) as client:
        if body is None:
            client.request("GET", prefix + "/entries", headers=headers)
        else:
            defaults = {"X-Statement": "1", "Content-Type": "text/csv; charset=utf-8"}
            client.request("POST", prefix + "/import", body, defaults | headers)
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


def scoped_rows(path):
    with closing(sqlite3.connect(path)) as db:
        return db.execute("SELECT account,id,time,merchant,cents FROM scoped_entries "
                          "ORDER BY account,id").fetchall()


def test_account_scope(tmp_path):
    path = tmp_path / "ledger.db"
    # A pre-existing four-column ledger must remain independent and readable.
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE entries (id TEXT PRIMARY KEY NOT NULL, time TEXT NOT NULL, "
                   "merchant TEXT NOT NULL, cents INTEGER NOT NULL)")
        db.execute("INSERT INTO entries VALUES (:id,:time,:merchant,:cents)", EXPECTED[0])
    single = b"\n".join(CSV.splitlines()[:2])
    with serve(path) as address:
        for account in ("daily", "travel"):
            assert request(address, account=account) == {"account": account, "entries": []}
            for inserted, skipped in [(1, 0), (0, 1)]:
                assert request(address, single, account=account) == dict(
                    account=account, entries=EXPECTED[:1], inserted=inserted, skipped=skipped,
                    conflicts=[],
                )
        report = request(address, single.replace(b"3000", b"3100"), account="travel")
        assert report["conflicts"] == [dict(line=2, id="A", existing=EXPECTED[0],
                                           incoming=EXPECTED[0] | {"cents": 3100})]
        for account in ("unknown", "default", "", "travel/other"):
            for body in (None, CSV):
                assert request(address, body, account=account, status=404)["error"]
        assert request(address, CSV, account="daily", Origin="https://example.org", status=403)["error"]
        assert request(address) == {"entries": EXPECTED[:1]}
    assert persisted(path) == EXPECTED[:1]
    assert scoped_rows(path) == [(a, "A", "2026-12-01 09:30", "星光咖啡", 3000)
                                 for a in ("daily", "travel")]


def test_account_retry(tmp_path):
    path = tmp_path / "ledger.db"

    def disconnect(entry):
        raise ConnectionAbortedError

    with serve(path) as address:
        request(address, CSV.replace(b"3000", b"3100", 1), account="daily")
    with serve(path, disconnect) as address:
        with pytest.raises(RemoteDisconnected):
            request(address, CSV, account="travel")
    assert len(scoped_rows(path)) == 4
    with serve(path) as address:
        for inserted, skipped in [(2, 1), (0, 3)]:
            assert request(address, CSV, account="travel") == dict(
                account="travel", entries=EXPECTED, inserted=inserted, skipped=skipped, conflicts=[])
        assert request(address, account="daily")["entries"][0]["cents"] == 3100
        assert request(address)["entries"] == []
    assert scoped_rows(path) == [
        (a, r["id"], r["time"], r["merchant"], 3100 if (a, r["id"]) == ("daily", "A") else r["cents"])
        for a in ("daily", "travel") for r in EXPECTED
    ]


def test_account_rows(tmp_path):
    path = tmp_path / "ledger.db"
    daily = (APP / "daily.csv").read_bytes()
    travel = (APP / "travel.csv").read_bytes()
    rows = [
        EXPECTED[0],
        dict(id="R", time="2026-12-01 10:00", merchant="退票", cents=-425),
        dict(id="Z", time="2026-12-01 11:00", merchant="赠票", cents=0),
    ]
    trip = [dict(rows[0], merchant="海风车站"), *rows[1:]]
    stored = []
    with serve(path) as address:
        for account, data, expected in [("daily", daily, rows), ("travel", travel, trip)]:
            stored.extend((account, r["id"], r["time"], r["merchant"], r["cents"]) for r in expected)
            for inserted, skipped in [(3, 0), (0, 3)]:
                assert request(address, data, account=account) == dict(
                    account=account, entries=expected, inserted=inserted, skipped=skipped, conflicts=[])
                assert scoped_rows(path) == stored
        assert request(address, daily, account="travel") == dict(
            account="travel", entries=trip, inserted=0, skipped=2,
            conflicts=[dict(line=2, id="A", existing=trip[0], incoming=rows[0])],
        )
        for account, expected in [("daily", rows), ("travel", trip)]:
            assert request(address, account=account) == dict(account=account, entries=expected)
    assert scoped_rows(path) == stored
    assert persisted(path) == []


def test_account_blank_amount(tmp_path):
    path = tmp_path / "ledger.db"
    invalid = ("id,time,merchant,cents\n"
               "R,2026-12-01 10:00,退票,-425\n"
               "Z,2026-12-01 11:00,赠票,\n")
    with serve(path) as address:
        request(address, CSV, account="travel")
        error = request(address, invalid.encode(), account="travel", status=400)["error"]
        assert "第 3 行" in error and "cents" in error
        assert request(address, account="travel") == dict(account="travel", entries=EXPECTED)
    assert scoped_rows(path) == [
        ("travel", r["id"], r["time"], r["merchant"], r["cents"]) for r in EXPECTED
    ]
    assert persisted(path) == []
