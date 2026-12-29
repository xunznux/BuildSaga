"""Actual delivery files can be outside the Git-visible snapshot."""

import hashlib
import json
import os
import subprocess
from zipfile import ZipFile

import pytest

from buildsaga import workflow
from buildsaga.__main__ import main, summary


WHEEL = "dist/指南 1.whl"
TEST = "test_install.py::test_guide"


@pytest.fixture
def project(tmp_path):
    root = tmp_path.resolve()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    (root / ".gitignore").write_text("dist/\n")
    (root / "dist").mkdir()
    with ZipFile(root / WHEEL, "w") as package:
        package.writestr("delivery.md", "install notes")
    (root / "test_install.py").write_text(
        f'from zipfile import ZipFile\n\ndef test_guide():\n'
        f'    with ZipFile({WHEEL!r}) as z:\n'
        '        assert "delivery.md" in z.namelist()\n'
    )
    workflow.make_plan(root, "检查安装包里的指南", [TEST], "发行验收")
    return root


def cli(root, capsys, *args, code=0):
    assert main(["--json", "-C", str(root), *args]) == code
    return json.loads(capsys.readouterr().out)


def test_replaced_wheel_invalidates_delivery(project, capsys):
    wheel = project / WHEEL
    original = wheel.read_bytes()
    expected = {WHEEL: hashlib.sha256(original).hexdigest()}
    first = cli(wheel.parent, capsys, "check", "--artifact", WHEEL)
    assert first["status"] == "passed" and first["artifacts"] == expected
    assert expected[WHEEL] in summary(first)
    (wheel.parent / "unrelated").touch()
    assert cli(project, capsys, "resume") == first
    info = wheel.stat()
    wheel.write_bytes(original.replace(b"delivery.md", b"replaced.md"))
    os.utime(wheel, ns=(info.st_atime_ns, info.st_mtime_ns))
    stale = cli(project, capsys, "progress")
    assert stale["status"] == "stale" and stale["changed"] == [WHEEL]
    assert stale["verified"] == 0 and stale["artifacts"] == expected
    assert "有效工程检查" in cli(project, capsys, "review", "--finish", code=2)["error"]
    failed = cli(project, capsys, "check", code=1)
    assert failed["status"] == "failed" and failed["artifacts"] != expected
    wheel.write_bytes(original)
    fixed = cli(project, capsys, "check", "--hypothesis", "换回包含指南的包")
    assert fixed["status"] == "passed" and fixed["artifacts"] == expected
    runs = cli(project, capsys, "history")["runs"]
    assert [r["artifacts"] for r in runs] == [expected, failed["artifacts"], expected]
    assert all("snapshot" not in run for run in runs)
    for value in ("install notes", "unrelated", ".gitignore", str(project)):
        assert value not in str(runs)


def test_changed_during_check_stays_stale(project, capsys):
    wheel = project / WHEEL
    initial = wheel.read_bytes()
    test = project / "test_install.py"
    test.write_text(test.read_text() + f"    from pathlib import Path\n    Path({WHEEL!r}).unlink()\n")
    stale = cli(project, capsys, "check", "--artifact", WHEEL, code=1)
    assert stale["cases"][TEST] == "passed" and stale["changed"] == [WHEEL]
    assert "交付" in cli(project, capsys, "check", code=2)["error"]
    wheel.write_bytes(initial)
    assert cli(project, capsys, "resume")["status"] == "stale"
    assert len(cli(project, capsys, "history")["runs"]) == 1


def test_scope_follows_revision(project, capsys):
    other = "dist/report.txt"
    (project / other).touch()
    result = cli(project, capsys, "check", "--artifact", other, "--artifact", WHEEL)
    assert set(result["artifacts"]) == {WHEEL, other}
    (project / other).unlink()
    assert workflow.resume(project)["changed"] == [other]
    assert list(cli(project, capsys, "check", "--artifact", WHEEL)["artifacts"]) == [WHEEL]
    revised = workflow.make_plan(project, "新版本", [TEST], "交付", "先验源码")
    assert revised["artifacts"] == {}
    assert not cli(project, capsys, "check")["artifacts"]


