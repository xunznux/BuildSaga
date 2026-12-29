"""Run a disposable handoff demo. Every CLI call starts a new Python process."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


SUITE = '''from pathlib import Path

import pytest
from ledger import import_rows


def test_retry():
    assert import_rows([("A", 18)], [("A", 18)]) == [("A", 18)]


def test_pair():
    statement = Path("sample.csv")
    if not statement.exists():
        pytest.skip("no sample")
    rows = [(key, int(amount)) for key, amount in
            (line.split(",") for line in statement.read_text().splitlines())]
    assert import_rows(rows[:1], rows) == [("A", 18), ("B", 18)]
'''

IMPORTER = '''def import_rows(existing, rows):
    result = list(existing)
    seen = {row[KEY] for row in result}
    for row in rows:
        if row[KEY] not in seen:
            result.append(row)
            seen.add(row[KEY])
    return result
'''


def demo(repo):
    env = {key: value for key, value in os.environ.items() if not key.startswith("GIT_")}
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True, env=env)

    def step(title, expected, *args, exit_code=0):
        process = subprocess.run(
            [sys.executable, "-m", "buildsaga", "--json", "-C", str(repo), *args],
            cwd=Path(__file__).resolve().parents[1], env=env, capture_output=True, text=True,
        )
        if process.returncode != exit_code:
            raise SystemExit(process.stderr or process.stdout)
        output = json.loads(process.stdout)
        print(f"{title}  →  {output['status']}")
        if output["status"] != expected:
            raise SystemExit(output)
        return output

    print("一张模拟账单，两笔同额消费。导入第一笔后重试。\n")
    ledger = repo / "ledger.py"
    ledger.write_text(IMPORTER.replace("KEY", "1"), encoding="utf-8")
    (repo / "test_bill.py").write_text(SUITE, encoding="utf-8")
    step("1  约定查重和保留两笔交易", "planned", "plan", "重试不重复，也不少记",
         "--require", "test_bill.py::test_retry", "--require", "test_bill.py::test_pair")
    first = step("2  没有账单样本，第二项跳过", "incomplete", "check", exit_code=1)
    print("   pytest 退出码", first["exit_code"], " · ", first["cases"])

    screen = repo / "screen.txt"
    screen.write_text("我正在编辑的重试提示", encoding="utf-8")
    resumed = step("3  换进程接手，检测到人工修改", "stale", "resume")
    if resumed["run_id"] != first["run_id"] or resumed["changed"] != ["screen.txt"]:
        raise SystemExit("没有正确找回上次运行与工作区变化")
    print("   需保留", resumed["changed"], " · 上次未验证的项目仍可查阅")

    (repo / "sample.csv").write_text("A,18\nB,18\n", encoding="utf-8")
    step("4  补齐样本，按金额去重漏掉第二笔", "failed", "check",
         "--hypothesis", "补齐同额交易样本后可执行此前跳过的断言", exit_code=1)
    ledger.write_text(IMPORTER.replace("KEY", "0"), encoding="utf-8")
    step("5  改按交易编号去重", "passed", "check",
         "--hypothesis", "用稳定且唯一的交易编号区分两笔同额交易")
    final = step("6  再次接手，两项均通过", "passed", "resume")
    if screen.read_text(encoding="utf-8") != "我正在编辑的重试提示":
        raise SystemExit("人工内容被覆盖")
    print("   人工改动完整保留。", final["next"])


if __name__ == "__main__":
    with TemporaryDirectory(prefix="buildsaga-demo-") as folder:
        demo(Path(folder))
