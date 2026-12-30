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
DAILY = SAMPLE.with_name("daily.csv")
TRAVEL = SAMPLE.with_name("travel.csv")


def read_sample(path):
    with path.open(encoding="utf-8", newline="") as source:
        return [dict(row, cents=int(row["cents"])) for row in csv.DictReader(source)]


EXPECTED = read_sample(SAMPLE)


def verify_rows(page, expected, context):
    """The displayed total and even the row count can survive a hidden or swapped entry."""
    expect(page.locator("#file")).to_be_enabled()
    rows = page.locator("#entries tr:visible")
    ids = rows.locator("td:first-child").all_inner_texts()
    wanted = [row["id"] for row in expected]
    assert ids == wanted, f"{context} visible IDs: expected {wanted}, got {ids}"
    expect(page.locator("#entries tr")).to_have_count(len(expected))
    for i, row in enumerate(expected):
        cells = rows.nth(i).locator("td:visible").all_inner_texts()
        values = [row["id"], row["time"], row["merchant"], f'{row["cents"] / 100:,.2f}']
        assert cells == values, f"{context} visible row {row['id']}: expected {values}, got {cells}"
    expect(page.locator("#count")).to_have_text(f"{len(expected)} 笔")
    if expected:
        total = sum(row["cents"] for row in expected)
        expect(page.locator("#sum")).to_be_visible()
        expect(page.locator("#sum")).to_have_text(f"¥{total / 100:,.2f}")
    else:
        expect(page.locator("#total")).to_be_hidden()
        expect(page.locator("#empty")).to_contain_text("暂无交易")


def check_layout(page, expected, context):
    for width in (320, 390, 760, 1280):
        page.set_viewport_size({"width": width, "height": 820})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), width
        verify_rows(page, expected, f"{context} {width}px")


def verify(page, db, expected):
    verify_rows(page, expected, "default")
    with closing(sqlite3.connect(db)) as conn:
        conn.row_factory = sqlite3.Row
        actual = conn.execute("SELECT id,time,merchant,cents FROM entries ORDER BY id")
        assert [dict(row) for row in actual] == expected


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
    check_layout(page, EXPECTED, "default")
    expect(page.locator("#sum")).to_have_text("¥118.20")
    page.locator("#refresh").click()
    expect(page.locator("#result")).to_be_hidden()
    expect(page.locator("#issues")).to_be_hidden()
    page.reload()
    verify(page, db, EXPECTED)
    page.locator("#sample").click()
    expect(page.locator("#submit")).to_be_enabled()
    upload((0, 3, 0))


