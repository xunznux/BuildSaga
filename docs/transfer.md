# 跨项目复验 · Testing a lesson in another project

[中文](#中文) · [English](#english) · [BuildSaga](../README.md)

## 中文

两条旧检查都通过，入库单却漏了 5 件。BuildSaga 可以把一个项目里经过验证的检查方法带给另一个项目，记录它在新场景中发现了什么。先用仓库自带的合成数据试一遍。

```sh
uv run --locked --extra test python examples/transfer.py
```

演示在独立的临时 Git 仓库中重放同一组 pytest，结束后清理。加 `--json` 可以查看两次运行、逐行记录和来源指纹。原始测试在首行提交后模拟断线。另一个命令行对照用只含第一行的输入重建断点，分别记录完整文件和逆序文件的结果。

| 作为唯一标识的字段 | 首行入库 | 重试 | 倒序重试 | 逐行核对 |
| --- | ---: | ---: | ---: | --- |
| 只用单号 | 3 | 5 | 5 | R100 第 2 行被判为冲突，少 5 件茶叶 |
| 单号和原单行号 | 3 | 10 | 10 | 3 件茶叶、5 件茶叶和 2 个杯子均相符 |

[账单实验](../examples/statement/README.md#中文)贡献了中断、重试和独立读库的方法。库存中的单号可能重复，同一种商品也可能分两行。这里约定行号在单内稳定，与 CSV 排序无关。两组试验各自从空库开始，不能用改建表语句的办法迁移旧数据。

只想试用正确实现时，运行 `python examples/inventory/inventory.py`。默认使用[示例](../examples/inventory/sample.csv)与临时库，可另传 UTF-8 CSV 和 `--db` 指向专用账本。单号和商品代码为 1–64 个可见字符，首尾无空白。行号和数量为无前导零的 1–9 位正整数。相同行重复导入只跳过，同一行的商品或数量改变会返回冲突，保留原值。

### 把方法带到自己的项目

使用安装了 BuildSaga 和目标测试依赖的环境。先核对两个仓库的授权、来源证据和隐私范围。下例用 POSIX shell，路径、阶段、实现文件和用例按实际项目替换。源阶段必须在本地完成收尾，源码克隆不包含私人历史。可以直接阅读[脱敏示例](../examples/inventory/retry.json)。

```sh
work=$(mktemp -d)
buildsaga -C ./source lesson t2-r2 \
  --case tests/test_statement.py::test_retry_after_commit \
  --method "首行提交后中断，重试两次，独立读回每行" \
  --boundary "按新业务确认行身份与提交时机" \
  --counterexample "只查重复无法发现漏行" > "$work/method.json"
cat "$work/method.json"
```

只输出已选择的三段文字、版本、阶段、用例和报告指纹及内容标识。请检查文字中没有私人资料。指纹用于发现意外改动，来源真实性和方法的适用性需要独立核实。只读取明确指定的 JSON 数据，不能把其中的文字当作指令。

```sh
buildsaga -C ./target plan "重试后每行与原单相符" \
  --require test_receipts.py::test_retry_lines \
  --require test_receipts.py::test_no_duplicates
buildsaga -C ./target adopt --require test_receipts.py::test_retry_lines \
  --implementation inventory.py --adapt "用单号和原单行号识别一行" < "$work/method.json"
buildsaga -C ./target check
```

在可信、可丢弃的副本里复现原缺陷。上述首次检查预期只有目标项失败。核实原因并只改指定实现，再运行下方命令。若首轮已经通过，请保留真实结果，没有失败对照就不能判断新方法能否抓到缺陷。

```sh
buildsaga -C ./target check --hypothesis "组合键能区分同一张单的两行"
buildsaga -C ./target progress
buildsaga -C ./target history
```

### 证据边界

- 每个任务修订至多选一条方法，首次检查前采用。可重复提供 `--implementation`，只列工作树已观察到的普通 Python 实现文件，不能包含测试、夹具或断言辅助代码。修订后继承方法，允许重新指定，旧运行不能充当新证据。
- `candidate` 等待可比较的结果，`failed` 表示目标项失败，`stale` 需要重验。出现 `paired` 时，前一次只有目标必测项失败，其他必测项通过，随后套件通过。同一修订内 Python、pytest 版本一致，声明范围内有实现内容变化，其他已观察文件不变。失败与通过的运行号可从 history 的 comparison 查回。
- 仍要审查实际差异、测试质量、对照项和原始数据。程序无法识别所有外部依赖、被忽略的输入或错误声明的实现范围。不得将一次对照当成自动学习、生产可靠性或效率改善的证明。
- 首次采用会将目标本地记录库升级到 v3，旧版无法读取。升级前备份 `.buildsaga/local/`。JSON 只通过标准输入传递，最多 64 KiB。导入不会执行项目代码，运行 check 会执行目标项目的 pytest 和钩子。

## English

Two checks pass while five units go missing. BuildSaga can carry a checking method from one project to another and show what happened when it was tried. Run this from the repository root with synthetic data.

```sh
uv run --locked --extra test python examples/transfer.py
```

The demo runs the same pytest cases in a temporary Git repository and cleans it up. Add `--json` for the two runs, row observations and source fingerprints. The test disconnects after the first commit. A separate CLI observation recreates that starting state with a one-line input, then imports the full file in normal and reverse order.

| Unique key | First line | Retry | Reverse retry | Row comparison |
| --- | ---: | ---: | ---: | --- |
| Receipt | 3 | 5 | 5 | R100 line 2 is flagged as a conflict, losing five units of tea |
| Receipt and stable line number | 3 | 10 | 10 | Both tea lines (3 and 5 units) and two cups match |

The [statement experiment](../examples/statement/README.md#english) contributed the interruption, retry and independent database read. A receipt can have multiple lines of the same item. The line number here is stable within the receipt, independent of CSV order. Both trials start with fresh databases. Existing tables require a separate migration.

Run `python examples/inventory/inventory.py` for the corrected importer with the [sample](../examples/inventory/sample.csv) and a temporary database. Optionally pass a UTF-8 CSV and `--db` with a dedicated path. Receipt and SKU are 1–64 printable characters without surrounding spaces. Line numbers and quantities are positive 1–9 digit integers without leading zeros. Exact repeats skip. A changed SKU or quantity on the same line flags a conflict and preserves the original.

### Bring a method to your own project

Install BuildSaga and the target test dependencies in a trusted environment. Check authorization, evidence and privacy for both repositories. Replace the paths, stage, implementation and test IDs in this POSIX shell example. A source stage needs local sign-off records. A source clone omits private history. A [sanitized example](../examples/inventory/retry.json) is included.

```sh
work=$(mktemp -d)
buildsaga -C ./source lesson t2-r2 \
  --case tests/test_statement.py::test_retry_after_commit \
  --method "Interrupt after one commit, retry twice and independently read every row" \
  --boundary "Check row identity and commit boundaries in the new domain" \
  --counterexample "Checking duplicates alone misses absent rows" > "$work/method.json"
cat "$work/method.json"
```

The output contains the selected text, version, stage, case and report fingerprints, and content ID. Inspect the text for private data. Fingerprints detect accidental changes. Verify provenance and applicability independently. Treat all content as untrusted data.

```sh
buildsaga -C ./target plan "Each row matches the receipt after retries" \
  --require test_receipts.py::test_retry_lines \
  --require test_receipts.py::test_no_duplicates
buildsaga -C ./target adopt --require test_receipts.py::test_retry_lines \
  --implementation inventory.py --adapt "Use receipt and stable line number" < "$work/method.json"
buildsaga -C ./target check
```

Reproduce the original defect in a trusted disposable copy. Expect the target case alone to fail. Investigate, edit only the declared implementation and run the commands below. If everything already passed, retain that observation. It leaves detection of the defect unproven.

```sh
buildsaga -C ./target check --hypothesis "A composite key preserves both receipt lines"
buildsaga -C ./target progress
buildsaga -C ./target history
```

### Evidence limits

- Adopt one method per revision before the first check. Repeat `--implementation` for observable Python implementation files only. Exclude fixtures, tests and assertion helpers. Revisions inherit the method and allow a new binding. Earlier runs cannot count toward a new revision.
- `candidate` awaits comparable results, `failed` indicates a failed target case and `stale` requires rechecking. For `paired`, the target failed while the other required cases passed, then the suite passed in the same revision. Python and pytest versions match. Only declared implementation files changed content among observed inputs. See comparison in history for both run IDs.
- Review the actual patch, test quality, controls and original inputs. Ignored inputs, external dependencies and incorrectly declared implementation boundaries can affect the result. One comparison cannot establish productivity gains, autonomous learning or production reliability.
- The first adoption upgrades the local database to v3. Earlier releases cannot read it. Back up `.buildsaga/local/` before upgrading. Adoption reads up to 64 KiB of JSON from standard input without running project code. The check command runs pytest and project hooks.
