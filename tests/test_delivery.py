"""Drive BuildSaga from a separate checkout containing just the example and its tests."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
TEST = "tests/test_statement.py"
RETRY, PAIR, FIELDS = [
    TEST + "::test_" + name
    for name in ("retry_after_commit", "same_value_pair", "compare_persisted_fields")
]


def cli(repo, *args, code=0):
    call = subprocess.run(
        [sys.executable, "-m", "buildsaga", "--json", "-C", repo, *args],
        cwd=ROOT, capture_output=True, text=True, timeout=30,
    )
    assert call.returncode == code, (args, call.stdout, call.stderr)
    return json.loads(call.stdout)


@pytest.fixture
def app(tmp_path, monkeypatch):
    for name in list(os.environ):
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "tests").mkdir()
    shutil.copyfile(ROOT / TEST, tmp_path / TEST)
    shutil.copytree(ROOT / "examples/statement", tmp_path / "examples/statement",
                    ignore=shutil.ignore_patterns("__pycache__"))
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    return tmp_path


def test_delivery_handoff(app):
    cli(app, "plan", "中断后安全重试", "--require", RETRY)
    assert cli(app, "check")["status"] == "passed"
    page = app / "examples/statement/index.html"
    cli(app, "handoff", "hybrid", "--reserve", "index.html", "--until", "编辑者交还")
    edited = page.read_bytes() + b"\n<!-- edited -->\n"
    page.write_bytes(edited)
    draft = app / "draft.css"
    draft.write_text("body { margin: 0 }")
    # A broken external report must neither hide the edits nor replace the next run.
    (app / "junit.xml").write_text("<testsuite")
    state = cli(app, "resume")
    assert state["status"] == "stale"
    assert set(state["changed"]) == {"examples/statement/index.html", "draft.css", "junit.xml"}
    updated = cli(app, "revise", "重试并保留同额交易", "--reason", "商家和金额不能标识交易",
                  "--require", RETRY, "--require", PAIR, "--require", FIELDS)
    assert not updated["cases"] and updated["handoff"]["reserve"] == "index.html"
    cli(app, "handoff", "learning", "--learn", "预测 A 和 B 应分别保留")
    cli(app, "handoff", "auto", "--handback", "模拟编辑者确认已交还")
    assert cli(app, "check")["cases"] == dict.fromkeys([RETRY, PAIR, FIELDS], "passed")
    assert page.read_bytes() == edited and draft.read_text() == "body { margin: 0 }"


@pytest.mark.parametrize("gap", ["missing", "skipped", "failed", "old"])
def test_delivery_rejects_inadequate_evidence(app, gap):
    cli(app, "plan", "保留同额交易", "--require", PAIR)
    tests = app / TEST
    original = tests.read_text()
    if gap == "old":
        # Produce a genuine old report, then withhold this run's report.
        subprocess.run([sys.executable, "-m", "pytest", "-q", "--junitxml=prior.xml"],
                       check=True, cwd=app, capture_output=True)
        (app / "conftest.py").write_text(
            "def pytest_configure(config):\n    config.option.xmlpath = None\n"
        )
    else:
        name = "def test_same_value_pair(tmp_path):"
        change = {"missing": "def uncollected(tmp_path):",
                  "skipped": name + "\n    pytest.skip()",
                  "failed": name + "\n    assert False"}[gap]
        assert name in original
        tests.write_text(original.replace(name, change))
    state = cli(app, "check", code=1)
    assert state["status"] != "passed"
    assert state["cases"][PAIR] == ("invalid" if gap == "old" else gap)
    if gap == "old":
        assert (app / "prior.xml").is_file() and state["report_sha256"] is None
