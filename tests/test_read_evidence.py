"""Require the selected test to read the selected file, even with an identical spare."""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys

import pytest

from buildsaga.evidence import run_pytest


WHEEL = "dist/说明 1.whl"
SPARE = "fixture/说明 1.whl"
TEST = "test_release.py::test_guide"
SOURCE = Path(__file__).resolve().parents[1]


@pytest.fixture
def project(tmp_path):
    for path in (WHEEL, SPARE):
        (tmp_path / path).parent.mkdir()
        (tmp_path / path).write_bytes(b"guide")
    return tmp_path


def write_tests(root, body):
    (root / "test_release.py").write_text(
        f"""import sys
from pathlib import Path
import pytest
sys.path.insert(0, {str(SOURCE)!r})
from buildsaga import read_artifact

TARGET = {WHEEL!r}
SPARE = {SPARE!r}
""" + body, encoding="utf-8",
    )


def verify(root, *nodes):
    return run_pytest(root, list(nodes), read_by={WHEEL: list(nodes)},
                      artifacts={WHEEL: sha256((root / WHEEL).read_bytes()).hexdigest()})


def test_decoy_or_another_case_cannot_satisfy_read(project):
    write_tests(project, """
def test_guide(request):
    assert read_artifact(request, SPARE) == b"guide"

def test_other(request):
    assert read_artifact(request, TARGET) == b"guide"
""")
    assert run_pytest(project, [TEST])["passed"]
    result = verify(project, TEST)
    assert not result["passed"] and result["exit_code"] == 0
    assert result["missing_reads"] == {WHEEL: [TEST]}
    assert result["cases"] == {TEST: "unverified"} and result["outside_failures"] == 0
    assert "读取" in result["reason"] and "fixture" not in str(result)


def test_changed_bytes_during_read_cannot_be_hidden(project):
    write_tests(project, """
def test_guide(request):
    original = read_artifact(request, TARGET)
    try:
        Path(TARGET).write_bytes(b"other")
        assert read_artifact(request, TARGET) == b"other"
    finally:
        Path(TARGET).write_bytes(original)
""")
    result = verify(project, TEST)
    assert not result["passed"] and result["exit_code"] == 0
    assert result["missing_reads"] == {WHEEL: [TEST]}
    assert (project / WHEEL).read_bytes() == b"guide"


def test_parametrized_multiple_reads_and_plain_pytest(project):
    write_tests(project, """
@pytest.mark.parametrize("index", [1, 2], ids=["a::1", "b 2"])
def test_guide(request, monkeypatch, tmp_path, index):
    monkeypatch.chdir(tmp_path)
    assert read_artifact(request, Path(TARGET)) == read_artifact(request, "./" + TARGET) == b"guide"
    if index == 1:
        assert read_artifact(request, SPARE) == b"guide"
""")
    first, second = TEST + "[a::1]", TEST + "[b 2]"
    result = verify(project, first, second)
    assert result["passed"] and not result.get("missing_reads")
    digest = sha256(b"guide").hexdigest()
    partial = run_pytest(project, [first, second], artifacts={WHEEL: digest, SPARE: digest},
                         read_by={WHEEL: [first, second], SPARE: [first, second]})
    assert not partial["passed"] and partial["missing_reads"] == {SPARE: [second]}
    assert partial["cases"] == {first: "passed", second: "unverified"}
    subprocess.run([sys.executable, "-m", "pytest", "-q"], cwd=project, check=True, timeout=30)


def test_read_gaps_keep_real_failures_and_skips(project):
    write_tests(project, """
def test_guide():
    assert Path(TARGET).read_bytes() == b"guide"

def test_bad():
    assert False

@pytest.mark.skip
def test_skipped():
    pass
""")
    failed, skipped = "test_release.py::test_bad", "test_release.py::test_skipped"
    result = verify(project, TEST, failed, skipped)
    assert result["exit_code"] == 1 and not result["passed"]
    assert result["cases"] == {TEST: "unverified", failed: "failed", skipped: "skipped"}
    assert result["missing_reads"] == {WHEEL: [TEST]}
    assert "跳过" in result["reason"] or "未通过" in result["reason"]


def test_rejected_reads_never_record_evidence(project):
    (project / "alias").symlink_to(project / "dist", target_is_directory=True)
    (project / "link").symlink_to(project / WHEEL)
    (project / "hard").hardlink_to(project / SPARE)
    write_tests(project, """
def test_guide(request):
    for path in ("alias/说明 1.whl", "link", "hard", "dist", ".git/config", "../outside"):
        with pytest.raises((ValueError, OSError)):
            read_artifact(request, path)
""")
    result = verify(project, TEST)
    assert result["exit_code"] == 0 and result["missing_reads"] == {WHEEL: [TEST]}
