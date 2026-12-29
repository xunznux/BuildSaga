import json
import subprocess

import pytest

from buildsaga.workspace import changes, find_root, local_dir, snapshot


def git(root, *args):
    return subprocess.check_output(
        ["git", "-c", "user.name=Test", "-c", "user.email=test@example.org", *args],
        cwd=root,
    )


@pytest.fixture
def repo(tmp_path):
    root = tmp_path / "工作 区"
    root.mkdir()
    git(root, "init", "-q", "-b", "main")
    return root


def test_discovery_is_read_only(repo, monkeypatch):
    nested = repo / "src"
    nested.mkdir()
    monkeypatch.setenv("GIT_DIR", str(repo / ".git"))
    assert find_root(nested) == repo.resolve()
    assert local_dir(repo) is None
    assert not (repo / ".buildsaga").exists()
    with pytest.raises(ValueError):
        find_root(repo.parent)
    with pytest.raises(ValueError):
        local_dir(nested, create=True)
    assert not (nested / ".buildsaga").exists()


def test_private_directory_does_not_dirty_repository_or_change_snapshot(repo):
    baseline = snapshot(repo)
    assert baseline == {"head": None, "branch": "main", "files": {}}
    local = local_dir(repo, create=True)
    assert local == repo / ".buildsaga/local"
    (local / "state.sqlite-wal").write_bytes(b"private")
    (local / "drafts").mkdir()
    (local / "drafts/article.md").write_text("private")
    assert local_dir(repo) == local_dir(repo, create=True) == local
    assert snapshot(repo) == baseline
    assert git(repo, "status", "--porcelain", "-uall") == b""
    assert not (repo / ".gitignore").exists()


@pytest.mark.parametrize("name", [".buildsaga", ".buildsaga/local", ".buildsaga/local/db.sqlite"])
def test_local_rejects_symlink_at_any_level(repo, name):
    target = repo.parent / "outside"
    target.mkdir()
    if name.endswith("sqlite"):
        local_dir(repo, create=True)
    link = repo / name
    link.parent.mkdir(exist_ok=True, parents=True)
    link.symlink_to(target, target_is_directory=True)
    for create in [False, True]:
        with pytest.raises(ValueError):
            local_dir(repo, create=create)
    assert not list(target.iterdir())


def test_private_store_refuses_existing_user_directory(repo):
    target = repo / ".buildsaga/local"
    target.mkdir(parents=True)
    data = target / "state.sqlite"
    data.write_text("mine")
    with pytest.raises(ValueError):
        local_dir(repo, create=True)
    assert list(target.iterdir()) == [data]
    assert data.read_text() == "mine"


def test_ignore_rule_conflict_is_not_overwritten(repo):
    local = local_dir(repo, create=True)
    ignore = local / ".gitignore"
    ignore.write_text("mine\n")
    with pytest.raises(ValueError):
        local_dir(repo, create=True)
    assert ignore.read_text() == "mine\n"


def test_nested_ignore_cannot_expose_a_private_draft(repo):
    nested = local_dir(repo, create=True) / "drafts/local"
    nested.mkdir(parents=True)
    (nested / ".gitignore").write_text("!article.md\n")
    with pytest.raises(ValueError):
        local_dir(repo)


def test_store_rejects_hardlink_to_external_file(repo):
    external = repo.parent / "external"
    external.write_text("mine")
    local = local_dir(repo, create=True)
    (local / "state.sqlite").hardlink_to(external)
    with pytest.raises(ValueError):
        local_dir(repo)
    assert external.read_text() == "mine"


def test_store_refuses_force_added_file_even_after_staged_deletion(repo):
    local = local_dir(repo, create=True)
    (local / "draft").write_text("tracked")
    git(repo, "add", "-f", ".buildsaga/local/draft")
    with pytest.raises(ValueError):
        local_dir(repo, create=True)
    git(repo, "commit", "-qm", "tracked")
    git(repo, "rm", "-q", ".buildsaga/local/draft")
    with pytest.raises(ValueError):
        local_dir(repo, create=True)


