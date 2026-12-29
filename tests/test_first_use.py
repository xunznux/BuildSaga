"""First use in a trusted checkout, with fresh interpreters on each handoff."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
FILE = "tests/test_shelf.py"
PARAM = FILE + "::TestList::test_title"
GOAL = "忽略书名前后空白，保留原顺序"


@pytest.fixture
def project(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    repo = (tmp_path / "周末 书单").resolve()
    (repo / "tests").mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    (repo / "shelf.py").write_text("def title(s): return s\n")
    (repo / FILE).write_text(
        'import pytest\nfrom shelf import title\n\n'
        'class TestList:\n'
        '    @pytest.mark.parametrize("s", ["海 风", " 海风 "], ids=["mid space", "outer::space"])\n'
        '    def test_title(self, s): assert title(s) == s.strip()\n'
    )
    return repo


def cli(project, *args, code=0):
    call = subprocess.run(
        [sys.executable, "-m", "buildsaga", "--json", "-C", project, *args],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert call.returncode == code, (args, call.stdout, call.stderr)
    return json.loads(call.stdout)


def test_collect_then_resume(project, monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k no_match")
    (project / "pytest.ini").write_text("[pytest]\naddopts = -k no_match\n")
    (project / "test_blank.py").write_text("def test_blank(): pass\n")
    (project / "test_other.py").write_text("def test_unrelated(): pass\n")
    note = project / "notes.md"
    note.write_bytes(b"staged")
    subprocess.run(["git", "add", "notes.md"], cwd=project, check=True)
    note.write_bytes(b"edited")
    required = ["test_blank.py::test_blank", PARAM + "[mid space]", PARAM + "[outer::space]"]
    planned = cli(project / "tests", "plan", GOAL, "--collect-file", FILE, "--collect-file", "test_blank.py")
    assert planned["required"] == required
    assert planned["status"] == "planned" and not planned["cases"]
    assert cli(project, "history")["runs"] == []
    assert not (project / ".pytest_cache").exists()
    assert not (project / "tests/__pycache__").exists()
    failed = cli(project, "check", code=1)
    assert failed["cases"] == dict(zip(required, ["passed", "passed", "failed"]))
    assert cli(project, "resume") == failed
    (project / "shelf.py").write_text("def title(s): return s.strip()\n")
    assert cli(project, "resume")["status"] == "stale"
    fixed = cli(project, "check", "--hypothesis", "仅删首尾空白")
    assert fixed["status"] == "passed" and fixed["cases"] == dict.fromkeys(required, "passed")
    assert note.read_bytes() == b"edited"
    assert subprocess.check_output(["git", "show", ":notes.md"], cwd=project) == b"staged"


def test_collect_does_not_relax_revision(project):
    original = cli(project, "plan", GOAL, "--collect-file", FILE)
    (project / FILE).write_text("def test_new(): pass\n")
    args = ["revise", GOAL, "--reason", "补充条件", "--collect-file", FILE]
    assert "移除" in cli(project, *args, code=2)["error"]
    assert cli(project, "resume")["required"] == original["required"]
    assert cli(project, "check", code=1)["cases"] == dict.fromkeys(original["required"], "missing")


def test_import_failure_never_creates_plan(project):
    (project / "test_other.py").write_text('raise RuntimeError("private diagnostic")\n')
    rejected = cli(project, "plan", GOAL, "--collect-file", FILE, code=2)
    assert "收集" in rejected["error"] and "private diagnostic" not in str(rejected)
    assert not (project / ".buildsaga").exists()


def test_collection_requires_explicit_trusted_request(project):
    marker = project / "hook.txt"
    (project / "conftest.py").write_text('from pathlib import Path\nPath("hook.txt").touch()\n')
    (project / "link.py").symlink_to(project / FILE)
    for op in ["inspect", "resume", "progress"]:
        assert cli(project, op)["status"] == "empty"
    for path in ["missing.py", "link.py", "../other.py", ".buildsaga/local/test_x.py", FILE + "::test_x"]:
        assert "error" in cli(project, "plan", GOAL, "--collect-file", path, code=2)
    assert "error" in cli(project, "plan", "--brief", "i2", "--collect-file", FILE, code=2)
    assert not (project / ".buildsaga").exists()
    cli(project, "plan", GOAL, "--require", PARAM + "[mid space]")
    assert "收尾" in cli(project, "plan", GOAL, "--collect-file", FILE, code=2)["error"]
    cli(project, "handoff", "auto", "--block", "环境变化", "--next", "复查依赖")
    assert "阻塞" in cli(project, "revise", GOAL, "--reason", "修改", "--collect-file", FILE,
                       code=2)["error"]
    assert not marker.exists()


def test_uncollected_file_rejects_partial_plan(project):
    (project / "test_empty.py").write_text("def helper(): pass\n")
    result = cli(project, "plan", GOAL, "--collect-file", "test_empty.py", "--collect-file", FILE, code=2)
    assert "未收集" in result["error"]
    assert not (project / ".buildsaga").exists()


def test_sensitive_parameters_stay_out_of_plan(project):
    secret = "BUILDSAGA_PRIVATE_FIXTURE"
    tests = project / FILE
    tests.write_text(tests.read_text().replace("mid space", secret))
    result = cli(project, "plan", GOAL, "--collect-file", FILE, code=2)
    assert "脱敏" in result["error"] and secret not in str(result)
    assert not (project / ".buildsaga").exists()


@pytest.mark.parametrize("error", ["", "raise RuntimeError('private diagnostic')"])
def test_collection_changes_are_preserved_and_reported(project, error):
    (project / "conftest.py").write_text(
        'from pathlib import Path\nPath("notes.md").write_text("edit")\n' + error
    )
    result = cli(project, "plan", GOAL, "--collect-file", FILE, code=2)
    assert "工作区发生变化" in result["error"] and "private diagnostic" not in str(result)
    assert (project / "notes.md").read_text() == "edit"
    assert not (project / ".buildsaga").exists()


def test_explicit_required_and_collected_still_check_the_whole_suite(project):
    (project / "test_blank.py").write_text("def test_blank(): pass\n")
    (project / "test_other.py").write_text("def test_other(): assert False\n")
    explicit = "test_blank.py::test_blank"
    planned = cli(project, "plan", GOAL, "--require", explicit, "--collect-file", FILE)
    assert len(planned["required"]) == 3 and explicit in planned["required"]
    extra = "test_more.py"
    (project / extra).write_text("import pytest\n@pytest.mark.skip\ndef test_more(): pass\n")
    revised = cli(project, "revise", GOAL, "--reason", "补充空书单", "--require", explicit,
                  "--collect-file", FILE, "--collect-file", extra)
    assert set(revised["required"]) == {*planned["required"], extra + "::test_more"}
    assert revised["stage"] == "t1-r2" and revised["run_id"] is None
    checked = cli(project, "check", code=1)
    assert checked["cases"][extra + "::test_more"] == "skipped"
    assert checked["outside_failures"] == 1 and checked["status"] != "passed"


def test_empty_project_uses_metadata_without_running_tests(project, monkeypatch):
    from buildsaga import workflow
    from buildsaga.__main__ import summary

    (project / "conftest.py").write_text('raise RuntimeError("no collection")\n')
    initial = cli(project, "inspect")
    assert initial["runtime"]["pytest"] == pytest.__version__
    assert "pytest " + pytest.__version__ in summary(initial)

    def unavailable(name):
        raise workflow.PackageNotFoundError(name)

    monkeypatch.setattr(workflow, "version", unavailable)
    state = workflow.resume(project)
    assert state["runtime"]["pytest"] is None and "未找到 pytest" in state["next"]
    assert "idea" in state["next"] and not (project / ".buildsaga").exists()
