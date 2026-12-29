import subprocess

import pytest

from buildsaga import store, workflow

ID = "test_app.py::test_input"
FAILED = {"passed": False, "exit_code": 1, "reason": "断言失败", "cases": {ID: "failed"}}
PASSED = {"passed": True, "exit_code": 0, "reason": "通过", "cases": {ID: "passed"}}


@pytest.fixture
def project(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    root = tmp_path.resolve()
    workflow.make_plan(root, "保留全部记录", [ID], "原始需求")
    return root


def test_interruption_never_replays(project, monkeypatch):
    calls = []

    def interrupted(*args):
        calls.append(1)
        raise KeyboardInterrupt

    monkeypatch.setattr(workflow, "run_pytest", interrupted)
    with pytest.raises(KeyboardInterrupt):
        workflow.check(project)
    pending = workflow.resume(project)
    assert pending["status"] == "pending"
    with pytest.raises(ValueError, match="尚未结束"):
        workflow.check(project)
    with pytest.raises(ValueError, match="尚未结束"):
        workflow.make_plan(project, "新要求", [ID], "交接", "变化")
    assert workflow.resume(project) == pending
    for _ in range(2):
        result = workflow.resolve(project, pending["run_id"], "确认进程退出且没有副作用")
        assert result["status"] == "blocked"
        assert not result["retry"]["failures"]
    assert calls == [1]


def test_mutation_while_testing_never_passes_even_after_revert(project, monkeypatch):
    p = project / "write.py"

    def mutate(*args):
        p.write_text("changed during execution")
        return PASSED.copy()

    monkeypatch.setattr(workflow, "run_pytest", mutate)
    assert workflow.check(project)["status"] == "stale"
    p.unlink()
    assert workflow.resume(project)["status"] == "stale"


def test_revision_invalidates_all_required_results(project, monkeypatch):
    monkeypatch.setattr(workflow, "run_pytest", lambda *_: PASSED.copy())
    assert workflow.check(project)["status"] == "passed"
    new = workflow.make_plan(project, "也检查顺序", [ID, "test_app.py::test_order"],
                             "补充要求", "账本需要原始顺序")
    assert new["stage"] == "t1-r2"
    assert new["status"] == "planned" and not new["cases"]
    with store.database(project) as db:
        assert store.history(db)["runs"][0]["result"]["passed"]


def test_ignored_required_test_is_still_an_input(project):
    (project / ".gitignore").write_text("test_app.py\n")
    test = project / "test_app.py"
    test.write_text("def test_input(): assert True")
    assert workflow.check(project)["status"] == "passed"
    test.write_text("def test_input(): assert False")
    resumed = workflow.resume(project)
    assert resumed["status"] == "stale"
    assert resumed["changed"] == ["test_app.py"]


def test_retry_budget_counts_failures_across_revisions(project, monkeypatch):
    monkeypatch.setattr(workflow, "run_pytest", lambda *_: FAILED.copy())
    workflow.check(project)
    with pytest.raises(ValueError, match="hypothesis"):
        workflow.check(project)
    retry = workflow.check(project, hypothesis="检查重复判断")
    assert retry["retry"]["paused"]
    with pytest.raises(ValueError, match="reopen"):
        workflow.check(project, hypothesis="再次重试")
    (project / "test_app.py").write_text("changed")
    with pytest.raises(ValueError, match="hypothesis"):
        workflow.check(project, hypothesis="检查重复判断")
    workflow.check(project, hypothesis="核对编号")
    workflow.make_plan(project, "修改描述", [ID], "提交", "澄清")
    assert workflow.resume(project)["retry"]["paused"]
    with pytest.raises(ValueError, match="reopen"):
        workflow.check(project, hypothesis="检查输入")
    monkeypatch.setattr(workflow, "run_pytest", lambda *_: PASSED.copy())
    assert workflow.check(project, hypothesis="检查输入", reopen="样本已经补齐")["status"] == "passed"
    with store.database(project) as db:
        assert store.history(db)["runs"][-1]["result"]["reopen"] == "样本已经补齐"


@pytest.mark.parametrize("change", ["ignore", "track"])
def test_resume_rechecks_private_directory_after_snapshot(project, monkeypatch, change):
    original = workflow._snapshot

    def snapshot_then_edit(*args):
        state = original(*args)
        private = project / ".buildsaga/local/reviews"
        private.mkdir()
        if change == "ignore":
            (private / ".gitignore").write_text("!article.md\n")
        else:
            (private / "draft").write_text("synthetic")
            subprocess.run(["git", "add", "-f", ".buildsaga/local/reviews/draft"],
                           cwd=project, check=True)
        return state

    monkeypatch.setattr(workflow, "_snapshot", snapshot_then_edit)
    with pytest.raises(ValueError, match="额外的 Git 规则|已受 Git 跟踪"):
        workflow.resume(project)


def test_check_timeout_applies_to_one_attempt(project, capsys):
    import json
    from buildsaga.__main__ import main

    (project / "test_app.py").write_text("def test_input(): pass")
    command = ["--json", "-C", str(project), "check"]
    for seconds in ("0", "-1", "9" * 50):
        assert main([*command, "--timeout", seconds]) == 2
        assert "--timeout" in json.loads(capsys.readouterr().out)["error"]
    with store.database(project) as db:
        assert not store.history(db)["runs"]
    assert main([*command, "--timeout", "240"]) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "passed"
    assert main(command) == 0
    with store.database(project) as db:
        assert [r["result"]["timeout"] for r in store.history(db)["runs"]] == [240, 120]
