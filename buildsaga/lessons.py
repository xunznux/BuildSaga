"""Explicit, data-only transfer between worktrees. No directory discovery or execution."""

import hashlib
import json
import re

from . import closing, store
from .workspace import snapshot

MAX_BYTES = 64 * 1024


def _object(items):
    obj = dict(items)
    if len(obj) != len(items):
        raise ValueError("经验条目包含重复字段")
    return obj


def _package(source, method, boundary, counterexample):
    if (not isinstance(source, dict) or set(source) != {"stage", "case_sha256", "report_sha256"}
            or not all(isinstance(v, str) for v in source.values())
            or not re.fullmatch(r"t[0-9]+-r[0-9]+", source["stage"])
            or not re.fullmatch(r"[0-9a-f]{64}", source["case_sha256"])
            or not re.fullmatch(r"[0-9a-f]{64}", source["report_sha256"])):
        raise ValueError("缺少阶段、用例或来源报告指纹")
    obj = dict(version=1, source=source)
    for key, value in (("method", method), ("boundary", boundary), ("counterexample", counterexample)):
        if not isinstance(value, str):
            raise ValueError("经验说明必须为单行文本")
        obj[key] = store.note(value)
    # A content ID detects edits. It does not prove authorship.
    data = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return dict(obj, id=hashlib.sha256(data).hexdigest())


def export(root, stage, case, method, boundary, counterexample):
    """The signed-off historical run is the source, never a later worktree."""
    with store.open_project(root) as (db, local):
        runs = store.attempts(db, stage) if db else []
        if not runs or not closing.inspect_review(local, db, stage, runs[-1]["run_id"])["finished"]:
            raise ValueError("来源阶段未收尾，或原始证据与审读记录不再匹配")
        result = runs[-1]["result"]
        if not result or not result["passed"] or result["cases"].get(case) != "passed":
            raise ValueError("所选用例须在已收尾阶段的必测清单中通过")
        # Parametrized test names can contain sensitive data.
        source = dict(stage=stage, case_sha256=hashlib.sha256(case.encode()).hexdigest(),
                      report_sha256=result["report_sha256"])
        return _package(source, method, boundary, counterexample)


def read(data: bytes) -> dict:
    if len(data) > MAX_BYTES:
        raise ValueError("经验条目不能超过 64 KiB")
    try:
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=_object)
    except (ValueError, RecursionError):
        raise ValueError("请从标准输入提供单个有效的 UTF-8 JSON 经验条目") from None
    keys = {"id", "version", "source", "method", "boundary", "counterexample"}
    if not isinstance(obj, dict) or set(obj) != keys or type(obj["version"]) is not int:
        raise ValueError("经验条目的字段或版本错误")
    expected = _package(obj["source"], obj["method"], obj["boundary"], obj["counterexample"])
    if expected != obj:
        raise ValueError("经验条目的内容、版本或指纹不匹配")
    return expected


def adopt(root, data, required, adapt, implementation):
    """Bind the candidate before checking. A revision can explicitly replace it."""
    paths = sorted({store.note(name) for name in implementation})
    binding = dict(**read(data), required=required, adapt=store.note(adapt), implementation=paths)
    with store.database(root, write=True) as db:
        plan = store.current(db)
        if not plan or required not in plan["required"]:
            raise ValueError("请先将目标用例列入当前计划的必测项")
        previous = store.lesson(db, plan["task"])
        if previous and previous["stage"] == plan["stage"]:
            if previous["binding"] == binding:
                return
            raise ValueError("当前修订已有经验条目，修改要求请用 revise")
        if db.execute("SELECT 1 FROM runs WHERE stage=?", (plan["stage"],)).fetchone():
            raise ValueError("请在此修订首次 check 之前采用经验，不能追认既有运行")
        # The operator names the intended edit surface. Ignore no other observable change.
        files = snapshot(root)["files"]
        tests = {test.partition("::")[0] for test in plan["required"]}
        for path in paths:
            value = files.get(path, {}).get("worktree")
            if (not value or value.startswith("link:") or path in tests or not path.endswith(".py")
                    or re.search(r"(^|/)(tests?/|test_[^/]+|conftest\.py$)|_test\.py$", path)):
                raise ValueError("请指定工作树中可追踪的 Python 实现文件，排除测试和链接")
        store.save_lesson(db, plan["stage"], binding)


def _inputs(state):
    return {path: item["worktree"] for path, item in state["files"].items()}


def _comparable(before, after, required, implementation):
    """Require stable controls and an actual edit inside the declared implementation."""
    if before["runtime"] != after["runtime"]:
        return False
    old, new = _inputs(before), _inputs(after)
    tests = {case.partition("::")[0] for case in required}
    if tests.intersection(implementation):
        return False
    for path in tests.union(implementation):
        if any(not state.get(path) or state[path].startswith("link:") for state in (old, new)):
            return False
    for path in old.keys() | new.keys():
        if path not in implementation and old.get(path) != new.get(path):
            return False
    # File modes and staging alone cannot substitute for an implementation edit.
    return any(old[path].partition(":")[2] != new[path].partition(":")[2] for path in implementation)


def observation(db, plan, runs, status):
    """Report a controlled pair of observations, never infer causation or user gains."""
    row = store.lesson(db, plan["task"])
    if not row:
        return None
    result = dict(row["binding"], state="candidate", failed_run=None, passed_run=None)
    if status == "stale":
        return dict(result, state="stale")
    if status not in ("failed", "passed"):
        return result
    case = result["required"]
    latest = runs[-1]
    for run in reversed(runs):
        check = run["result"]
        if not check or check.get("during") or not check.get("report_sha256"):
            break
        if check["passed"]:
            if (check["cases"].get(case) != "passed"
                    or run["snapshot"]["runtime"] != latest["snapshot"]["runtime"]
                    or _inputs(run["snapshot"]) != _inputs(latest["snapshot"])):
                break
            continue
        if check["exit_code"] != 1 or check["cases"].get(case) != "failed":
            break
        if run is latest:
            return dict(result, state="failed", failed_run=run["run_id"])
        expected = dict.fromkeys(plan["required"], "passed")
        expected[case] = "failed"
        if (status == "passed" and check["cases"] == expected
                and _comparable(run["snapshot"], latest["snapshot"], plan["required"],
                                result["implementation"])):
            return dict(result, state="paired", failed_run=run["run_id"], passed_run=latest["run_id"])
        break
    return result
