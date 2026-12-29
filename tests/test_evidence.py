import os
from pathlib import Path
import py_compile
import subprocess
import sys

import pytest

from buildsaga.evidence import run_pytest, validate_nodeid


FIRST = "test_sample.py::test_first"
SECOND = "test_sample.py::test_second"


def run_pair(root, second, **kwargs):
    (root / "test_sample.py").write_text(
        'import pytest\n\ndef test_first():\n    pass\n\n' + second,
        encoding="utf-8",
    )
    return run_pytest(root, [FIRST, SECOND], **kwargs)


@pytest.mark.parametrize(
    "second, state, code",
    [
        ("def test_second(): pass", "passed", 0),
        ("def test_second_other(): pass", "missing", 0),
        ("def test_second(): pytest.skip('private message')", "skipped", 0),
        ("@pytest.mark.xfail\ndef test_second(): assert False", "skipped", 0),
        ("def test_second(): assert False, 'private message'", "failed", 1),
        ("def test_second(unknown_fixture): pass", "error", 1),
    ],
)
def test_exit_code_is_not_proof_of_coverage(tmp_path, second, state, code):
    result = run_pair(tmp_path, second)
    assert result["exit_code"] == code
    assert result["cases"] == {FIRST: "passed", SECOND: state}
    assert result["passed"] is (state == "passed")
    assert len(result["report_sha256"]) == 64
    assert "private message" not in str(result)
    assert str(tmp_path) not in str(result)
    assert list(tmp_path.iterdir()) == [tmp_path / "test_sample.py"]


def test_parametrized_method_and_colliding_junit_classname(tmp_path):
    # pytest mangles both node IDs into classname="test_sample.TestA".
    method = "test_sample.py::TestA::test_x[a::b]"
    (tmp_path / "test_sample.py").write_text(
        'import pytest\nclass TestA:\n'
        '    @pytest.mark.parametrize("v", [1], ids=["a::b"])\n'
        '    def test_x(self, v): pass\n'
    )
    lookalike = "test_sample/TestA.py::test_x[a::b]"
    assert run_pytest(tmp_path, [method])["passed"]
    result = run_pytest(tmp_path, [method, lookalike])
    assert not result["passed"]
    assert result["cases"] == {method: "passed", lookalike: "missing"}


def test_full_suite_ignores_selection_options_and_catches_other_failures(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTEST_ADDOPTS", "-k test_first")
    (tmp_path / "pytest.ini").write_text("[pytest]\naddopts = -k test_first\n")
    (tmp_path / "test_sample.py").write_text(
        "def test_first(): pass\ndef test_other(): assert False\n"
    )
    result = run_pytest(tmp_path, [FIRST])
    assert not result["passed"]
    assert result["exit_code"] == 1
    assert result["cases"] == {FIRST: "passed"}


def test_same_size_edit_with_unchanged_timestamp_cannot_reuse_old_bytecode(tmp_path):
    module = tmp_path / "ledger.py"
    module.write_text("count = 3\n")
    timestamp = module.stat().st_mtime_ns
    # Explicit path also works when BuildSaga itself is running this test.
    cached = tmp_path / "__pycache__" / f"ledger.{sys.implementation.cache_tag}.pyc"
    py_compile.compile(str(module), cfile=str(cached), doraise=True,
                       invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP)
    original = cached.read_bytes()
    module.write_text("count = 2\n")
    os.utime(module, ns=(timestamp, timestamp))
    (tmp_path / "test_sample.py").write_text(
        "from ledger import count\ndef test_first(): assert count == 3\n"
    )
    assert run_pytest(tmp_path, [FIRST])["cases"] == {FIRST: "failed"}
    assert cached.read_bytes() == original


def test_pytest_cache_fixture_is_isolated_even_in_nested_checks(tmp_path):
    source = Path(__file__).resolve().parents[1]
    (tmp_path / "test_sample.py").write_text(
        f"""import sys
sys.path.insert(0, {str(source)!r})
from buildsaga.evidence import run_pytest

def test_first(cache, tmp_path):
    assert cache.get("checks/result", None) is None
    cache.set("checks/result", "outer")
    (tmp_path / "test_inner.py").write_text(
        'def test_inner(cache): assert cache.get("checks/result", None) is None'
    )
    assert run_pytest(tmp_path, ["test_inner.py::test_inner"])["passed"]
    assert cache.get("checks/result", None) == "outer"
    assert not (tmp_path / ".pytest_cache").exists()
""",
        encoding="utf-8",
    )
    assert run_pytest(tmp_path, [FIRST])["passed"]
    assert run_pytest(tmp_path, [FIRST])["passed"]
    assert not (tmp_path / ".pytest_cache").exists()


def test_previous_pass_cannot_replace_missing_report(tmp_path):
    (tmp_path / "junit.xml").write_text("<testsuites/>")
    assert run_pair(tmp_path, "def test_second(): pass")["passed"]
    result = run_pair(tmp_path, "def test_second():\n    import os\n    os._exit(0)")
    assert not result["passed"]
    assert result["exit_code"] == 0
    assert result["report_sha256"] is None


def test_timeout(tmp_path):
    result = run_pair(tmp_path, "def test_second():\n    import time\n    time.sleep(5)", timeout=1)
    assert not result["passed"]
    assert result["exit_code"] is None
    assert "超时" in result["reason"]


@pytest.mark.parametrize("name", [
    "", "../a.py::test_x", "/a.py::test_x", "C:/a.py::test_x", "a.py",
    "a.py::", "a.py::test[", "a.py::test_x\n", "a.py::test_x::-k", "a.py::../f",
])
def test_bad_node_ids(name):
    with pytest.raises(ValueError):
        validate_nodeid(name)


@pytest.mark.parametrize("required", [[], [FIRST, FIRST], ["../test_bad.py::test_x"]])
def test_invalid_plan_does_not_invoke_pytest(tmp_path, required, monkeypatch):
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("unexpected run"))
    assert not run_pytest(tmp_path, required)["passed"]


