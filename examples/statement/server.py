"""Local CSV retry experiment for synthetic data. Python 3.11+."""

import argparse
from contextlib import closing
import csv
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
from pathlib import Path
import re
import sqlite3
from urllib.parse import urlsplit


ASSETS = {
    "index.html": "text/html", "style.css": "text/css",
    "app.js": "text/javascript", "sample.csv": "text/csv",
}
MAX_BYTES = 1024 * 1024


def parse(data):
    """Validate every record before starting the first transaction."""
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("文件须使用 UTF-8 编码") from None

    rows = csv.reader(StringIO(text, newline=""), strict=True)
    records = []
    try:
        if next(rows, None) != ["id", "time", "merchant", "cents"]:
            raise ValueError("第 1 行表头须为 id,time,merchant,cents")
        for row in rows:
            line = rows.line_num
            if len(records) == 1000:
                raise ValueError("单次最多导入 1000 笔")
            if len(row) != 4:
                raise ValueError(f"第 {line} 行应有 4 列")
            number, time, merchant, cents = row
            for key, value, limit in (("id", number, 64), ("merchant", merchant, 120)):
                if not 1 <= len(value) <= limit or value != value.strip() or not value.isprintable():
                    raise ValueError(f"第 {line} 行 {key} 须为 1 至 {limit} 个可见字符，首尾不能空白")
            try:
                if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}", time):
                    raise ValueError
                datetime.strptime(time, "%Y-%m-%d %H:%M")
            except ValueError:
                raise ValueError(f"第 {line} 行 time 须为有效时间 YYYY-MM-DD HH:MM") from None
            if not re.fullmatch(r"-?[0-9]{1,12}", cents):
                raise ValueError(f"第 {line} 行 cents 须为整数分，最多 12 位数字")
            records.append(dict(id=number, time=time, merchant=merchant, cents=int(cents)))
    except csv.Error:
        raise ValueError(f"请检查第 {rows.line_num} 行的 CSV 格式") from None
    if not records:
        raise ValueError("请在表头下方添加交易记录")
    return records


def entries(db):
    return [dict(row) for row in db.execute("SELECT id,time,merchant,cents FROM entries ORDER BY id")]


def import_rows(db, records, after_commit=None):
    inserted = skipped = 0
    conflicts = []
    for line, incoming in enumerate(records, 2):
        number = incoming["id"]
        # Each transaction has a single winner, even for overlapping requests.
        with db:
            cursor = db.execute(
                "INSERT INTO entries (id,time,merchant,cents) VALUES (:id,:time,:merchant,:cents) "
                "ON CONFLICT(id) DO NOTHING", incoming,
            )
            if not cursor.rowcount:
                existing = dict(db.execute("SELECT * FROM entries WHERE id=?", (number,)).fetchone())
                if existing == incoming:
                    skipped += 1
                else:
                    conflicts.append(dict(line=line, id=number, existing=existing, incoming=incoming))
                continue
        inserted += 1
        if after_commit:
            after_commit(incoming)
    return dict(entries=entries(db), inserted=inserted, skipped=skipped, conflicts=conflicts)


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def reply(self, status, data, mime="application/json"):
        if mime == "application/json":
            data = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", f"{mime}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(data)

    def same_origin(self):
        host = self.headers.get("Host")
        port = self.server.server_port
        return (
            host in {f"127.0.0.1:{port}", f"localhost:{port}"}
            and self.headers.get("Origin") in (None, f"http://{host}")
        )

    def do_GET(self):
        if not self.same_origin():
            return self.reply(403, {"error": "请从本地账本打开"})
        path = urlsplit(self.path).path
        if path == "/api/entries":
            return self.ledger()
        name = "index.html" if path == "/" else path[1:]
        if name not in ASSETS:
            return self.reply(404, {"error": "找不到文件"})
        self.reply(200, Path(__file__).with_name(name).read_bytes(), ASSETS[name])

    def do_POST(self):
        if (not self.same_origin() or self.headers.get("X-Statement") != "1"
                or self.headers.get("Sec-Fetch-Site") not in (None, "same-origin")):
            return self.reply(403, {"error": "请从本地账本导入"})
        if self.path != "/api/import":
            return self.reply(404, {"error": "找不到导入接口"})
        if self.headers.get_content_type() != "text/csv":
            return self.reply(415, {"error": "仅支持 CSV 文件"})
        length = self.headers.get("Content-Length", "")
        if (self.headers.get_all("Content-Length") != [length] or "Transfer-Encoding" in self.headers
                or not re.fullmatch("[0-9]{1,10}", length)):
            return self.reply(400, {"error": "请指定文件长度"})
        if int(length) > MAX_BYTES:
            return self.reply(413, {"error": "文件过大，最多 1 MiB"})
        data = self.rfile.read(int(length))
        if len(data) != int(length):
            return self.reply(400, {"error": "未收到完整文件"})
        try:
            records = parse(data)
        except ValueError as exc:
            return self.reply(400, {"error": str(exc)})
        self.ledger(records)

    def ledger(self, records=None):
        try:
            with closing(sqlite3.connect(self.server.db)) as db:
                db.row_factory = sqlite3.Row
                if records is None:
                    report = {"entries": entries(db)}
                else:
                    report = import_rows(db, records, self.server.after_commit)
        except ConnectionAbortedError:
            # The test harness can interrupt an import after a durable commit.
            self.close_connection = True
            return
        except sqlite3.Error:
            return self.reply(503, {"error": "账本暂不可用，请刷新核对后重试"})
        self.reply(200, report)


def make_server(db, port=0, *, after_commit=None):
    with closing(sqlite3.connect(db)) as connection:
        connection.execute(
            "CREATE TABLE IF NOT EXISTS entries (id TEXT PRIMARY KEY NOT NULL, "
            "time TEXT NOT NULL, merchant TEXT NOT NULL, cents INTEGER NOT NULL)"
        )
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.db = db
    server.after_commit = after_commit
    return server


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--db", type=Path, default=Path.home() / ".buildsaga-demo" / "statement.sqlite3")
    args = cli.parse_args()
    args.db.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with make_server(args.db, args.port) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
