"""Follow one decision across a pause without attributing old tests to new work."""
import json
from pathlib import Path
import subprocess

import pytest

from buildsaga import discovery, store, workflow
from buildsaga.__main__ import main, summary


SAMPLE = Path(__file__).resolve().parents[1] / "examples/photo-brief.json"
CASE = "test_photo.py::test_pair"
EXTRA = "test_photo.py::test_destination"


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path.resolve()


def save(repo, ref, **changes):
    data = json.loads(SAMPLE.read_bytes()) | changes
    return discovery.save(repo, ref, json.dumps(data).encode())


def test_compare_decisions(repo, capsys):
    discovery.start(repo, "两种用途")
    original = save(repo, "i1")
    source = original["evidence"][0] | dict(kind="feedback", finding="需两份", source="![x](url)")
    hold = dict(decision="hold", reason="不能推断名字", next="先核对名单", evidence=[source])
    discovery.save(repo, "i2", json.dumps(hold).encode())
    discovery.start(repo, "无关项目")
    old = original["requirements"]
    new = [old[1] | dict(expected="新结果"), old[0] | dict(id="R3")]
    save(repo, "i3", requirements=new, evidence=[source, *original["evidence"]], assumption="<img>")
    discovery.start(repo, "另一个方向")
    db_file = repo / ".buildsaga/local/state.sqlite"
    before = db_file.read_bytes()
    assert main(["-C", str(repo), "--json", "changes", "i2"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert (report["from"], report["to"]) == ("i2", "i5")
    assert [step["id"] for step in report["decisions"]] == ["i2", "i3", "i5"]
    pause = report["decisions"][1]
    assert pause["added"] == [source] and pause["omitted"] == original["evidence"]
    assert not report["decisions"][2]["added"]
    assert report["decisions"][2]["restored"] == original["evidence"]
    assert report["fields"] == {"assumption": {"before": original["assumption"], "after": "<img>"}}
    assert report["requirements"] == {
        "R1": {"before": old[0], "after": None},
        "R2": {"before": old[1], "after": new[0]},
        "R3": {"before": None, "after": new[1]},
    }
    assert main(["-C", str(repo), "changes", "i2", "i5"]) == 0
    text = capsys.readouterr().out
    for label in ("暂缓", "不能推断名字", "先核对名单", "需两份", "未列出 R1", "修改 R2", "新增 R3", "新结果"):
        assert label in text
    assert all(code not in text for code in ("<img>", "![x]", "无关项目", "另一个方向"))
    assert db_file.read_bytes() == before


def test_only_same_idea(repo):
    with store.database(repo) as db, pytest.raises(ValueError):
        discovery.compare(db, "i1")
    assert not (repo / ".buildsaga").exists()
    discovery.start(repo, "原始方向")
    discovery.start(repo, "无关项目")
    saved = save(repo, "i1")
    save(repo, "i3", requirements=saved["requirements"][::-1])
    with store.database(repo) as db:
        for start, end in [("i1", "i2"), ("i3", "i3"), ("i4", "i3"), ("i4", None),
                           ("i1", "i404"), ("i1", "i1x"), ("i1x", None)]:
            with pytest.raises(ValueError):
                discovery.compare(db, start, end)
        assert discovery.compare(db, "i1", "i3")["to"] == "i3"
        assert discovery.compare(db, "i3")["requirements"] == {}


def test_corrected_evidence_with_same_source(repo):
    discovery.start(repo, "交付改名")
    initial = save(repo, "i1")
    first = initial["evidence"][0]
    second = first | {"finding": "已修订"}
    save(repo, "i2", evidence=[second, first, first])
    save(repo, "i3", evidence=[dict(reversed(list(first.items()))), second])
    with store.database(repo) as db:
        _, a, b = discovery.compare(db, "i2")["decisions"]
        assert a["added"] == [second, first] and not a["omitted"]
        assert b["omitted"] == [first] and not b["added"]


def test_plan_before_and_after(repo):
    discovery.start(repo, "两份输出")
    original = save(repo, "i1")
    pairs = [f"R1={CASE}", f"R2={CASE}"]
    plan = workflow.make_plan(repo, None, None, None, brief_id="i2", pairs=pairs)
    with store.database(repo, write=True) as db:
        run = store.begin(db, plan["stage"], store.current(db)["baseline"])
        store.finish(db, run, dict(passed=True, exit_code=0, cases={CASE: "passed"}))
    save(repo, "i2", decision="hold")
    req = original["requirements"]
    save(repo, "i3", requirements=[req[0], req[1] | dict(expected="分目的地"), req[1] | dict(id="R3")])
    discovery.start(repo, "另一个方向")
    status = workflow.resume(repo, progress=True)
    assert status["brief"]["checks"] == {"R1": "passed", "R2": "passed"}
    assert "changes i2 i4" in summary(status) and "新增 R3" in summary(status)
    assert "仅对应简报 i2 的工程检查" in summary(status)
    assert "修改 R2" in summary(status) and status["verified"] == 1
    workflow.make_plan(repo, None, None, None, reason="补一份", brief_id="i4", pairs=pairs + [f"R3={EXTRA}"])
    revised = workflow.resume(repo, progress=True)
    assert revised["verified"] == 0 and revised["brief"]["checks"]["R3"] == "unverified"
    assert "changes i2 i4" in summary(revised)
    assert "R2" in revised["brief"]["comparison"]["reused"]
    workflow.make_plan(repo, "工程变动", [CASE, EXTRA], "direct", reason="保留基线")
    assert "changes i2 i4" in summary(workflow.resume(repo, progress=True))


def test_intermediate_engineering_revision_and_new_proposal(repo):
    discovery.start(repo, "多用途")
    req = save(repo, "i1")["requirements"]
    workflow.make_plan(repo, None, None, None, brief_id="i2", pairs=[f"R1={CASE}", f"R2={CASE}"])
    workflow.make_plan(repo, "新增独立检查", [CASE, EXTRA], "direct", reason="先加检查")
    updated = [req[0], req[1] | dict(expected="分开核对")]
    save(repo, "i2", requirements=updated)
    pairs = [f"R1={CASE}", f"R2={EXTRA}"]
    workflow.make_plan(repo, None, None, None, reason="增加归档", brief_id="i3", pairs=pairs)
    assert workflow.resume(repo, progress=True)["brief"]["comparison"]["reused"] == ["R2"]
    save(repo, "i3", requirements=updated, reason="复查交付")
    status = workflow.resume(repo, progress=True)
    assert status["brief"]["proposal"]["from"] == "i3"
    assert status["brief"]["comparison"]["from"] == "i2"
    assert all(part in summary(status) for part in ("changes i3 i4", "changes i2 i3", "R2 仅沿用"))


def test_reused_counterexample_at_handoff(repo):
    discovery.start(repo, "不同账户各保留一笔")
    first = save(repo, "i1")
    pairs = [f"R1={CASE}", f"R2={CASE}"]
    workflow.make_plan(repo, None, None, None, brief_id="i2", pairs=pairs)
    assert "recheck" not in workflow.resume(repo)["brief"]
    changed = dict(id="R1", action="两个账户各导入 A", expected="分别各有一笔",
                   counterexample="全局去重导致第二个账户为空")
    save(repo, "i2", requirements=[changed, first["requirements"][1]])
    workflow.make_plan(repo, None, None, None, reason="按账户核对", brief_id="i3", pairs=pairs)
    tests = repo / "test_photo.py"
    tests.write_text("def test_pair(): assert len({'A', 'B'}) == 2\n")
    workflow.handoff(repo, "hybrid", reserve="style.css", until="人工交还")
    review = changed | {"from": "i2", "to": "i3"}
    checked = workflow.check(repo)
    for state in (checked, workflow.resume(repo), workflow.resume(repo, progress=True)):
        assert state["status"] == "passed"
        assert state["brief"]["recheck"] == [review]
        assert "人工交还" in state["next"]
        assert "changes i2 i3" in summary(state)
        for key in ("action", "expected", "counterexample"):
            assert changed[key] in summary(state)
    save(repo, "i3", requirements=[changed, first["requirements"][1]], reason="仅更新说明")
    assert "人工交还" in workflow.resume(repo)["next"]
    workflow.make_plan(repo, None, None, None, reason="确认说明", brief_id="i4", pairs=pairs)
    assert workflow.resume(repo)["brief"]["recheck"] == [review]
    assert workflow.check(repo)["brief"]["recheck"] == [review]
    # New content under the same node ID still needs a reader to judge it.
    tests.write_text("def test_pair(): assert len({('D', 'A'), ('T', 'A')}) == 2\n")
    stale = workflow.resume(repo)
    assert stale["status"] == "stale" and stale["brief"]["recheck"] == [review]
    workflow.make_plan(repo, None, None, None, reason="单独核对新规则",
                       brief_id="i4", pairs=pairs + [f"R1={EXTRA}"])
    renewed = workflow.resume(repo)
    assert "recheck" not in renewed["brief"]
    assert renewed["brief"]["checks"]["R1"] == "unverified"
