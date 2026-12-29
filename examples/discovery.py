"""Replay two checks on synthetic photo lists and optionally follow a revised brief."""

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


DESTINATION = "test_photo.py::test_two_destinations"
EXPECTED = ["A/001.JPG", "archive/1001.JPG"]
DESTINATION_TEST = '''

def test_two_destinations():
    targets = ["A/001.JPG", "archive/1001.JPG"]
    assert missing(RAW[:1], ["A/001.JPG"], expected=targets) == ["archive/1001.JPG"]
    assert missing(RAW[:1], ["archive/1001.JPG"], expected=targets) == ["A/001.JPG"]
    assert missing(RAW[:1], targets, expected=targets) == []
    assert missing(RAW[:1], ["A/001.JPG", "other.JPG"], expected=targets) == ["archive/1001.JPG"]
'''


def reconsider(cli, module, sample):
    """Record a pause and a narrower proposal. No network or real export files."""
    manual = dict(
        kind="observation", date="2026-12-29",
        source="https://docs.darktable.org/usermanual/5.8/en/module-reference/utility-modules/shared/export/",
        scope="查阅日，5.8 手册中的多预设与文件名模板。未运行导出软件。",
        finding="一张原片可以导出多份，名称可用序号。",
    )
    hold = dict(decision="hold", reason="只看原名不能判断多份交付，暂停自动配对。",
                next="有明确约定的全部目标名时再评估。", evidence=[manual])
    cli("brief", "--save", "i2", data=json.dumps(hold))
    proposal = json.loads(sample)
    proposal.update(reason="用两份事先约定的清单项做小试。",
                    audience="能提供独立交付清单的摄影师", problem="同一张原片可能要交两份。",
                    next="只提供网页版，核对能否指出还缺归档版。",
                    goal="保留按原名核对的能力，另对照明确的输出清单。",
                    assumption="单份沿用原规则。多份使用可信、完整、名称唯一的预期清单。",
                    excluded="不按顺序推断改名关系，不读取照片，不确认图片内容或签收。")
    proposal["evidence"].append(manual)
    proposal["requirements"].append(dict(
        id="R3", action="约定 A/001.JPG 和 archive/1001.JPG，只交其中一份。",
        expected="仅列出另一份。两份都在时清单为空。",
        counterexample="每张原片只查一个成片，会遗漏归档版。"))
    cli("brief", "--save", "i3", data=json.dumps(proposal))
    changes = cli("changes", "i2", "i4")
    return verify_revision(cli, module, changes)


def verify_revision(cli, module, changes):
    pairs = ["--map", f"R1={CONTROL}", "--map", f"R2={COLLISION}", "--map", f"R3={DESTINATION}"]
    plan = cli("revise", "--brief", changes["to"], "--reason", "同一张原片另有归档交付", *pairs)
    if set(plan["brief"]["checks"].values()) != {"unverified"}:
        raise ValueError("新修订不应沿用通过结论")
    # Add a keyword argument to exercise the original rule against the new input.
    original = module.read_text(encoding="utf-8")
    adapted = original.replace("def missing(originals, delivered):",
                               "def missing(originals, delivered, *, expected=None):")
    module.write_text(adapted, encoding="utf-8")
    module.with_name("test_photo.py").write_text(SUITE + DESTINATION_TEST, encoding="utf-8")

    def observe(result):
        missing = run_path(str(module))["missing"]
        return dict(run_id=result["run_id"], checks=result["brief"]["checks"],
                    missing=missing(["A/001.RAW"], ["A/001.JPG"], expected=EXPECTED))

    before = observe(cli("check", code=1))
    if before["missing"] != [] or before["checks"] != {"R1": "passed", "R2": "passed", "R3": "failed"}:
        raise ValueError("旧规则应只漏报归档版")
    fixed = adapted.replace("    ready =", """    if expected is not None:
        return sorted(set(expected).difference(delivered))
    ready =""")
    module.write_text(fixed, encoding="utf-8")
    after = observe(cli("check", "--hypothesis", "提供明确目标清单时逐个核对完整名称"))
    if (after["missing"] != ["archive/1001.JPG"]
            or after["checks"] != {"R1": "passed", "R2": "passed", "R3": "passed"}):
        raise ValueError("新规则应准确指出归档版")
    return dict(stage=plan["stage"], changes=changes, before=before, after=after)


def replay(repo, *, revision=False):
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
    result = {"idea": idea, "brief": brief, "stage": plan["stage"], "before": before, "after": after}
    if revision:
        result["revision"] = reconsider(cli, module, sample)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="输出简报、核验结果和缺片清单")
    parser.add_argument("--revision", action="store_true", help="继续重放一次暂停、需求修订和复验")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="buildsaga-photo-") as folder:
        result = replay(Path(folder), revision=args.revision)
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
    if revision := result.get("revision"):
        print("简报 i2 → i3 暂缓自动配对 → i4 仅在目标清单明确时核对多份输出")
        print("依据  " + revision["changes"]["decisions"][1]["added"][0]["finding"])
        print(f"计划 {revision['stage']}  新增 R3 同一原片应交网页版与归档版。只交网页版。")
        print(f"旧规则  缺片 {revision['before']['missing']}，R1、R2 通过，R3 失败")
        print(f"新规则  缺片 {revision['after']['missing']}，三项通过")
    print(f"用户效果  {brief['metric']}")


if __name__ == "__main__":
    main()
