"""Replay an idea, a prepared product brief and two checks on synthetic photo lists."""

import argparse
import json
import os
from pathlib import Path
from runpy import run_path
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[1]
IDEA = "交片前我总担心漏掉照片"
CONTROL = "test_photo.py::test_all_or_none"
COLLISION = "test_photo.py::test_same_name"
APP = '''from pathlib import PurePosixPath


def key(path):
    return path.stem


def missing(originals, delivered):
    ready = {key(PurePosixPath(name)) for name in delivered}
    return sorted(str(path.with_suffix("")) for path in map(PurePosixPath, originals)
                  if key(path) not in ready)
'''
SUITE = '''from photo import missing


RAW = ["A/001.RAW", "B/001.RAW"]


def test_all_or_none():
    assert missing(RAW, ["A/001.JPG", "B/001.JPG"]) == []
    assert missing(RAW, []) == ["A/001", "B/001"]


def test_same_name():
    assert missing(RAW, ["A/001.JPG"]) == ["B/001"]
    assert missing(RAW, ["B/001.JPG"]) == ["A/001"]
'''


def replay(repo):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
    subprocess.run(["git", "init", "-q"], cwd=repo, env=env, check=True)

    def cli(*args, data="", code=0):
        call = subprocess.run(
            [sys.executable, "-m", "buildsaga", "--json", "-C", repo, *args],
            cwd=ROOT, env=env, input=data, capture_output=True, encoding="utf-8", timeout=150,
        )
        if call.returncode != code:
            raise ValueError(call.stderr or call.stdout)
        return json.loads(call.stdout)

    idea = cli("idea", IDEA)
    sample = Path(__file__).with_name("photo-brief.json").read_text(encoding="utf-8")
    brief = cli("brief", "--save", idea["id"], data=sample)
    plan = cli("plan", "--brief", brief["id"], "--map", f"R1={CONTROL}", "--map", f"R2={COLLISION}")
    module = repo / "photo.py"
    (repo / "test_photo.py").write_text(SUITE, encoding="utf-8")

    def observe(result):
        missing = run_path(str(module))["missing"]
        return {
            "missing": missing(["A/001.RAW", "B/001.RAW"], ["A/001.JPG"]),
            "status": result["status"], "run_id": result["run_id"], "cases": result["cases"],
        }

    module.write_text(APP, encoding="utf-8")
    before = observe(cli("check", code=1))
    if (before["status"] != "failed" or before["missing"] != []
            or before["cases"] != {CONTROL: "passed", COLLISION: "failed"}):
        raise ValueError("示例未能单独复现同名照片漏报")

    module.write_text(APP.replace("path.stem", 'path.with_suffix("")'), encoding="utf-8")
    after = observe(cli("check", "--hypothesis", "保留相对目录，另一场次的同名成片不能抵消漏交"))
    if (after["status"] != "passed" or after["missing"] != ["B/001"]
            or after["cases"] != {CONTROL: "passed", COLLISION: "passed"}):
        raise ValueError("修正后应只提示漏交 B/001")
    return {"idea": idea, "brief": brief, "stage": plan["stage"], "before": before, "after": after}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="输出简报、两次核验结果和缺片清单")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="buildsaga-photo-") as folder:
        result = replay(Path(folder))
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    brief = result["brief"]
    print(f"想法 {result['idea']['id']}  {IDEA}")
    print(f"示例简报 {brief['id']}  {brief['reason']}")
    print(f"第一版  {brief['goal']}")
    print(f"范围  {brief['excluded']}")
    print(f"计划 {result['stage']}  R1 全交与未交，R2 同名但分属不同目录")
    print("原片 A/001.RAW 和 B/001.RAW，只交付 A/001.JPG。")
    print(f"只看主名  缺片 {result['before']['missing']}，R1 通过，R2 失败")
    print(f"保留目录  缺片 {result['after']['missing']}，R1 和 R2 均通过")
    print(f"用户效果  {brief['metric']}")


if __name__ == "__main__":
    main()
