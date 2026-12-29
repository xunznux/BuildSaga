"""Replay a reviewed statement check in a separate, temporary inventory repository."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
SAMPLE = ROOT / "examples/inventory"
RETRY = "test_receipts.py::test_retry_lines"
CONTROLS = ["test_receipts.py::test_no_duplicates", "test_receipts.py::test_quantity_change"]
KEY = "PRIMARY KEY(receipt, line)"
WRONG = "PRIMARY KEY(receipt)"


def replay(folder):
    repo = folder / "inventory"
    repo.mkdir()
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)
    shutil.copyfile(SAMPLE / "sample.csv", repo / "sample.csv")
    shutil.copyfile(SAMPLE / "checks.py", repo / "test_receipts.py")
    module = repo / "inventory.py"
    original = (SAMPLE / "inventory.py").read_text(encoding="utf-8")
    if original.count(KEY) != 1:
        raise ValueError("无法隔离库存主键，请核对样例版本")
    module.write_text(original.replace(KEY, WRONG), encoding="utf-8")

    def cli(*args, data="", code=0):
        call = subprocess.run(
            [sys.executable, "-m", "buildsaga", "--json", "-C", repo, *args],
            cwd=ROOT, env=env, input=data, capture_output=True, encoding="utf-8", timeout=150,
        )
        if call.returncode != code:
            raise ValueError(call.stderr or call.stdout)
        return json.loads(call.stdout)

    cli("plan", "断线重试保留同单两行", "--require", RETRY,
        "--require", CONTROLS[0], "--require", CONTROLS[1])
    cli("adopt", "--require", RETRY, "--implementation", "inventory.py",
        "--adapt", "用单号和原单行号识别每行，对照商品与数量，第二次倒序重试。",
        data=(SAMPLE / "retry.json").read_text(encoding="utf-8"))
    failed = cli("check", code=1)
    if failed["cases"] != {**dict.fromkeys(CONTROLS, "passed"), RETRY: "failed"}:
        raise ValueError("错误实现没有被预期的检查单独识别")
    before = observe(repo, folder / "before.db")
    module.write_text(original, encoding="utf-8")
    passed = cli("check", "--hypothesis", "按单号和行号共同标识明细，保留同单的第二行")
    after = observe(repo, folder / "after.db")
    lesson = cli("progress")["lesson"]
    if (lesson["state"] != "paired" or lesson["failed_run"] != failed["run_id"]
            or lesson["passed_run"] != passed["run_id"]):
        raise ValueError("未找到可复核的前后运行")
    return {"lesson": lesson, "runs": cli("history")["runs"], "before": before, "after": after}


def observe(repo, db):
    """Separate CLI observation on fresh data. pytest also checks a real post-commit abort."""
    header, first, second, third = (repo / "sample.csv").read_bytes().splitlines()
    reports = []
    for lines in ([first], [first, second, third], [third, second, first]):
        batch = db.with_suffix(".csv")
        batch.write_bytes(b"\n".join([header, *lines]) + b"\n")
        run = subprocess.run([sys.executable, "-IB", "inventory.py", batch, "--db", db],
                             cwd=repo, capture_output=True, encoding="utf-8", timeout=15)
        if run.returncode not in (0, 1):
            raise ValueError(run.stderr or "库存样本运行异常")
        reports.append(json.loads(run.stdout))
    return reports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="保留两次运行及逐行对照")
    args = parser.parse_args()
    with TemporaryDirectory() as temp:
        evidence = replay(Path(temp))
    if args.json:
        print(json.dumps(evidence, ensure_ascii=False, indent=2))
        return
    print("从账单借用的方法  " + evidence["lesson"]["method"])
    for key, label in (("before", "只用单号"), ("after", "单号和行号")):
        rows = evidence[key]
        print(f"{label}  首行 {rows[0]['total']} 件 → 重试 {rows[1]['total']} 件"
              f" → 逆序重试 {rows[2]['total']} 件")
    print("原有两项检查始终通过。逐行检查先失败后通过，需复核变更及适用边界。")


if __name__ == "__main__":
    main()
