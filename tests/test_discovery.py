"""Local product decisions precede test IDs and survive a fresh conversation."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

from buildsaga import store, workflow

ROOT = Path(__file__).resolve().parents[1]
IDEA = "总担心交片时漏掉照片"
CASE = "test_photos.py::test_pair"
OTHER = "test_photos.py::test_complete"


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path.resolve()


def cli(repo, *args, content=None, code=0, human=False):
    process = subprocess.run(
        [sys.executable, "-m", "buildsaga", "-C", repo, *([] if human else ["--json"]), *args],
        input=json.dumps(content, ensure_ascii=False) if content is not None else "",
        cwd=ROOT, text=True, capture_output=True, timeout=30,
    )
    assert process.returncode == code, (process.stdout, process.stderr)
    return process.stdout if human else json.loads(process.stdout)


def pilot():
    return dict(
        decision="pilot", reason="先用合成清单核对重名，不接触原片", next="让摄影师试用",
        audience="按场次交片的人", problem="没法分辨同名原片", alternative="人工按目录对照",
        assumption="场次和主名可以配对", goal="找出未交照片", excluded="不上传", metric="核对时间与漏片数",
        evidence=[dict(kind="simulation", date="2026-12-29", source="本地清单",
                       scope="两张同名原片", finding="主名会重复")],
        requirements=[
            dict(id="R1", action="两场各有一张，交一张", expected="报出另一场", counterexample="只看主名"),
            dict(id="R2", action="两张都交", expected="清单为空", counterexample="始终提示缺一张"),
        ],
    )


def test_idea_survives_restart(repo):
    assert "error" in cli(repo, "brief", code=2)
    assert not (repo / ".buildsaga").exists()
    first = cli(repo, "idea", IDEA)
    assert first["id"] == "i1" and first["decision"] == "explore"
    assert cli(repo, "resume")["status"] == "discovery"
    hold = dict(decision="hold", reason="人工核对已够用", next="出现同名漏交时重评")
    latest = cli(repo, "brief", "--save", "i1", content=hold)
    assert latest["parent"] == "i1" and latest["idea"] == IDEA
    assert cli(repo, "brief", "i1") == first
    assert hold["next"] in cli(repo, "progress", human=True)
    assert not cli(repo, "history")["plans"]
    assert subprocess.check_output(["git", "status", "--porcelain"], cwd=repo) == b""


def test_only_first_idea_upgrades_existing_project(repo):
    from buildsaga import discovery

    planned = workflow.make_plan(repo, "已有目标", [CASE], "已有要求")
    with store.database(repo) as db:
        assert not store.brief(db)
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
    with pytest.raises(ValueError):
        discovery.start(repo, "BUILDSAGA_PRIVATE")
    assert workflow.resume(repo) == planned
    discovery.start(repo, IDEA)
    resumed = workflow.resume(repo)
    assert resumed.pop("discovery")["id"] == "i1"
    assert resumed == planned
    with store.database(repo) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
        assert not store.history(db)["lessons"]


def test_revisions_are_complete_and_independent(repo):
    from buildsaga import discovery

    first = discovery.start(repo, IDEA)
    discovery.start(repo, "另一个方向")
    new = discovery.save(repo, "i1", json.dumps(pilot()).encode())
    assert new["id"] == "i3" and new["origin"] == "i1"
    hold = json.dumps(dict(decision="hold", reason="改名后无法自动匹配", next="找到原始对照表再试")).encode()
    with pytest.raises(ValueError, match="已有更新"):
        discovery.save(repo, "i1", hold)
    last = discovery.save(repo, "i3", hold)
    assert last["parent"] == "i3" and last["idea"] == IDEA and not last["requirements"]
    with store.database(repo) as db:
        assert discovery.get(db, "i1") == first
        assert discovery.get(db, "i2", latest=True)["origin"] == "i2"
        assert discovery.get(db, "i3") == new
        assert discovery.get(db) == last


def test_reject_bad_brief_before_writing(repo):
    from buildsaga import discovery

    sample = pilot()
    invalid = [
        dict(requirements=[]), dict(requirements=sample["requirements"] * 2),
        dict(requirements=[dict(sample["requirements"][0], counterexample="")]),
        dict(evidence=[dict(sample["evidence"][0], date="2026-02-29")]),
        dict(evidence=[dict(sample["evidence"][0], kind="proven")]),
        dict(evidence=[dict(sample["evidence"][0], finding="BUILDSAGA_SECRET")]),
        dict(reason=False), dict(metric="/Users/alice/notes"), dict(unknown="x"),
        dict(goal=""), dict(decision="validated"), dict(evidence={}), dict(problem=None),
    ]
    raw = [json.dumps(sample | changes).encode() for changes in invalid]
    raw += [b'{"decision":"pilot","decision":"hold","reason":"r","next":"n"}',
            b"x" * (discovery.MAX_BYTES + 1), b"[]", b"{"]
    for data in raw:
        with pytest.raises(ValueError):
            discovery.save(repo, "i1", data)
    assert not (repo / ".buildsaga").exists()
    # A personal experiment can proceed without external evidence.
    draft = discovery.read(json.dumps(sample | {"evidence": []}).encode())
    assert draft["evidence"] == []
    md = discovery.markdown(dict(draft, id="i1", parent=None, idea="![x](https://example.org) <img>"))
    assert "![" not in md and "<img>" not in md
    assert "尚无来源记录" in md and "实际用户收益待验证" in md


def test_decision_and_revision_guards(repo):
    from buildsaga import discovery

    discovery.start(repo, IDEA)
    options = ["--map", f"R1={CASE}", "--map", f"R2={OTHER}"]
    assert "pilot" in cli(repo, "plan", "--brief", "i1", *options, code=2)["error"]
    discovery.save(repo, "i1", json.dumps(pilot()).encode())
    hold = dict(decision="hold", reason="没有对应清单", next="确认命名规则再评估")
    discovery.save(repo, "i2", json.dumps(hold).encode())
    assert "已有更新" in cli(repo, "plan", "--brief", "i2", *options, code=2)["error"]
    assert "pilot" in cli(repo, "plan", "--brief", "i3", *options, code=2)["error"]
    discovery.save(repo, "i3", json.dumps(pilot()).encode())
    assert "R2" in cli(repo, "plan", "--brief", "i4", *options[:2], code=2)["error"]
    cli(repo, "plan", "--brief", "i4", *options, "--map", f"R3={CASE}", code=2)
    cli(repo, "plan", "other", "--brief", "i4", *options, code=2)
    assert not cli(repo, "history")["plans"]


def test_requirement_trace(repo):
    from buildsaga import discovery

    discovery.start(repo, IDEA)
    discovery.save(repo, "i1", json.dumps(pilot()).encode())
    options = ["--map", f"R1={CASE}", "--map", f"R2={OTHER}", "--map", f"R2={CASE}"]
    planned = cli(repo, "plan", "--brief", "i2", *options)
    assert planned["required"] == [CASE, OTHER] and planned["goal"] == pilot()["goal"]
    assert planned["brief"]["mapping"] == {"R1": [CASE], "R2": [OTHER, CASE]}
    (repo / "test_photos.py").write_text("def test_pair(): pass\ndef test_complete(): assert False\n")
    failed = workflow.check(repo)
    assert failed["status"] == "failed"
    assert failed["brief"]["checks"] == {"R1": "passed", "R2": "failed"}
    (repo / "test_photos.py").write_text("def test_pair(): pass\ndef test_complete(): pass\n")
    assert set(workflow.resume(repo)["brief"]["checks"].values()) == {"stale"}
    discovery.save(repo, "i2", json.dumps(pilot() | {"goal": "新的检查范围"}).encode())
    pending = workflow.resume(repo)
    assert pending["brief"]["id"] == "i2" and pending["discovery"]["id"] == "i3"
    revised = cli(repo, "revise", "--reason", "范围变更", "--brief", "i3", *options)
    assert revised["brief"]["id"] == "i3" and revised["stage"] == "t1-r2"
    assert revised["retry"]["failures"] == 1
    assert set(revised["brief"]["checks"].values()) == {"unverified"}
    discovery.start(repo, "打印相册")
    discovery.save(repo, "i4", json.dumps(pilot()).encode())
    cli(repo, "revise", "--reason", "切换项目", "--brief", "i5", *options, code=2)
    assert [v["id"] for v in cli(repo, "history")["brief_links"]] == ["i2", "i3"]


def test_camera_demo():
    demo = subprocess.run([sys.executable, "examples/discovery.py", "--json", "--revision"],
                          cwd=ROOT, text=True, capture_output=True, timeout=45)
    assert demo.returncode == 0, demo.stderr
    report = json.loads(demo.stdout)
    assert report["idea"]["id"] == report["brief"]["parent"] == "i1"
    assert report["brief"]["decision"] == "pilot" and report["stage"] == "t1-r1"
    assert report["before"]["status"] == "failed" and report["before"]["missing"] == []
    assert report["after"]["status"] == "passed" and report["after"]["missing"] == ["B/001"]
    assert report["before"]["run_id"] != report["after"]["run_id"]
    update = report["revision"]
    assert update["stage"] == "t1-r2"
    assert [d["decision"] for d in update["changes"]["decisions"]] == ["pilot", "hold", "pilot"]
    assert list(update["changes"]["requirements"]) == ["R3"]
    assert update["before"]["checks"] == {"R1": "passed", "R2": "passed", "R3": "failed"}
    assert update["after"]["checks"] == {"R1": "passed", "R2": "passed", "R3": "passed"}
    assert update["after"]["missing"] == ["archive/1001.JPG"]
    assert len({sample["run_id"] for case in (report, update)
                for sample in (case["before"], case["after"])}) == 4


def test_hold_is_visible_even_after_an_unrelated_idea(repo):
    from buildsaga import discovery
    from buildsaga.__main__ import summary

    assert "idea" in workflow.resume(repo)["next"]
    discovery.start(repo, IDEA)
    discovery.save(repo, "i1", json.dumps(pilot()).encode())
    workflow.make_plan(repo, None, None, None, brief_id="i2", pairs=[f"R1={CASE}", f"R2={OTHER}"])
    hold = dict(decision="hold", reason="成片会统一改名", next="拿到原始映射表再试")
    discovery.save(repo, "i2", json.dumps(hold).encode())
    discovery.start(repo, "周末跑团")
    status = workflow.resume(repo, progress=True)
    assert status["status"] == "planned" and status["brief"]["id"] == "i2"
    assert status["discovery"]["id"] == "i4"
    assert status["brief"]["latest"]["id"] == "i3" and "暂缓" in status["next"]
    assert all(s in summary(status) for s in (hold["reason"], hold["next"], "i3", "周末跑团"))


def test_idea_cannot_upgrade_during_an_older_clients_run(repo):
    from buildsaga import discovery

    plan = workflow.make_plan(repo, "正在核对", [CASE], "已有任务")
    with store.database(repo, write=True) as db:
        attempt = store.begin(db, plan["stage"], store.current(db)["baseline"])
    with pytest.raises(ValueError, match="尚未结束"):
        discovery.start(repo, IDEA)
    with store.database(repo, write=True) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        assert not store.brief(db)
        store.finish(db, attempt, dict(passed=True, exit_code=0, cases={CASE: "passed"}))
    discovery.start(repo, IDEA)
    assert workflow.resume(repo)["run_id"] == attempt


def test_new_decision_prevents_export_of_superseded_work(repo):
    from buildsaga import discovery

    subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.org",
                    "commit", "--allow-empty", "-qm", "initial"], cwd=repo, check=True)
    discovery.start(repo, IDEA)
    discovery.save(repo, "i1", json.dumps(pilot()).encode())
    cli(repo, "plan", "--brief", "i2", "--map", f"R1={CASE}", "--map", f"R2={OTHER}")
    hold = dict(decision="hold", reason="人工核对已够用", next="出现同名漏交时重评")
    discovery.save(repo, "i2", json.dumps(hold).encode())
    assert "简报" in cli(repo, "export-handoff", "--decision", "继续原试用", code=2)["error"]
