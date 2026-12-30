# 青简账本 · Statement import

[中文](#中文) · [English](#english) · [BuildSaga](../../README.md)

## 中文

这是用 BuildSaga 验证本地交付的独立实验。界面使用中文，只用合成账单。文件只发给本机服务。「默认」「日常」「旅行」是三个固定的模拟账户。示例没有登录、加密或银行连接。请勿导入真实财务资料。

### 试一次

从仓库根目录执行以下命令。应用只需要 Python 3.11 以上版本，整个目录可单独复制运行。

```sh
python examples/statement/server.py
```

打开 [本地账本](http://127.0.0.1:8765/)。默认数据保存在 `~/.buildsaga-demo/statement.sqlite3`。可以用 `--port 0` 选择可用端口，或用 `--db` 指向一个新的专用文件。使用终端打印的地址。按 Ctrl+C 停止，重新启动会保留账目。

使用旧版服务时先重启。选择账户后再选文件，每份文件只导入当前账户。切换账户会清空文件选择和上次结果。同一标签页刷新时会记住选择，禁用浏览器存储时会回到默认账户。

1. 选择空的「日常」账户，点击「试用示例账单」，再点「开始导入」。A 和 B 是同一分钟在同一家店消费的两笔 30 元，C 是 58.20 元，合计 118.20 元。
2. 点击「再次导入」。确认新增 0 笔、跳过 3 笔。刷新再检查明细。
3. 切到空的「旅行」账户，重复前两步。两个账户应各有三笔，各合计 118.20 元。页面只统计当前账户。
4. 在「旅行」下载[示例](sample.csv)，只将第 2 行 A 的 3000 改成 3100，另存为 CSV 并导入。页面应列出原账 30 元和文件 31 元，原账保持不变，另两笔跳过。

### 合计相同，怎样查出串户

另开一份**空账本**，避免与上面的示例混用。在 macOS 或 Linux 的仓库根目录执行以下命令，打开终端打印的新地址。其他系统可用 `--db` 指向新的文件。

```sh
demo=$(mktemp -d) && python examples/statement/server.py --port 0 --db "$demo/test.db"
```

1. 在「日常」选择 [daily.csv](daily.csv)，在「旅行」选择 [travel.csv](travel.csv)，分别导入。两份都含 A 消费 30.00 元、R 退票 −4.25 元、Z 赠票 0.00 元，各合计 **25.75 元**。对照原单，日常 A 应为星光咖啡，旅行 A 应为海风车站。
2. 旅行账户再导入同一份文件，应跳过三笔。留在旅行账户，改选日常文件导入。只有第 2 行 A 冲突，原账是海风车站，文件是星光咖啡。其余两笔跳过。切换账户、刷新后逐行看一遍，特别留意商户和零元行。
3. 将下方内容另存为 UTF-8 CSV，保留最后的逗号。在旅行账户导入。第 3 行缺金额，整份拒绝。第 2 行的 D 也不应出现，原有三笔仍在。

```csv
id,time,merchant,cents
D,2026-12-01 12:00,车票,500
E,2026-12-01 13:00,赠票,
```

### 约定与复验

单份 UTF-8 CSV 最多 1 MiB、1000 笔，列顺序为 `id,time,merchant,cents`。编号和商户分别为 1–64、1–120 个可见字符，首尾不能空白。时间为 `YYYY-MM-DD HH:MM`，金额为最多 12 位的整数分，可为零或负数，不能留空。

先校验整份文件，再逐笔提交。同一账户内编号唯一，同编号四列解析值一致才跳过，任意内容不同都会列为冲突并保留已有值。冲突不妨碍其他有效记录入账。断线后可能已写入部分记录，请核对后重试原文件。页面显示导入结果和账本明细，独立验收脚本额外比对原文件与数据库。

默认账本仍使用原表 `entries` 和原接口 `GET /api/entries`、`POST /api/import`，历史数据留在原处。日常和旅行共用 `scoped_entries` 表，以 `(account,id)` 为主键。把路径前缀换成 `/api/accounts/daily` 或 `/api/accounts/travel`，成功响应含 `account`。导入时从本机同源页面发送 `text/csv` 和 `X-Statement: 1`。读取失败或无法确认账户时暂停导入，核实服务后刷新。只支持上述四列 CSV，未实现 OFX 解析。

从仓库根目录运行接口和持久化测试。有 Chrome 时可再运行可选的浏览器检查，它在临时数据库提交 A 后切断连接，重试两次，检查冲突、刷新与窄屏布局，再用两份同额账单对照原始文件、接口响应、可见明细和独立读库结果。空金额拒绝和响应账户不符后的恢复也会重放。单独运行 pytest 不会启动浏览器。

```sh
uv run --locked --extra test python -m pytest -q tests/test_statement.py
uv run --no-project --with playwright==1.66.1 python examples/statement/browser_check.py --channel chrome
```

## English

This self-contained, Chinese-language demo exercises local delivery with BuildSaga. Use only synthetic statements. Files go only to the local service. Default, Daily and Travel are fixed simulated accounts. There is no login, encryption or bank connection.

### Try it

From the repository root, run the following with Python 3.11 or later. The application uses the standard library and can run from a separate copy of this directory.

```sh
python examples/statement/server.py
```

Open the [local ledger](http://127.0.0.1:8765/). The default database is `~/.buildsaga-demo/statement.sqlite3`. Use `--port 0` for a free port or `--db` with a new dedicated path. Follow the URL printed in the terminal. Ctrl+C stops the server. The ledger persists across restarts.

Restart any older server first. Select a target before choosing a file. Each file goes to the current account only. Switching accounts clears the file selection and the last report. Reloading the tab restores your selection if session storage is available. Otherwise it opens Default.

1. Start with an empty Daily (日常) account. Select “试用示例账单” (load sample) and “开始导入” (import). A and B are distinct ¥30 purchases at the same merchant in the same minute. C adds ¥58.20 for a total of ¥118.20.
2. Select “再次导入” (import again). Expect 0 inserted and 3 skipped. Refresh the page and check the entries.
3. Switch to an empty Travel (旅行) account and repeat both steps. Each account should show three entries totaling ¥118.20. Only the current account contributes to the visible total.
4. In Travel, download the [sample](sample.csv). Change only A on line 2 from 3000 to 3100. Import the edited CSV. The page shows the original ¥30 and incoming ¥31 together. A retains its original value. The other two entries are skipped.

### Equal totals can hide a mix-up

Use a **fresh ledger** to keep this exercise separate from the first sample. On macOS or Linux, run this from the repository root and open the new URL printed in the terminal. On other systems, point `--db` at a new file.

```sh
demo=$(mktemp -d) && python examples/statement/server.py --port 0 --db "$demo/test.db"
```

1. Import [daily.csv](daily.csv) into Daily and [travel.csv](travel.csv) into Travel. Each has a ¥30.00 purchase (A), a −¥4.25 refund (R) and a ¥0.00 complimentary ticket (Z). Both total **¥25.75**. Check A against the files. Daily should show 星光咖啡 and Travel should show 海风车站.
2. Import the Travel file again. All three entries should be skipped. Stay in Travel and import the Daily file. Only A on line 2 should conflict. The original merchant is 海风车站 and the incoming one is 星光咖啡. The other two entries are skipped. Switch accounts and refresh. Check each merchant and look for the zero-value entry.
3. Save the following as UTF-8 CSV, including the trailing comma. Import it into Travel. The empty amount on line 3 should cause the entire file to be rejected. D on line 2 should also be absent. The three original entries should remain.

```csv
id,time,merchant,cents
D,2026-12-01 12:00,车票,500
E,2026-12-01 13:00,赠票,
```

### Format and verification

Each UTF-8 CSV can contain up to 1 MiB and 1,000 entries. Use the header `id,time,merchant,cents`. IDs (1–64 characters) and merchant names (1–120) must be printable without surrounding whitespace. Use `YYYY-MM-DD HH:MM` and signed integer cents with up to 12 digits. Zero and negative amounts are valid. A blank amount is invalid.

The server validates the entire file before committing one row at a time. IDs are unique within each account. Matching values in all four parsed fields count as a repeat and are skipped. A different field for the same ID flags a conflict and preserves the original entry. Other valid rows still import. A disconnect can leave some rows committed. Inspect the ledger and retry the same file. The page shows the report and ledger. The independent verification script compares the original sample with the stored fields.

Default (默认) keeps existing rows in `entries` and uses the original `GET /api/entries` and `POST /api/import` routes. Daily and Travel share `scoped_entries` keyed by `(account,id)`. Replace the `/api` prefix with `/api/accounts/daily` or `/api/accounts/travel`. Successful responses include `account`. Imports from the local same-origin page send `text/csv` and `X-Statement: 1`. An unverified ledger read pauses imports. Check the service and refresh. Only the four-column CSV above is supported. There is no OFX parser.

Run these from the repository root. Only the second command runs the browser checks and requires Chrome. It disconnects after committing A to a temporary ledger, retries twice, and checks conflicts, reloads and narrow layouts. For the two statements with equal totals, it compares the original files with HTTP responses, visible rows and an independent database read. It also checks rejection of blank amounts and recovery from a response for the wrong account.

```sh
uv run --locked --extra test python -m pytest -q tests/test_statement.py
uv run --no-project --with playwright==1.66.1 python examples/statement/browser_check.py --channel chrome
```