def test_empty_suite_does_not_pass(tmp_path):
    result = run_pytest(tmp_path, [FIRST])
    assert not result["passed"]
    assert result["exit_code"] == 5
    assert result["cases"] == {FIRST: "missing"}


def test_symlink_to_external_test_is_rejected_before_running(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    (project / "test_sample.py").symlink_to(tmp_path / "outside.py")
    result = run_pytest(project, [FIRST])
    assert not result["passed"]
    assert result["exit_code"] is None


@pytest.mark.parametrize(
    "mutation",
    [
        'suite.set("name", "stale")',
        'xml.getroot().tag = "invalid"',
        'suite.append(case)\n    suite.set("tests", "3")',
        'suite.set("skipped", "1")',
        'case.set("name", "other")',
    ],
    ids=["stale", "invalid-root", "duplicate", "wrong-count", "wrong-name"],
)
def test_untrustworthy_report_is_rejected_even_with_clean_exit(tmp_path, mutation):
    # Damage the XML after the JUnit plugin has finished writing it.
    (tmp_path / "conftest.py").write_text(
        f"""import pytest
from xml.etree import ElementTree as ET

@pytest.hookimpl(wrapper=True)
def pytest_sessionfinish(session):
    yield
    report = session.config.option.xmlpath
    xml = ET.parse(report)
    suite = xml.getroot()[0]
    case = suite.find("testcase")
    {mutation}
    xml.write(report)
"""
    )
    result = run_pair(tmp_path, "def test_second(): pass")
    assert not result["passed"]
    assert result["exit_code"] == 0
    assert result["cases"] == {FIRST: "invalid", SECOND: "invalid"}


def test_failure_excerpts_are_bounded_and_only_use_valid_reports(tmp_path):
    from buildsaga.__main__ import _excerpt

    excerpt = _excerpt("第一行\n\x1b[2J\u202e" + "a" * 300)
    assert excerpt.isprintable() and len(excerpt) == 241 and excerpt.endswith("…")
    (tmp_path / "test_sample.py").write_text(
        "def test_first(): assert False\n"
        + "".join(f"def test_other_{i}(): assert False\n" for i in range(12))
    )
    details = []
    result = run_pytest(tmp_path, [FIRST], diagnostics=details)
    assert len(details) == 10 and details[0][0] == FIRST
    assert result["outside_failures"] == 12
    (tmp_path / "conftest.py").write_text("""
import pytest
from xml.etree import ElementTree as ET

@pytest.hookimpl(wrapper=True)
def pytest_sessionfinish(session):
    yield
    path = session.config.option.xmlpath
    tree = ET.parse(path)
    tree.getroot()[0].set("failures", "0")
    tree.write(path)
""")
    details = []
    result = run_pytest(tmp_path, [FIRST], diagnostics=details)
    assert result["cases"][FIRST] == "invalid"
    assert not details and result.get("outside_failures") is None


def test_interrupted_collection_suggests_safe_diagnosis(tmp_path):
    (tmp_path / "test_sample.py").write_text("def test_first(): pass\n")
    (tmp_path / "test_other.py").write_text("raise ImportError('private diagnostic')\n")
    details = []
    result = run_pytest(tmp_path, [FIRST], diagnostics=details)
    assert result["exit_code"] == 2 and result["cases"] == {FIRST: "invalid"}
    assert "--collect-only ." in result["reason"]
    assert not result["passed"] and not details and "private diagnostic" not in str(result)