def test_resume_detects_content_and_index_changes_without_recording_values(repo):
    (repo / ".gitignore").write_text("cache/\n")
    file = repo / "ui.py"
    file.write_text("old")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "initial")
    before = snapshot(repo)
    file.write_text("human-edit")
    git(repo, "add", "ui.py")
    staged = snapshot(repo)
    file.write_text("old")
    (repo / "cache").mkdir()
    (repo / "cache/value").write_text("ignored")
    extra = repo / "new\tfile.txt"
    extra.write_text("untracked-content")
    after = snapshot(repo)
    assert changes(before, staged) == ["ui.py"]
    assert changes(staged, after) == ["new\tfile.txt", "ui.py"]
    assert changes(before, after) == ["new\tfile.txt", "ui.py"]
    extra.write_text("other")
    assert changes(after, snapshot(repo)) == ["new\tfile.txt"]
    assert file.read_text() == "old"
    assert "human-edit" not in json.dumps(staged)
    assert "untracked-content" not in json.dumps(after)
    assert json.loads(json.dumps(after)) == after


def test_deletion_rename_and_linked_worktree(repo):
    primary = local_dir(repo, create=True)
    (primary / "secret").write_text("local only")
    a = repo / "a"
    a.write_text("a")
    git(repo, "add", "a")
    git(repo, "commit", "-qm", "first")
    before = snapshot(repo)
    other = repo.parent / "secondary"
    git(repo, "worktree", "add", "-q", "-b", "side", str(other))
    assert find_root(other) == other.resolve()
    assert local_dir(other) is None
    assert not (local_dir(other, create=True) / "secret").exists()
    assert changes(before, snapshot(other)) == ["<branch>"]
    git(repo, "mv", "a", "b")
    renamed = snapshot(repo)
    assert changes(before, renamed) == ["a", "b"]
    git(repo, "commit", "-qm", "move")
    committed = snapshot(repo)
    assert changes(renamed, committed) == ["<HEAD>"]
    (repo / "b").unlink()
    assert changes(committed, snapshot(repo)) == ["b"]


def test_tracked_directory_replaced_by_link_does_not_read_outside(repo):
    directory = repo / "src"
    directory.mkdir()
    (directory / "file").write_text("original")
    git(repo, "add", "src")
    before = snapshot(repo)
    outside = repo.parent / "outside"
    directory.rename(outside)
    directory.symlink_to(outside, target_is_directory=True)
    after = snapshot(repo)
    assert "src/file" in changes(before, after)
    (outside / "file").write_text("changed outside")
    assert snapshot(repo) == after


def test_snapshot_lists_tracked_and_new_files_together(repo, monkeypatch):
    from buildsaga import workspace

    # A new filename can look exactly like the stage metadata of a tracked file.
    unusual = "H 100644 " + "0" * 40 + " 0\tother\nfile"
    (repo / unusual).write_text("draft")
    (repo / "tracked").write_text("original")
    git(repo, "add", "tracked")
    (repo / ".gitignore").write_text("tracked\ncache\n")
    (repo / "cache").write_text("ignored")
    calls = []
    original = workspace._git

    def counted(root, *args, **kwargs):
        if args[0] == "ls-files":
            calls.append(args)
        return original(root, *args, **kwargs)

    monkeypatch.setattr(workspace, "_git", counted)
    files = snapshot(repo)["files"]
    assert set(files) == {".gitignore", "tracked", unusual}
    assert files["tracked"]["index"] == git(repo, "ls-files", "--stage").decode().split("\t")[0]
    assert files[unusual]["index"] is None
    assert len(calls) == 1


def test_snapshot_refuses_untracked_nested_repository(repo):
    child = repo / "nested"
    child.mkdir()
    git(child, "init", "-q")
    with pytest.raises(ValueError, match="嵌套"):
        snapshot(repo)


def test_snapshot_preserves_skip_worktree_and_refuses_conflict(repo):
    (repo / "ui").write_text("draft")
    git(repo, "add", "ui")
    before = snapshot(repo)
    git(repo, "update-index", "--skip-worktree", "ui")
    assert snapshot(repo) == before
    git(repo, "update-index", "--no-skip-worktree", "ui")
    oid = git(repo, "rev-parse", ":ui").decode().strip()
    git(repo, "rm", "--cached", "-q", "ui")
    subprocess.run(["git", "update-index", "--index-info"], cwd=repo, check=True,
                   text=True, input=f"100644 {oid} 2\tui\n100644 {oid} 3\tui\n")
    with pytest.raises(ValueError, match="合并冲突"):
        snapshot(repo)
