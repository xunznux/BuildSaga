"""Black-box checks. Every operation starts with a fresh interpreter."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
GOAL = "重试后每笔交易都恰好保留一次"
UNIQUE, PAIR, COMPLETE = (
    f"test_ledger.py::test_{test}" for test in ("no_duplicates", "pair", "complete")
)
PASS = dict.fromkeys((UNIQUE, PAIR, COMPLETE), "passed")
TESTS = """from ledger import ids


def test_no_duplicates():
    assert len(ids) == len(set(ids))


def test_pair():
    assert "tx1" in ids and "tx2" in ids


def test_complete():
    assert sorted(ids) == ["tx1", "tx2", "tx3"]
"""
FULL = 'ids = ["tx1", "tx2", "tx3"]\n'


def git(repo, *args):
    return subprocess.check_output(["git", *args], cwd=repo)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    # A developer may run these tests from a Git hook or with signing enabled.
    for key in list(os.environ):
        if key.startswith("GIT_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    project = tmp_path / "账单 样例"
    project.mkdir()
    git(project, "init", "-q", "-b", "main")
    (project / "ledger.py").write_text(FULL)
    (project / "test_ledger.py").write_text(TESTS)
    (project / "index.html").write_text("<button>导入</button>", encoding="utf-8")
    git(project, "add", ".")
    git(
        project, "-c", "user.name=Test", "-c", "user.email=test@example.org",
        "commit", "-qm", "fixture",
    )
    return project


def cli(repo, *args, code=0):
    process = subprocess.run(
        [sys.executable, "-m", "buildsaga", "--json", "-C", str(repo), *args],
        cwd=ROOT, capture_output=True, encoding="utf-8", timeout=30,
    )
    assert process.returncode == code, (args, process.stdout, process.stderr)
    return json.loads(process.stdout)


def plan(repo):
    result = cli(
        repo, "plan", GOAL, "--require", UNIQUE, "--require", PAIR,
        "--require", COMPLETE,
    )
    assert result["status"] == "planned"


@pytest.mark.parametrize("gap", ["skipped", "missing"])
def test_resume_identifies_the_unverified_case_despite_two_passes(repo, gap):
    plan(repo)
    # A passing result already exists for this exact plan, but not this revision of the tests.
    assert cli(repo, "check")["status"] == "passed"
    replacement = {
        "skipped": 'def test_pair():\n    import pytest\n    pytest.skip("fixture")',
        "missing": "def uncollected_pair():",
    }[gap]
    (repo / "test_ledger.py").write_text(TESTS.replace("def test_pair():", replacement))
    checked = cli(repo, "check", code=1)
    assert checked["status"] == "incomplete"
    assert checked["cases"] == {**PASS, PAIR: gap}
    resumed = cli(repo, "resume")
    assert resumed["status"] == "incomplete"
    assert resumed["cases"] == checked["cases"]
    assert resumed["next"]
    first, second = cli(repo, "history")["runs"]
    assert first["result"]["passed"]
    assert second["result"]["exit_code"] == 0
    assert not second["result"]["passed"]


def test_only_completeness_detects_missing_third_transaction(repo):
    (repo / "ledger.py").write_text('ids = ["tx1", "tx2"]\n')
    plan(repo)
    failed = cli(repo, "check", code=1)
    assert failed["status"] == "failed"
    assert failed["cases"] == {**PASS, COMPLETE: "failed"}
    assert cli(repo, "resume")["cases"] == failed["cases"]

    (repo / "ledger.py").write_text(FULL)
    fixed = cli(repo, "check", "--hypothesis", "恢复遗漏的第三笔交易后应与输入一致")
    assert fixed["status"] == "passed"
    assert fixed["cases"] == PASS
    assert cli(repo, "resume")["status"] == "passed"
    failed_run, fixed_run = cli(repo, "history")["runs"]
    assert failed_run["result"]["cases"] == failed["cases"]
    assert fixed_run["result"]["cases"] == PASS


def test_resume_marks_previous_pass_stale_without_rewriting_local_edits(repo):
    assert cli(repo, "inspect")["status"] == "empty"
    assert not (repo / ".buildsaga").exists()
    plan(repo)
    assert cli(repo, "check")["status"] == "passed"
    assert git(repo, "status", "--porcelain", "-uall") == b""

    page = repo / "index.html"
    page.write_text("<button>重试</button>", encoding="utf-8")
    git(repo, "add", "index.html")
    staged = git(repo, "show", ":index.html")
    page.write_text("<button>核对明细</button>", encoding="utf-8")
    draft = repo / "draft.js"
    draft.write_text("// work in progress")
    edits = {path: path.read_bytes() for path in (page, draft)}

    for _ in range(2):
        resumed = cli(repo, "resume")
        assert resumed["status"] == "stale"
        assert resumed["cases"] == PASS
        assert set(resumed["changed"]) == {"index.html", "draft.js"}
        assert resumed["next"]
    assert git(repo, "show", ":index.html") == staged
    for path, content in edits.items():
        assert path.read_bytes() == content


def test_failure_outside_required_cases_is_visible_but_private(repo):
    plan(repo)
    (repo / "test_ledger.py").write_text(
        TESTS + "\ndef test_private_merchant(): assert False, 'private assertion'\n"
    )
    result = cli(repo, "check", code=1)
    assert result["status"] == "failed" and result["cases"] == PASS
    assert result["outside_failures"] == 1
    summary = subprocess.check_output(
        [sys.executable, "-m", "buildsaga", "-C", repo, "resume"], cwd=ROOT, text=True,
    )
    assert "必测清单外" in summary and "1 项" in summary
    for data in [summary, result, cli(repo, "history")]:
        assert "private_merchant" not in str(data)
        assert "private assertion" not in str(data)
    (repo / "page.html").write_text("edit")
    stale = cli(repo, "resume")
    assert stale["status"] == "stale" and stale["outside_failures"] == 1
    assert "上次的缺口" in stale["next"]


def test_opt_in_failure_details_only_reach_stderr_for_one_run(repo):
    plan(repo)
    (repo / "test_ledger.py").write_text(TESTS + """
def test_private_merchant():
    print("captured output")
    assert False, "private assertion"

def test_other(missing_fixture):
    pass
""")
    proc = subprocess.run(
        [sys.executable, "-m", "buildsaga", "--json", "-C", repo, "check", "--show-failures"],
        cwd=ROOT, capture_output=True, text=True,
    )
    assert proc.returncode == 1
    result = json.loads(proc.stdout)
    assert result["cases"] == PASS and result["outside_failures"] == 2
    assert "test_private_merchant" in proc.stderr and "private assertion" in proc.stderr
    assert "test_other" in proc.stderr and "captured output" not in proc.stderr
    history = cli(repo, "history")
    assert len(history["runs"]) == 1
    for value in ("private assertion", "test_private_merchant", "test_other", "captured output"):
        assert value not in proc.stdout and value not in str(history)
        assert value.encode() not in (repo / ".buildsaga/local/state.sqlite").read_bytes()
