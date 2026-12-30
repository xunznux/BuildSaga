"""Delivery content must come from the right path in the specified required case."""
from contextlib import closing
import json
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from buildsaga import store

CASE = "test_send.py::test_manual"
PATH = "dist/guide.whl"
COPY = "backup/guide.whl"
SAMPLE = """from buildsaga import read_artifact

def test_manual(request):
    assert read_artifact(request, {path!r}) == b'guide'
"""


def cli(root, *args, code=0):
    result = subprocess.run(
        [sys.executable, "-m", "buildsaga", "--json", "-C", root, *args],
        cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == code, (result.stdout, result.stderr)
    return json.loads(result.stdout)


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("dist/\nbackup/\n")
    for name in (PATH, COPY):
        (tmp_path / name).parent.mkdir()
        (tmp_path / name).write_bytes(b"guide")
    (tmp_path / "test_send.py").write_text(SAMPLE.format(path=COPY))
    cli(tmp_path, "plan", "验实际交付件", "--require", CASE)
    return tmp_path


def test_wrong_copy_never_qualifies(repo):
    # Even byte-for-byte twins are distinct delivery targets.
    result = cli(repo, "check", "--read-by", PATH, CASE, code=1)
    assert result["exit_code"] == 0 and result["status"] == "incomplete"
    assert result["read_by"] == result["missing_reads"] == {PATH: [CASE]}
    assert result["cases"][CASE] == "unverified"
    assert cli(repo, "progress")["verified"] == 0
    assert "有效工程检查" in cli(repo, "review", "--finish", code=2)["error"]
    assert COPY not in str(cli(repo, "history"))
    assert cli(repo, "resume") == result


def test_retry_keeps_binding(repo):
    (repo / PATH).write_bytes(b"broken")
    prior = cli(repo, "check", "--read-by", PATH, CASE, code=1)
    assert prior["status"] == "incomplete"
    args = ["check", "--hypothesis", "让检查读取交付包"]
    assert "读取" in cli(repo, *args, "--no-artifacts", code=2)["error"]
    (repo / "test_send.py").write_text(SAMPLE.format(path=PATH))
    failure = cli(repo, *args, code=1)
    assert failure["status"] == "failed" and failure["cases"][CASE] == "failed"
    (repo / PATH).write_bytes(b"guide")
    assert cli(repo, "resume")["status"] == "stale"
    passed = cli(repo, "check", "--hypothesis", "恢复带有指南的交付包")
    assert passed["status"] == "passed" and passed["missing_reads"] == {}
    assert passed["read_by"] == {PATH: [CASE]} and set(passed["artifacts"]) == {PATH}
    runs = cli(repo, "history")["runs"]
    assert len(runs) == 3 and all(r["read_by"] == {PATH: [CASE]} for r in runs)
    revised = cli(repo, "revise", "改版", "--require", CASE, "--reason", "更换验收对象")
    assert not revised["read_by"] and not revised["artifacts"]


def test_scope_requires_known_case_before_start(repo):
    for path, test in [("../escape", CASE), (PATH, "test_send.py::test_other"), ("dist/missing", CASE)]:
        assert "error" in cli(repo, "check", "--read-by", path, test, code=2)
    assert not cli(repo, "history")["runs"]


def test_binding_survives_interruption(repo, monkeypatch):
    from buildsaga import workflow

    def stop(*args, **kwargs):
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        patch.setattr(workflow, "run_pytest", stop)
        with pytest.raises(KeyboardInterrupt):
            workflow.check(repo.resolve(), read_by=[(PATH, CASE)])
    pending = cli(repo, "resume")
    assert pending["status"] == "pending" and pending["read_by"] == {PATH: [CASE]}
    cli(repo, "resolve", pending["run_id"], "--note", "已核对退出")
    assert cli(repo, "check", code=1)["status"] == "incomplete"


def test_v5_writer_already_past_version_check_cannot_drop_read_scope(repo):
    with store.database(repo, write=True) as db:
        stage = store.current(db)["stage"]
        files = {PATH: "digest"}
        original = store.begin(db, stage, {}, artifacts=files)
        store.finish(db, original, {"status": "passed"})
        before = store.attempts(db, stage)[0]

    # The v5 process validated its connection but did not yet acquire the write lock.
    with closing(sqlite3.connect(repo / ".buildsaga/local/state.sqlite")) as old:
        assert old.execute("PRAGMA user_version").fetchone()[0] == 5
        with store.database(repo, write=True) as db:
            run = store.begin(db, stage, {}, artifacts=files, read_by={PATH: [CASE]})
            store.finish(db, run, {"status": "passed"})
        with old:
            old.execute("BEGIN IMMEDIATE")
            with pytest.raises(sqlite3.IntegrityError):
                old.execute("INSERT INTO runs(run_id,stage,started,snapshot,hypothesis) "
                            "VALUES ('old', ?, 'now', '{}', '')", (stage,))

    with store.database(repo, write=True) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 6
        assert store.attempts(db, stage)[0] == dict(before, read_by={})
        assert store.last_scope(db, stage) == dict(artifacts=files, read_by={PATH: [CASE]})
        revised = store.plan(db, "下一版", [CASE], {}, source="需求", reason="更换验收对象")
        store.begin(db, revised, {})
        assert store.last_scope(db, revised) == dict(artifacts={}, read_by={})


@pytest.mark.parametrize("write", [False, True])
def test_store_checks_version_inside_transaction(repo, monkeypatch, write):
    connect = sqlite3.connect
    checks = []

    def observe(*args, **kwargs):
        db = connect(*args, **kwargs)

        def trace(statement):
            if statement in ("PRAGMA application_id", "PRAGMA user_version"):
                checks.append(db.in_transaction)

        db.set_trace_callback(trace)
        return db

    monkeypatch.setattr(sqlite3, "connect", observe)
    with store.database(repo, write=write):
        assert checks == [True, True]