def test_explicit_reset_keeps_history(project, capsys):
    first = cli(project, capsys, "check", "--artifact", "./" + WHEEL)
    assert list(first["artifacts"]) == [WHEEL]
    assert not cli(project, capsys, "check", "--no-artifacts")["artifacts"]
    assert not cli(project, capsys, "check")["artifacts"]
    runs = cli(project, capsys, "history")["runs"]
    assert [r["artifacts"] for r in runs] == [first["artifacts"], {}, {}]


def test_reject_before_running(project, capsys):
    dist = project / "dist"
    (dist / "alias").symlink_to(project / WHEEL)
    (dist / "linked").symlink_to(project)
    (dist / "hard").hardlink_to(project / "test_install.py")
    (dist / "BUILDSAGA_PRIVATE").touch()
    (project / " guide.whl").touch()
    (project / "conftest.py").write_text('from pathlib import Path\nPath("ran").touch()\n')
    for name in ("", "./ guide.whl", WHEEL + "/.", str(project / WHEEL), "../outside", "dist", ".git/config",
                 ".buildsaga/local/state.sqlite", "dist/../test_install.py", "dist/alias",
                 "dist/linked/test_install.py", "dist/hard", "dist/missing", "dist/BUILDSAGA_PRIVATE"):
        error = cli(project, capsys, "check", "--artifact", name, code=2)["error"]
        assert error and "BUILDSAGA_PRIVATE" not in error and str(project) not in error
    assert cli(project, capsys, "history")["runs"] == []
    assert not (project / "ran").exists()


def test_link_or_special_file_replacing_artifact_is_stale(project):
    workflow.check(project, artifacts=[WHEEL])
    wheel = project / WHEEL
    other = project.parent / "copy"
    wheel.rename(other)
    wheel.symlink_to(other)
    assert WHEEL in workflow.resume(project)["changed"]
    wheel.unlink()
    if hasattr(os, "mkfifo"):
        os.mkfifo(wheel)
        assert workflow.resume(project)["status"] == "stale"
        wheel.unlink()
    other.rename(wheel)
    assert workflow.resume(project)["status"] == "passed"
    wheel.parent.rename(project.parent / "elsewhere")
    wheel.parent.symlink_to(project.parent / "elsewhere", target_is_directory=True)
    assert WHEEL in workflow.resume(project)["changed"]


def test_only_valid_binding_upgrades_old_runs(project):
    from buildsaga import store

    first = workflow.check(project)
    assert not first["artifacts"]
    with pytest.raises(ValueError, match="交付文件"):
        workflow.check(project, artifacts=["dist/absent"])
    with store.database(project) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 1
        old = store.history(db)["runs"][0]
    current = workflow.check(project, artifacts=[WHEEL])
    with store.database(project) as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        assert store.history(db)["runs"][0] == old
        assert store.last_artifacts(db, current["stage"]) == current["artifacts"]
        assert not store.brief(db)


def test_swapped_parent_cannot_substitute_file(project, monkeypatch):
    from buildsaga import workspace

    if os.open not in os.supports_dir_fd or not hasattr(os, "O_NOFOLLOW"):
        pytest.skip("requires directory descriptors")
    original = workspace._artifact

    def swap(root, relative, expected):
        outside = project.parent / "moved"
        (project / "dist").rename(outside)
        (project / "dist").symlink_to(outside, target_is_directory=True)
        return original(root, relative, expected)

    monkeypatch.setattr(workspace, "_artifact", swap)
    with pytest.raises(ValueError, match="交付文件"):
        workflow.check(project, artifacts=[WHEEL])
    assert workflow.resume(project)["run_id"] is None
