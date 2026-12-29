"""Optional end-to-end check. No network services or existing ledgers needed."""

import argparse
from contextlib import closing
import csv
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import expect, sync_playwright

from server import make_server


SAMPLE = Path(__file__).with_name("sample.csv")
with SAMPLE.open(encoding="utf-8", newline="") as source:
    EXPECTED = [(r["id"], r["time"], r["merchant"], int(r["cents"])) for r in csv.DictReader(source)]


def verify(page, db, expected):
    """Compare the original file independently with visible rows and durable data."""
    rows = page.locator("#entries tr")
    expect(rows).to_have_count(len(expected))
    for i, (key, stamp, merchant, cents) in enumerate(expected):
        expect(rows.nth(i).locator("td")).to_have_text([key, stamp, merchant, f"{cents / 100:.2f}"])
    with closing(sqlite3.connect(db)) as conn:
        actual = conn.execute("SELECT id,time,merchant,cents FROM entries ORDER BY id").fetchall()
    assert actual == expected, actual


def exercise(page, url, db):
    page.goto(url)
    expect(page.locator("#empty")).to_contain_text("暂无交易")
    page.locator("#file").set_input_files(SAMPLE)
    submit = page.locator("#submit")
    submit.press("Enter")
    expect(page.locator("#error")).to_contain_text("重试")
    verify(page, db, EXPECTED[:1])

    def upload(counts):
        with page.expect_response("**/api/import") as reply:
            submit.click()
        assert reply.value.ok
        expect(page.locator("#result")).to_be_visible()
        for field, count in zip(("inserted", "skipped", "conflicts"), counts, strict=True):
            expect(page.locator("#" + field)).to_have_text(str(count))
        verify(page, db, EXPECTED)

    upload((2, 1, 0))
    upload((0, 3, 0))
    page.locator("#file").set_input_files({
        "name": "changed.csv", "mimeType": "text/csv",
        "buffer": SAMPLE.read_bytes().replace(b"3000", b"3100", 1),
    })
    upload((0, 2, 1))
    for key in ("第 2 行", "编号 A", "30.00", "31.00"):
        expect(page.locator("#issues")).to_contain_text(key)
    for width in (320, 390, 760, 1280):
        page.set_viewport_size({"width": width, "height": 820})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
    expect(page.locator("#sum")).to_have_text("¥118.20")
    page.locator("#refresh").click()
    expect(page.locator("#result")).to_be_hidden()
    expect(page.locator("#issues")).to_be_hidden()
    page.reload()
    verify(page, db, EXPECTED)
    page.locator("#sample").click()
    expect(page.locator("#submit")).to_be_enabled()
    upload((0, 3, 0))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--channel", help="For example, chrome for installed Google Chrome")
    args = cli.parse_args()
    interrupted = False

    def cut_once(row):
        nonlocal interrupted
        if not interrupted:
            interrupted = True
            raise ConnectionAbortedError

    with TemporaryDirectory() as temp, sync_playwright() as driver:
        db = Path(temp) / "test.sqlite3"
        with make_server(db, after_commit=cut_once) as server:
            thread = Thread(target=server.serve_forever)
            thread.start()
            try:
                with driver.chromium.launch(channel=args.channel) as browser:
                    page = browser.new_page()
                    errors = []
                    page.on("pageerror", lambda error: errors.append(str(error)))
                    exercise(page, f"http://127.0.0.1:{server.server_port}/", db)
                    assert not errors, errors
                    print(f"OK {browser.version}: A interrupted, retries 2/1 and 0/3, conflict A, reload")
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
