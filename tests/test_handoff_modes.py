"""Task ownership and independent work survive restarts and requirement edits."""

import json
from pathlib import Path
import subprocess
import sys

import pytest

from buildsaga import store, workflow

ID = "test_app.py::test_input"


@pytest.fixture
def project(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    root = tmp_path.resolve()
    (root / "test_app.py").write_text("def test_input(): assert True\n")
    workflow.make_plan(root, "重试时逐笔核对", [ID], "首项要求")
    return root


def cli(project, *args, code=0, human=False):
    result = subprocess.run(
        [sys.executable, "-m", "buildsaga", "-C", project,
         *([] if human else ["--json"]), *args],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == code, (result.stdout, result.stderr)
    return result.stdout if human else json.loads(result.stdout)


def test_modes_survive_revision(project):
    # Start with an existing v1 task. Neither resume nor history may migrate it.
    assert cli(project, "resume")["handoff"]["mode"] == "auto"
    assert not cli(project, "history")["handoffs"]
    with store.database(project) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1

    page = project / "index.html"
    page.write_text("用户编辑")
    cli(project, "handoff", "hybrid", "--reserve", "index.html", "--until", "用户交回",
        "--block", "浏览器未安装且无权代装", "--next", "检查解析器")
    cli(project, "handoff", "learning", "--learn", "预测同额两笔均保留")
    cli(project, "revise", "重试保留同额两笔", "--reason", "补充样例", "--require", ID)
    cli(project, "handoff", "auto")
    state = cli(project, "resume")
    assert state["stage"] == "t1-r2"
    assert state["handoff"]["mode"] == "auto"
    text = cli(project, "resume", human=True)
    for key, item in {"reserve": "index.html", "until": "用户交回", "learn": "预测同额两笔均保留",
                      "block": "浏览器未安装且无权代装", "next": "检查解析器"}.items():
        assert item in text and item == state["handoff"][key]
    assert "阻塞" in cli(project, "check", code=2)["error"]
    # The agent can continue offline checks outside the blocked full suite.
    subprocess.run([sys.executable, "-c", "from test_app import test_input; test_input()"],
                   cwd=project, check=True)
    assert not cli(project, "history")["runs"]
    assert page.read_text() == "用户编辑"

    cli(project, "handoff", "auto", "--unblock", "项目自带浏览器可运行")
    assert cli(project, "check")["status"] == "passed"
    assert "交还" in cli(project, "review", "--finish", code=2)["error"]
    released = cli(project, "handoff", "auto", "--handback", "已核实用户交回界面")
    assert not released["handoff"]["reserve"]
    assert released["status"] == "passed"
    assert not workflow.review(project, finish=True)["review"]["finished"]  # still missing retrospective
    history = cli(project, "history")["handoffs"]
    assert [entry["mode"] for entry in history] == ["hybrid", "learning", "auto", "auto", "auto"]
    assert history[0]["stage"] == "t1-r1" and history[-1]["stage"] == "t1-r2"
    assert history[-2]["unblock"] and history[-1]["handback"]


def test_repeated_failure_and_blocker_are_independent(project):
    (project / "test_app.py").write_text("def test_input(): assert False\n")
    cli(project, "check", code=1)
    paused = cli(project, "check", "--hypothesis", "核实前置条件", code=1)["retry"]
    assert paused["paused"] and paused["failures"] == 2
    cli(project, "handoff", "auto", "--block", "无权执行外部部署", "--next", "检查本地输入")
    state = cli(project, "handoff", "learning", "--learn", "比较重试策略")
    assert state["retry"] == paused
    assert all(word in state["next"] for word in ("暂停", "检查本地输入", "--unblock"))
    assert "阻塞" in cli(project, "check", "--reopen", "增加预算", code=2)["error"]
    cli(project, "handoff", "auto", "--unblock", "已限定为本地验证")
    assert "reopen" in cli(project, "check", code=2)["error"]
    assert cli(project, "resume")["retry"] == paused


def test_no_silent_release_or_implicit_permission(project):
    with pytest.raises(ValueError):
        workflow.handoff(project, "hybrid", reserve="index.html")
    with pytest.raises(ValueError):
        workflow.handoff(project, "auto", unblock="没有阻塞")
    with pytest.raises(ValueError):
        workflow.handoff(project, "learning", learn="BUILDSAGA_SECRET")
    initial = workflow.handoff(project, "hybrid", reserve="index.html", until="用户交回",
                               block="无权部署", next_step="核对输入")
    for change in (dict(reserve="app.js", until="完成"), dict(until="放弃"),
                   dict(block="另一个原因"), dict(handback=" "), dict(learn="BUILDSAGA_PRIVATE")):
        with pytest.raises(ValueError):
            workflow.handoff(project, "hybrid", **change)
    assert workflow.resume(project)["handoff"] == initial["handoff"]
    with store.database(project) as db:
        assert len(store.history(db)["handoffs"]) == 1
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2


def test_old_next_step_does_not_override_a_new_pass(project):
    from buildsaga.__main__ import summary

    note = "跨目录漏图分支尚未执行。"
    planned = workflow.handoff(project, "auto", next_step=note)
    assert note in planned["next"] and "。。" not in planned["next"]
    checked = workflow.check(project)
    assert checked["status"] == "passed" and note not in checked["next"]
    assert note in summary(checked) and "核验前交接" in summary(checked)
    assert checked["handoff"]["next"] == note
    updated = workflow.handoff(project, "auto", next_step="对照实际安装结果")
    assert "对照实际安装结果" in updated["next"]
