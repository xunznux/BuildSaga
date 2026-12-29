# 青简账本 · Statement import

[中文](#中文) · [English](#english) · [BuildSaga](../../README.md)

## 中文

这是用 BuildSaga 验证本地交付的独立实验。界面使用中文，只用合成账单。服务仅监听本机，示例没有账户、加密或生产部署保护。请勿导入真实财务资料。

### 试一次

从仓库根目录执行以下命令。应用只需要 Python 3.11 以上版本，整个目录可单独复制运行。

```sh
python examples/statement/server.py
```

打开 [本地账本](http://127.0.0.1:8765/)。默认数据保存在 `~/.buildsaga-demo/statement.sqlite3`。可以用 `--port 0` 选择可用端口，或用 `--db` 指向一个新的专用文件。使用终端打印的地址。按 Ctrl+C 停止，重新启动会保留账目。

1. 在空账本点击「试用示例账单」，再点「开始导入」。A 和 B 是同一分钟在同一家店消费的两笔 30 元，C 是 58.20 元，合计 118.20 元。
2. 点击「再次导入」。确认新增 0 笔、跳过 3 笔。刷新再检查明细。
3. 下载[示例](sample.csv)，只将第 2 行 A 的 3000 改成 3100，另存为 CSV 并导入。页面应列出原账 30 元和文件 31 元，原账保持不变，另两笔跳过。

### 约定与复验

单份 UTF-8 CSV 最多 1 MiB、1000 笔，列顺序为 `id,time,merchant,cents`。编号和商户分别为 1–64、1–120 个可见字符，首尾不能空白。时间为 `YYYY-MM-DD HH:MM`，金额为最多 12 位的整数分，可为负。

先校验整份文件，再逐笔提交。单账本内编号唯一，同编号四列一致才跳过，任意内容不同都会列为冲突并保留已有值。冲突不妨碍其他有效记录入账。断线后可能已写入部分记录，请核对后重试原文件。页面显示导入结果和账本明细，独立验收脚本额外比对原文件与数据库。

从仓库根目录运行接口和持久化测试。有 Chrome 时可再运行可选的浏览器检查，它在临时数据库提交 A 后切断连接，重试两次，比较界面与独立读库结果，再检查冲突、刷新和窄屏布局。

```sh
uv run --locked --extra test python -m pytest -q tests/test_statement.py
uv run --no-project --with playwright==1.66.1 python examples/statement/browser_check.py --channel chrome
```

## English

This self-contained, Chinese-language demo exercises local delivery with BuildSaga. Use only synthetic statements. It listens on loopback and provides no accounts, encryption or production safeguards.

### Try it

From the repository root, run the following with Python 3.11 or later. The application uses the standard library and can run from a separate copy of this directory.

```sh
python examples/statement/server.py
```

Open the [local ledger](http://127.0.0.1:8765/). The default database is `~/.buildsaga-demo/statement.sqlite3`. Use `--port 0` for a free port or `--db` with a new dedicated path. Follow the URL printed in the terminal. Ctrl+C stops the server. The ledger persists across restarts.

1. On an empty ledger, select “试用示例账单” (load sample) and “开始导入” (import). A and B are distinct ¥30 purchases at the same merchant in the same minute. C adds ¥58.20 for a total of ¥118.20.
2. Select “再次导入” (import again). Expect 0 inserted and 3 skipped. Refresh the page and check the entries.
3. Download the [sample](sample.csv). Change only A on line 2 from 3000 to 3100. Import the edited CSV. The page shows the original ¥30 and incoming ¥31 together. A retains its original value. The other two entries are skipped.

### Format and verification

Each UTF-8 CSV can contain up to 1 MiB and 1,000 entries. Use the header `id,time,merchant,cents`. IDs (1–64 characters) and merchant names (1–120) must be printable without surrounding whitespace. Use `YYYY-MM-DD HH:MM` and signed integer cents with up to 12 digits.

The server validates the entire file before committing one row at a time. Each ID is unique within a ledger. Exact repeats are skipped. A different field for the same ID flags a conflict and preserves the original entry. Other valid rows still import. A disconnect can leave some rows committed. Inspect the ledger and retry the same file. The page shows the report and ledger. The independent verification script compares the original sample with the stored fields.

Run these from the repository root. The second command requires Chrome. It interrupts a temporary ledger after committing A, retries twice and compares visible rows and an independent database read. It also checks conflicts, refresh and narrow layouts.

```sh
uv run --locked --extra test python -m pytest -q tests/test_statement.py
uv run --no-project --with playwright==1.66.1 python examples/statement/browser_check.py --channel chrome
```
