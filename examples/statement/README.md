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

### 约定与复验

单份 UTF-8 CSV 最多 1 MiB、1000 笔，列顺序为 `id,time,merchant,cents`。编号和商户分别为 1–64、1–120 个可见字符，首尾不能空白。时间为 `YYYY-MM-DD HH:MM`，金额为最多 12 位的整数分，可为负。

先校验整份文件，再逐笔提交。同一账户内编号唯一，同编号四列解析值一致才跳过，任意内容不同都会列为冲突并保留已有值。冲突不妨碍其他有效记录入账。断线后可能已写入部分记录，请核对后重试原文件。页面显示导入结果和账本明细，独立验收脚本额外比对原文件与数据库。

默认账本仍使用原表 `entries` 和原接口 `GET /api/entries`、`POST /api/import`，历史数据留在原处。日常和旅行共用 `scoped_entries` 表，以 `(account,id)` 为主键。把路径前缀换成 `/api/accounts/daily` 或 `/api/accounts/travel`，成功响应含 `account`。导入时从本机同源页面发送 `text/csv` 和 `X-Statement: 1`。读取失败或无法确认账户时暂停导入，核实服务后刷新。只支持上述四列 CSV，未实现 OFX 解析。

从仓库根目录运行接口和持久化测试。有 Chrome 时可再运行可选的浏览器检查，它在临时数据库提交 A 后切断连接，重试两次，比较界面与独立读库结果，再检查冲突、刷新、窄屏布局、跨账户同号导入及响应账户不符时的处理。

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

### Format and verification

Each UTF-8 CSV can contain up to 1 MiB and 1,000 entries. Use the header `id,time,merchant,cents`. IDs (1–64 characters) and merchant names (1–120) must be printable without surrounding whitespace. Use `YYYY-MM-DD HH:MM` and signed integer cents with up to 12 digits.

The server validates the entire file before committing one row at a time. IDs are unique within each account. Matching values in all four parsed fields count as a repeat and are skipped. A different field for the same ID flags a conflict and preserves the original entry. Other valid rows still import. A disconnect can leave some rows committed. Inspect the ledger and retry the same file. The page shows the report and ledger. The independent verification script compares the original sample with the stored fields.

Default (默认) keeps existing rows in `entries` and uses the original `GET /api/entries` and `POST /api/import` routes. Daily and Travel share `scoped_entries` keyed by `(account,id)`. Replace the `/api` prefix with `/api/accounts/daily` or `/api/accounts/travel`. Successful responses include `account`. Imports from the local same-origin page send `text/csv` and `X-Statement: 1`. An unverified ledger read pauses imports. Check the service and refresh. Only the four-column CSV above is supported. There is no OFX parser.

Run these from the repository root. The second command requires Chrome. It interrupts a temporary ledger after committing A, retries twice and compares visible rows and an independent database read. It also checks conflicts, refresh, narrow layouts, identical IDs in separate accounts and an unexpected account in a response.

```sh
uv run --locked --extra test python -m pytest -q tests/test_statement.py
uv run --no-project --with playwright==1.66.1 python examples/statement/browser_check.py --channel chrome
```
