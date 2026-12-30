"""A handoff goes through stdin into a separate clone with its own local evidence."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from buildsaga import store


ROOT = Path(__file__).resolve().parents[1]
GOAL = "确认试用组收到离线指南"
DECISION = "只核对实际发出的版本，不重新构建"
CASE = "test_built.py::test_guide"
FILE = "dist/guide.whl"
BODY = b"guide contents"


def git(root, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
        cwd=root, text=True,
    ).strip()


@pytest.fixture
def checkouts(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    source = tmp_path.resolve() / "原项目"
    target = source.parent / "新 检出"
    git(tmp_path, "init", "-q", str(source))
    (source / ".gitignore").write_text("dist/\nfixture/\n")
    (source / "credits.md").write_text("待编辑确认")
    (source / "test_built.py").write_text(
        'from pathlib import Path\n\n'
        'Path("dist/imported").touch()\n\n'
        'def test_guide(request):\n'
        '    from buildsaga import read_artifact\n'
        '    path = "fixture/guide.whl" if Path("dist/wrong").exists() else "dist/guide.whl"\n'
        '    assert read_artifact(request, path) == b"guide contents"\n'
    )
    git(source, "add", ".")
    git(source, "commit", "-qm", "Initial guide")
    git(tmp_path, "clone", "--no-local", "-q", str(source), str(target))
    for root in (source, target):
        for folder in ("fixture", "dist"):
            (root / folder).mkdir()
            (root / folder / "guide.whl").write_bytes(BODY)
    cli(source, "plan", GOAL, "--source", "仅供本地阅读的需求来源", "--require", CASE)
    return source, target


def cli(root, *args, packet=None, code=0):
    result = subprocess.run(
        [sys.executable, "-m", "buildsaga", "--json", "-C", root, *args],
        input=json.dumps(packet) if packet is not None else "", cwd=ROOT,
        capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == code, (args, result.stdout, result.stderr)
    return json.loads(result.stdout)


def export(source, *, code=0):
    return cli(source, "export-handoff", "--decision", DECISION, code=code)


def receive(target, packet, *, code=0):
    return cli(target, "import-handoff", "--apply", packet=packet, code=code)


def test_preview_stops_before_writing(checkouts):
    source, target = checkouts
    cli(source, "handoff", "hybrid", "--reserve", "credits.md", "--until", "编辑交还")
    packet = export(source)
    before = cli(target, "progress")
    assert before["status"] == "empty" and "import-handoff" in before["next"]
    for _ in range(2):
        result = cli(target, "import-handoff", packet=packet)
        assert result["preview"] == packet
        for notice in ("只读预览", "未建立计划", "未运行测试", "只查进度", "--apply"):
            assert notice in result["next"]
    assert cli(target, "progress") == before
    assert not (target / ".buildsaga").exists()
    assert not (target / "dist/imported").exists()
    state = receive(target, packet)
    assert state["status"] == "planned" and state["handoff"]["reserve"] == "credits.md"
    assert state["run_id"] is None and not (target / "dist/imported").exists()
    assert cli(target, "progress")["verified"] == 0


def test_clone_receives_plan_not_results(checkouts):
    source, target = checkouts
    old = cli(source, "check", "--read-by", FILE, CASE)
    assert old["status"] == "passed"
    packet = export(source)
    assert set(packet) == {
        "version", "id", "head", "goal", "decision", "required", "artifacts", "read_by", "handoff", "retry",
    }
    assert packet["head"] == git(target, "rev-parse", "HEAD")
    assert packet["artifacts"] == {FILE: hashlib.sha256(BODY).hexdigest()}
    assert packet["read_by"] == {FILE: [CASE]}
    for private in (old["run_id"], old["report_sha256"], "仅供本地阅读的需求来源", str(source), BODY.decode()):
        assert private not in str(packet)
    assert cli(target, "import-handoff", packet=packet)["preview"] == packet
    assert not (target / ".buildsaga").exists()
    planned = receive(target, packet)
    assert planned["status"] == "planned" and planned["goal"] == GOAL
    assert planned["required"] == [CASE] and planned["relay"] == packet
    assert planned["cases"] == {} and planned["run_id"] is None
    assert cli(target, "progress")["verified"] == 0
    assert not (target / "dist/imported").exists()

    # The backup has identical bytes. Only the path differs.
    (target / "dist/wrong").touch()
    incomplete = cli(target, "check", code=1)
    assert incomplete["status"] == "incomplete" and incomplete["cases"][CASE] == "unverified"
    (target / "dist/wrong").unlink()
    passed = cli(target, "check", "--hypothesis", "改读交付文件")
    assert passed["status"] == "passed" and passed["artifacts"] == packet["artifacts"]
    runs = cli(target, "history")["runs"]
    assert [r["run_id"] for r in runs] == [incomplete["run_id"], passed["run_id"]]
    assert old["run_id"] not in str(runs)


def test_reject_wrong_checkout(checkouts):
    source, target = checkouts
    packet = export(source)
    credits = target / "credits.md"
    credits.write_text("编辑暂存稿")
    git(target, "add", "credits.md")
    credits.write_text("编辑工作稿")
    assert "error" in receive(target, packet, code=2)
    assert git(target, "show", ":credits.md") == "编辑暂存稿"
    assert credits.read_text() == "编辑工作稿"
    git(target, "commit", "-qam", "Different revision")
    assert not git(target, "status", "--porcelain")
    assert "error" in receive(target, packet, code=2)
    assert not (target / ".buildsaga").exists()


def test_reservations_and_block_survive(checkouts):
    source, target = checkouts
    original = cli(source, "check", "--artifact", FILE)
    agreement = cli(source, "handoff", "hybrid", "--reserve", "credits.md", "--until", "编辑确认交还",
                    "--block", "未授权验收", "--next", "只读核对文档")["handoff"]
    packet = export(source)
    assert not packet["read_by"]
    received = receive(target, packet)
    for key in ("mode", "reserve", "until", "block", "next"):
        assert received["handoff"][key] == agreement[key]
    assert "阻塞" in cli(target, "check", code=2)["error"]
    assert not (target / "dist/imported").exists()
    cli(target, "handoff", "auto", "--unblock", "已获授权")
    checked = cli(target, "check")
    assert checked["artifacts"] == original["artifacts"]
    assert "交还" in cli(target, "review", "--finish", code=2)["error"]
    assert (target / "credits.md").read_text() == "待编辑确认"


def test_invalid_packet_and_local_work_are_protected(checkouts):
    source, target = checkouts
    packet = export(source)
    for changes in ({"decision": "篡改决定"}, {"status": "passed"}, {"goal": "BUILDSAGA_PRIVATE_EXAMPLE"}):
        rejected = receive(target, packet | changes, code=2)
        assert "error" in rejected and "BUILDSAGA_PRIVATE_EXAMPLE" not in str(rejected)
        assert not (target / ".buildsaga").exists()
    cli(target, "idea", "留在本地的简报")
    before = cli(target, "history")
    assert "error" in receive(target, packet, code=2)
    assert cli(target, "history") == before
    cli(target, "plan", "已有任务", "--require", CASE)
    before = cli(target, "history")
    assert "error" in receive(target, packet, code=2)
    assert cli(target, "history") == before


def test_pending_or_dirty_source_cannot_be_exported(checkouts):
    source, _ = checkouts
    note = source / "credits.md"
    original = note.read_bytes()
    note.write_text("本地草稿")
    assert "error" in export(source, code=2)
    assert note.read_text() == "本地草稿"
    note.write_bytes(original)
    with store.database(source, write=True) as db:
        plan = store.current(db)
        pending = store.begin(db, plan["stage"], plan["baseline"])
    assert "error" in export(source, code=2)
    state = cli(source, "resume")
    assert state["status"] == "pending" and state["run_id"] == pending


def test_new_clone_does_not_reset_retry_budget(checkouts):
    source, target = checkouts
    (source / "dist/wrong").touch()
    cli(source, "check", "--read-by", FILE, CASE, code=1)
    old = cli(source, "check", "--hypothesis", "仅供本地排错的假设", code=1)
    assert old["retry"]["paused"]
    packet = export(source)
    assert packet["retry"] == {"failures": 2, "paused": True}
    assert "仅供本地排错的假设" not in str(packet)
    state = receive(target, packet)
    assert state["retry"]["paused"] and state["retry"]["failures"] == 2
    assert "reopen" in cli(target, "check", "--hypothesis", "接手后已核对路径", code=2)["error"]
    assert not cli(target, "history")["runs"]
    assert not (target / "dist/imported").exists()


def test_limit_counts_local_and_inherited_failures(checkouts):
    source, target = checkouts
    for repo in checkouts:
        (repo / "dist/wrong").touch()
    cli(source, "check", "--read-by", FILE, CASE, code=1)
    packet = export(source)
    receive(target, packet)
    assert cli(target, "check", "--hypothesis", "目标副本位置改变", code=1)["retry"]["failures"] == 2
    (target / FILE).write_bytes(b"new guide")
    third = cli(target, "check", "--hypothesis", "已收到新的交付文件", code=1)
    assert third["retry"]["failures"] == 3 and third["retry"]["paused"]
    revised = cli(target, "revise", GOAL, "--reason", "修改验收目标", "--require", CASE)
    assert revised["retry"] == third["retry"] and not revised["read_by"]
    history = cli(target, "history")
    assert history["plans"][0]["relay"] == packet and "baseline" not in str(history)
    (target / "dist/wrong").unlink()
    (target / FILE).write_bytes(BODY)
    checked = cli(target, "check", "--reopen", "已拿到原件", "--hypothesis", "读取原件", "--read-by", FILE, CASE)
    assert checked["retry"]["failures"] == 0


def test_source_identity_visible_even_on_local_pass(checkouts):
    source, target = checkouts
    cli(source, "handoff", "auto", "--next", "重新打包")
    (source / FILE).write_bytes(b"old")
    cli(source, "check", "--artifact", FILE, code=1)
    (source / FILE).write_bytes(BODY)
    cli(source, "check", "--hypothesis", "重新交付")
    packet = export(source)
    assert not packet["handoff"]["next"]
    (target / FILE).unlink()
    assert receive(target, packet)["relay_changes"] == {FILE: "unavailable"}
    assert "error" in cli(target, "check", code=2) and not cli(target, "history")["runs"]
    (target / FILE).write_bytes(b"new")
    (target / "dist/wrong").touch()
    assert cli(target, "resume")["relay_changes"] == {FILE: "different"}
    assert cli(target, "check")["status"] == "passed"
    observed = cli(target, "progress")
    assert observed["relay_changes"] == {FILE: "different"} and observed["verified"] == 1
    assert observed["artifacts"] != observed["relay"]["artifacts"]
    (target / FILE).write_bytes(BODY)
    assert not cli(target, "resume")["relay_changes"]


def test_revalidate_even_with_recomputed_id(checkouts):
    from buildsaga import relay

    source, target = checkouts
    packet = export(source)
    for changes in [
        {"artifacts": {"../other": "0" * 64}}, {"read_by": {FILE: [CASE]}},
        {"handoff": packet["handoff"] | {"mode": "hybrid"}},
        {"handoff": packet["handoff"] | {"command": "anything"}},
        {"retry": {"paused": False, "failures": 3}}, {"required": [CASE, CASE]},
        {"required": [f"test_large.py::test_example[{i}{'a' * 1000}]" for i in range(70)]},
    ]:
        data = packet | changes
        data.pop("id")
        raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        signed = dict(data, id=hashlib.sha256(raw).hexdigest())
        assert "error" in receive(target, signed, code=2)
        if len(raw) > relay.MAX_BYTES:
            with pytest.raises(ValueError, match="64 KiB"):
                relay._packet(data)
    with pytest.raises(ValueError, match="重复"):
        relay.read(b'{"id":"duplicate",' + json.dumps(packet).encode()[1:])
    assert not (target / ".buildsaga").exists()


def test_hidden_git_edits_are_preserved(checkouts):
    source, target = checkouts
    packet = export(source)
    git(target, "update-index", "--assume-unchanged", "credits.md")
    (target / "credits.md").write_text("隐藏的编辑稿")
    assert not git(target, "status", "--porcelain")
    assert "索引" in receive(target, packet, code=2)["error"]
    assert (target / "credits.md").read_text() == "隐藏的编辑稿"
    assert not (target / ".buildsaga").exists()
