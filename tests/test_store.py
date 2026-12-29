import subprocess

import pytest

from buildsaga import store


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path.resolve()


def create(db, **options):
    return store.plan(db, "每笔只记录一次", ["test_a.py::test_one"], {}, source="需求 1", **options)


def test_read_only_and_atomic_plan(repo):
    with store.database(repo) as db:
        assert not store.history(db)["plans"]
    assert not (repo / ".buildsaga").exists()
    with pytest.raises(RuntimeError), store.database(repo, write=True, create=True) as db:
        create(db)
        raise RuntimeError("interrupt")
    with store.database(repo) as db:
        assert store.current(db) is None


def test_revision_preserves_criteria_and_history(repo):
    with store.database(repo, write=True, create=True) as db:
        assert create(db) == "t1-r1"
        with pytest.raises(ValueError, match="收尾"):
            create(db)
        with pytest.raises(ValueError, match="移除"):
            store.plan(db, "少一个检查", ["test_a.py::test_two"], {}, source="用户", reason="修改")
        assert create(db, reason="补充限制") == "t1-r2"
    with store.database(repo) as db:
        assert store.current(db)["revision"] == 2
        assert [p["reason"] for p in store.history(db)["plans"]] == ["", "补充限制"]


def test_interrupted_action_and_idempotent_result(repo):
    with store.database(repo, write=True, create=True) as db:
        run_id = store.begin(db, create(db), {"files": {"private.py": "digest"}})
    with store.database(repo, write=True) as db:
        with pytest.raises(ValueError, match="尚未结束"):
            store.begin(db, "t1-r1", {})
        assert store.attempts(db, "t1-r1")[0]["result"] is None
        store.finish(db, run_id, {"passed": False})
        store.finish(db, run_id, {"passed": False})
        with pytest.raises(ValueError, match="拒绝覆盖"):
            store.finish(db, run_id, {"passed": True})
    with store.database(repo) as db:
        recorded = store.history(db)["runs"]
        assert len(recorded) == 1 and not recorded[0]["result"]["passed"]
        assert "private.py" not in str(recorded)


@pytest.mark.parametrize("value", ["", "  ", "BUILDSAGA_PRIVATE", "note\nmore", "/Users/name/test"])
def test_private_or_invalid_notes(value):
    with pytest.raises(ValueError):
        store.note(value)


def test_unknown_store_is_preserved(repo):
    from buildsaga.workspace import local_dir
    path = local_dir(repo, create=True) / "state.sqlite"
    path.touch()
    with pytest.raises(ValueError, match="来源"), store.database(repo, write=True, create=True):
        pytest.fail("must not adopt unrecognized database")
    assert path.read_bytes() == b""
