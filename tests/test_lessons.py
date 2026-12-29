"""An exported checking method is a hypothesis until the destination supplies evidence."""

from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from buildsaga import lessons, store, workflow


ROOT = Path(__file__).resolve().parents[1]
CASE = "test_app.py::test_retry"
EXPORT = ("lesson", "t1-r1", "--case", CASE, "--method", "对照原始清单逐笔读回",
          "--boundary", "按本项目业务定义身份", "--counterexample", "删掉第二笔")
ADOPT = ("adopt", "--require", CASE, "--implementation", "app.py", "--adapt", "按单号和明细行核对")
TEST = "from app import rows\n\ndef test_retry():\n    assert rows == [1, 2]\n"
FIXED = "rows = [1, 2]\n"


def cli(project, *args, stdin="", code=0):
    result = subprocess.run(
        [sys.executable, "-m", "buildsaga", "--json", "-C", project, *args],
        input=stdin, cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == code and result.stdout, (args, result.stdout, result.stderr)
    data = json.loads(result.stdout)
    if code == 2:
        assert data["error"]
    return data


def git(path, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run(["git", *args], cwd=path, env=env, check=True)


def project_at(path, implementation):
    git(path, "init", "-q")
    (path / "test_app.py").write_text(TEST)
    (path / "app.py").write_text(implementation)
    workflow.make_plan(path, "只在本地保存的目标", [CASE], "只在本地保存的来源")
    return path


@pytest.fixture(scope="module")
def source(tmp_path_factory):
    project = project_at(tmp_path_factory.mktemp("origin").resolve(), FIXED)
    checked = workflow.check(project)
    assert checked["status"] == "passed"
    cli(project, *EXPORT, code=2)  # passing tests alone cannot authorize an export
    folder = project / workflow.review(project)["review"]["path"]
    (folder / "rows.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><text y="12">1 2</text></svg>'
    )
    (folder / "article.md").write_text(
        "## 项目图解\n原单两笔。\n![两笔原单](rows.svg)\n[核对过程](#技术讲解)\n"
        "## 技术讲解\n检查读回结果。\n![检查两行](rows.svg)\n[回到原单](#项目图解)\n"
    )
    digest = workflow.review(project)["review"]["article_digest"]
    (folder / "review.md").write_text(
        "## 保留\n核对原单。\n## 纠偏\n检查遗漏。\n"
        f"## 证据\n{checked['run_id']}\n两笔都在。\n"
        "## 下一步\n负责人在重试时机用漏记反例检查，退步则回退。\n"
        f"## 审读\n{digest}\nAI 通过\n两张图对应同一输入。\n"
    )
    assert workflow.review(project, finish=True)["review"]["finished"]
    return project, folder


@pytest.fixture(scope="module")
def lesson(source):
    return cli(source[0], *EXPORT)


@pytest.fixture
def target(tmp_path):
    return project_at(tmp_path.resolve(), "rows = [1]\n")


def test_cross_project_proof(target, lesson, monkeypatch):
    payload = json.dumps(lesson, ensure_ascii=False)
    assert "只在本地" not in payload and "原单两笔" not in payload
    assert set(lesson["source"]) == {"case_sha256", "report_sha256", "stage"}
    assert CASE not in payload and lesson["source"]["case_sha256"] == sha256(CASE.encode()).hexdigest()
    assert lesson["id"] and lesson["version"] == 1
    for _ in range(2):
        candidate = cli(target, *ADOPT, stdin=payload)["lesson"]
        assert candidate["state"] == "candidate" and candidate["required"] == CASE
        assert candidate["adapt"] == ADOPT[-1] and candidate["implementation"] == ["app.py"]
        for field in ("id", "method", "boundary", "counterexample"):
            assert candidate[field] == lesson[field]
    cli(target, *ADOPT[:-1], "改写原有判断", stdin=payload, code=2)
    failed = cli(target, "check", code=1)
    assert failed["cases"][CASE] == failed["lesson"]["state"] == "failed"
    (target / "app.py").write_text(FIXED)
    passed = cli(target, "check", "--hypothesis", "保留同单内的第二行")
    assert passed["status"] == "passed"
    proof = cli(target, "progress")["lesson"]
    assert proof["state"] == "paired"
    assert proof["failed_run"] == failed["run_id"]
    assert proof["passed_run"] == passed["run_id"]
    assert len(cli(target, "history")["lessons"]) == 1

    # Staging the same fix requires a fresh check, but the two versions still compare.
    git(target, "add", "app.py")
    monkeypatch.setattr(workflow, "run_pytest", lambda *_: observed(True))
    staged = workflow.check(target)
    assert staged["lesson"]["state"] == "paired"
    assert staged["lesson"]["failed_run"] == failed["run_id"]
    assert staged["lesson"]["passed_run"] == staged["run_id"]
    (target / "app.py").write_text("rows = []\n")
    assert cli(target, "resume")["lesson"]["state"] == "stale"
    revised = cli(target, "revise", "核对所有行", "--reason", "增加数量语义", "--require", CASE)
    assert revised["lesson"]["state"] == "candidate"
    assert not revised["lesson"]["failed_run"] and not revised["lesson"]["passed_run"]
    adapted = "逐行核对数量"
    new = cli(target, *ADOPT[:-1], adapted, stdin=payload)
    assert new["lesson"]["adapt"] == adapted
    history = cli(target, "history")["lessons"]
    assert [(r["stage"], r["binding"]["adapt"]) for r in history] == [
        ("t1-r1", ADOPT[-1]), ("t1-r2", adapted),
    ]
    assert cli(target, "history")["runs"][1]["result"]["comparison"] == {
        "id": lesson["id"], "failed_run": failed["run_id"], "passed_run": passed["run_id"],
    }


def test_export_needs_a_reviewed_case(source, lesson):
    project, folder = source
    assert cli(project, *EXPORT) == lesson
    cli(project, *EXPORT[:3], "test_app.py::test_missing", *EXPORT[4:], code=2)
    cli(project, *EXPORT[:-1], "BUILDSAGA_PRIVATE_SAMPLE", code=2)
    article = folder / "article.md"
    old = article.read_text()
    try:
        article.write_text(old + "改稿未审\n")
        cli(project, *EXPORT, code=2)
    finally:
        article.write_text(old)


def test_rejects_ambiguous_or_modified_lessons(target, lesson):
    original = json.dumps(lesson)
    for payload in (
        original.replace("{", '{"method":"other",', 1),
        json.dumps(dict(lesson, method="改过的核对方法")),
        json.dumps(dict(lesson, script="ignored.py")),
        json.dumps(dict(lesson, version=True)),
        json.dumps(dict(lesson, method=["BUILDSAGA_PRIVATE_SAMPLE"])),
        "[]",
    ):
        cli(target, *ADOPT, stdin=payload, code=2)
    cli(target, *ADOPT[:-1], "BUILDSAGA_PRIVATE_SAMPLE", stdin=original, code=2)
    cli(target, *ADOPT[:2], "test_app.py::test_other", *ADOPT[3:], stdin=original, code=2)
    for path in ("missing.py", "test_app.py", "../app.py"):
        cli(target, *ADOPT[:4], path, *ADOPT[5:], stdin=original, code=2)
    assert not cli(target, "resume").get("lesson")
    assert not cli(target, "history")["lessons"]


def observed(passed):
    return {"cases": {CASE: "passed" if passed else "failed"}, "passed": passed,
            "exit_code": 0 if passed else 1, "reason": "模拟运行", "report_sha256": "a" * 64}


def test_cannot_retrofit_earlier_evidence(target, lesson, monkeypatch):
    monkeypatch.setattr(workflow, "run_pytest", lambda *_: observed(False))
    workflow.check(target)
    cli(target, *ADOPT, stdin=json.dumps(lesson), code=2)
    assert not workflow.resume(target).get("lesson")


def test_adoption_preserves_existing_handoff(target, lesson):
    reserved = workflow.handoff(target, "hybrid", reserve="界面", until="编辑者交还")
    with store.database(target) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
    adopted = cli(target, *ADOPT, stdin=json.dumps(lesson))
    with store.database(target) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 3
    assert adopted["handoff"] == reserved["handoff"]
    released = workflow.handoff(target, "auto", handback="编辑者确认交回")
    assert released["lesson"] == adopted["lesson"]


def snapshot():
    return {
        "runtime": {"python": "3.13", "pytest": "8.4.2"},
        "files": {path: {"worktree": "100644:" + "a" * 64}
                  for path in ("app.py", "test_app.py", "checks.py")},
    }


@pytest.mark.parametrize("control", ["missing", "skipped", "failed", "passed"])
def test_a_failed_case_must_be_isolated(monkeypatch, control):
    other = "test_app.py::test_no_duplicates"
    binding = {"required": CASE, "implementation": ["app.py"]}
    monkeypatch.setattr(store, "lesson", lambda *_: {"binding": binding})
    plan = {"task": 1, "required": [CASE, other]}
    before = {"run_id": "first", "snapshot": snapshot(), "result": observed(False)}
    after = {"run_id": "second", "snapshot": snapshot(), "result": observed(True)}
    before["result"]["cases"][other] = control
    after["result"]["cases"][other] = "passed"
    after["snapshot"]["files"]["app.py"]["worktree"] = "100644:" + "b" * 64
    actual = lessons.observation(None, plan, [before, after], "passed")
    assert (actual["state"] == "paired") == (control == "passed")


@pytest.mark.parametrize("change", [
    "unchanged", "runtime", "test_app.py", "conftest.py", "input.csv", "permissions", "link", "checks.py",
])
def test_incomparable_runs_never_pair(change):
    before, after = snapshot(), snapshot()
    files = after["files"]
    if change == "permissions":
        files["app.py"]["worktree"] = "100755:" + "a" * 64
    elif change == "link":
        files["app.py"]["worktree"] = "link:" + "c" * 64
    elif change == "checks.py":
        files[change]["worktree"] = "100644:" + "b" * 64
    elif change != "unchanged":
        files["app.py"]["worktree"] = "100644:" + "c" * 64
        if change == "runtime":
            after["runtime"]["pytest"] = "9.0"
        else:
            files[change] = {"worktree": "100644:" + "d" * 64}
    assert not lessons._comparable(before, after, [CASE], ["app.py"])
