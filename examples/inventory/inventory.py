"""Local receipt import experiment. Use synthetic data and a dedicated SQLite file."""

import argparse
from contextlib import closing
import csv
import json
from pathlib import Path
import re
import sqlite3
import tempfile


SAMPLE = Path(__file__).with_name("sample.csv")
SCHEMA = """CREATE TABLE IF NOT EXISTS entries (
    receipt TEXT NOT NULL, line INTEGER NOT NULL, sku TEXT NOT NULL, quantity INTEGER NOT NULL,
    PRIMARY KEY(receipt, line)
)"""


def read_receipts(path):
    """Validate all CSV rows before writing. Line numbers come from the source document."""
    rows = []
    with open(path, encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, strict=True)
        if next(reader, None) != ["receipt", "line", "sku", "quantity"]:
            raise ValueError("Expected receipt,line,sku,quantity")
        for fields in reader:
            if len(fields) != 4:
                raise ValueError(f"Row {reader.line_num} must have four fields")
            receipt, line, sku, quantity = fields
            for text in (receipt, sku):
                if not 1 <= len(text) <= 64 or not text.isprintable() or text.strip() != text:
                    raise ValueError(f"Invalid receipt or SKU in row {reader.line_num}")
            for number in (line, quantity):
                if not re.fullmatch("[1-9][0-9]{0,8}", number):
                    raise ValueError(f"Expected a positive integer of up to nine digits in row {reader.line_num}")
            rows.append((receipt, int(line), sku, int(quantity)))
    if not rows:
        raise ValueError("Expected at least one receipt line")
    return rows


def import_rows(db_path, rows, *, after_commit=None):
    """Commit each validated receipt line separately so retries can resume a partial import."""
    inserted = skipped = 0
    conflicts = []
    with closing(sqlite3.connect(db_path)) as db:
        db.execute(SCHEMA)
        for row in rows:
            with db:
                cursor = db.execute(
                    "INSERT INTO entries (receipt,line,sku,quantity) VALUES (?,?,?,?) "
                    "ON CONFLICT DO NOTHING", row,
                )
                if not cursor.rowcount:
                    existing = db.execute(
                        "SELECT receipt,line,sku,quantity FROM entries WHERE receipt=? AND line=?",
                        row[:2],
                    ).fetchone()
                    if existing == row:
                        skipped += 1
                    else:
                        conflicts.append({"existing": existing, "incoming": row})
                    continue
            inserted += 1
            if after_commit:
                after_commit(row)
        return {"inserted": inserted, "skipped": skipped, "conflicts": conflicts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, nargs="?", default=SAMPLE, help="UTF-8 CSV receipt lines")
    parser.add_argument("--db", type=Path, help="Persist receipts here. Default is a temporary file.")
    args = parser.parse_args()
    try:
        rows = read_receipts(args.csv)
        with tempfile.TemporaryDirectory() as directory:
            path = args.db or Path(directory) / "stock.db"
            report = import_rows(path, rows)
            with closing(sqlite3.connect(path)) as db:
                report["entries"] = db.execute(
                    "SELECT receipt,line,sku,quantity FROM entries ORDER BY receipt,line"
                ).fetchall()
            report["total"] = sum(row[3] for row in report["entries"])
            print(json.dumps(report, ensure_ascii=False))
            return int(bool(report["conflicts"]))
    except (OSError, csv.Error, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
