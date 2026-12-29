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