def exercise_accounts(page, url, db):
    """Check each account against the source CSV at write time and on later reads."""
    labels = {"daily": "日常账户", "travel": "旅行账户"}
    ledgers = {"daily": [], "travel": []}
    submit = page.locator("#submit")
    file = page.locator("#file")

    def verify_account(key, response):
        context = f"{key} {response.request.method}"
        expected = ledgers[key]
        with closing(sqlite3.connect(db)) as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute("SELECT account,id,time,merchant,cents FROM scoped_entries "
                                "ORDER BY account,id")
            stored = [dict(row) for row in rows]
        wanted = [dict(row, account=k) for k in sorted(ledgers) for row in ledgers[k]]
        assert stored == wanted, f"{context} SQLite: expected {wanted}, got {stored}"
        assert response.ok, (context, response.status)
        data = response.json()
        assert data["account"] == key, (context, data)
        assert data["entries"] == expected, f"{context} response: expected {expected}, got {data['entries']}"
        expect(page.locator("#active-account")).to_have_text(labels[key])
        verify_rows(page, expected, context)
        return data

    def read(key, action):
        with page.expect_response(url + f"/api/accounts/{key}/entries") as reply:
            action()
        verify_account(key, reply.value)
        expect(page.locator("#result")).to_be_hidden()
        expect(page.locator("#issues")).to_be_hidden()

    def check_reset():
        expect(submit).to_be_disabled()
        expect(page.locator("#filename")).to_have_text("选择 CSV 文件")
        expect(page.locator("#error")).to_be_hidden()

    def upload(key, inserted, skipped, conflicts=()):
        with page.expect_response(url + f"/api/accounts/{key}/import") as reply:
            submit.click()
        data = verify_account(key, reply.value)
        assert data["conflicts"] == list(conflicts), data
        assert (data["inserted"], data["skipped"]) == (inserted, skipped), data
        expect(page.locator("#result")).to_be_visible()
        expect(page.locator("#inserted")).to_have_text(str(inserted))
        expect(page.locator("#skipped")).to_have_text(str(skipped))
        expect(page.locator("#conflicts")).to_have_text(str(len(conflicts)))
        expect(page.locator("#issues")).to_be_visible(visible=bool(conflicts))

    def select(path):
        # Upload the original bytes in memory so Chrome retains the POST response for inspection.
        file.set_input_files({"name": path.name, "mimeType": "text/csv", "buffer": path.read_bytes()})

    for key, path in (("daily", DAILY), ("travel", TRAVEL)):
        read(key, page.locator(f"input[value={key}]").check)
        check_reset()
        select(path)
        ledgers[key] = read_sample(path)
        amounts = [(row["id"], row["cents"]) for row in ledgers[key]]
        assert amounts == [("A", 3000), ("R", -425), ("Z", 0)], (path.name, amounts)
        upload(key, 3, 0)
        upload(key, 0, 3)
        read(key, page.reload)
        check_layout(page, ledgers[key], key)

    # The two files differ only in A's merchant. Neither conflict may overwrite Travel.
    original = ledgers["travel"][0]
    select(DAILY)
    upload("travel", 0, 2, [dict(line=2, id="A", existing=original, incoming=ledgers["daily"][0])])
    expect(page.locator("#issues li:visible")).to_contain_text("第 2 行 · 编号 A")
    expect(page.locator("#issues li div:visible")).to_have_text([
        "原账 · 2026-12-01 09:30 · 海风车站 · 30.00 元",
        "文件 · 2026-12-01 09:30 · 星光咖啡 · 30.00 元",
    ])
    file.set_input_files({
        "name": "changed.csv", "mimeType": "text/csv",
        "buffer": TRAVEL.read_bytes().replace(b"3000", b"3100", 1),
    })
    upload("travel", 0, 2, [dict(line=2, id="A", existing=original, incoming=dict(original, cents=3100))])
    expect(page.locator("#issues")).to_contain_text("31.00")
    read("travel", page.locator("#refresh").click)

    # A valid new row before a blank amount must not be committed.
    file.set_input_files({
        "name": "blank.csv", "mimeType": "text/csv",
        "buffer": ("id,time,merchant,cents\nD,2026-12-01 12:00,车票,500\n"
                   "E,2026-12-01 13:00,赠票,\n").encode(),
    })
    with page.expect_response(url + "/api/accounts/travel/import") as rejected:
        read("travel", submit.click)
    assert rejected.value.status == 400
    message = rejected.value.json()["error"]
    assert "第 3 行" in message and "cents" in message, message
    expect(page.locator("#error")).to_be_visible()
    expect(page.locator("#error")).to_have_text(message)
    read("daily", page.locator("input[value=daily]").check)
    check_reset()

    # A wrong-account response must not leave the previous balance under a new label.
    route = "**/api/accounts/travel/entries"
    page.route(route, lambda request: request.fulfill(json={"account": "daily", "entries": []}))
    page.locator("input[value=travel]").check()
    expect(page.locator("#read-error")).to_be_visible()
    expect(page.locator("#entries tr")).to_have_count(0)
    expect(page.locator("#total")).to_be_hidden()
    expect(file).to_be_disabled()
    page.unroute(route)
    read("travel", page.locator("#refresh").click)
    page.locator("input[value=default]").check()
    expect(page.locator("#active-account")).to_have_text("默认账户")
    verify(page, db, EXPECTED)
    check_reset()
    expect(page.locator("#result")).to_be_hidden()
    expect(page.locator("#issues")).to_be_hidden()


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
                    url = f"http://127.0.0.1:{server.server_port}"
                    exercise(page, url, db)
                    exercise_accounts(page, url, db)
                    assert not errors, errors
                    print(f"OK {browser.version}: A interrupted, retries 2/1 and 0/3, conflict A, reload, "
                          "daily/travel A R Z ¥25.75, retries, conflicts, blank rejected, response mismatch")
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
