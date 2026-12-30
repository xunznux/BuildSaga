"""Run an explicitly requested, trusted pytest suite and check fresh JUnit evidence.

The subprocess isolates the interpreter, not the filesystem. As with pytest itself,
tests and project hooks execute with the invoking user's permissions.
"""

from collections import Counter
from hashlib import sha256
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from xml.etree import ElementTree as ET


_NODE_ID = "buildsaga.nodeid"
_MAX_REPORT = 16 * 1024 * 1024
_OUTCOMES = {"failure": "failed", "error": "error", "skipped": "skipped"}


def validate_filename(filename: str) -> None:
    if (
        not filename.isprintable()
        or not filename.endswith(".py")
        or ":" in filename
        or "[" in filename
        or "\\" in filename
        or any(part in ("", ".", "..") for part in filename.split("/"))
    ):
        raise ValueError("请使用从 Git 根目录起算的相对 Python 测试文件路径")


def validate_nodeid(nodeid: str) -> None:
    """Require a relative Python test path and an exact function or method ID."""
    if not isinstance(nodeid, str) or not nodeid.isprintable():
        raise ValueError("测试标识必须是可打印的文本")
    address, bracket, params = nodeid.partition("[")
    filename, *names = address.split("::")
    validate_filename(filename)
    if (
        not names or not all(name.isidentifier() for name in names)
        or (bracket and not params.endswith("]"))
    ):
        raise ValueError("请提供完整的 pytest 标识，例如 tests/test_bill.py::test_retry")


class _Labels:
    """JUnit flattens directories and classes into a lossy dotted classname."""

    def __init__(self):
        self.collected = []

    def pytest_collection_finish(self, session):
        for item in session.items:
            if session.config.option.collectonly:
                self.collected.append(item.nodeid)
            else:
                item.user_properties.append((_NODE_ID, item.nodeid))


def _test_id(case: ET.Element) -> str:
    labels = case.findall(f"./properties/property[@name='{_NODE_ID}']")
    if len(labels) != 1 or not labels[0].get("value"):
        raise ValueError("missing test identity")
    nodeid = labels[0].attrib["value"]
    # Keep "::" within parametrization IDs intact.
    address, bracket, params = nodeid.partition("[")
    filename, *names = address.split("::")
    module = filename.removesuffix(".py").replace("/", ".")
    if (
        not names
        or case.get("classname") != ".".join([module, *names[:-1]])
        or case.get("name") != names[-1] + bracket + params
    ):
        raise ValueError("inconsistent test identity")
    return nodeid


def _parse_report(data: bytes, run: str, diagnostics=None, *, expected_reads=None):
    """Accept only the single-suite report emitted by this invocation."""
    if b"<!DOCTYPE" in data:
        raise ValueError("invalid report")
    root = ET.fromstring(data.decode("utf-8"))
    if root.tag != "testsuites" or len(root) != 1 or root[0].tag != "testsuite":
        raise ValueError("unexpected XML structure")
    suite = root[0]
    if suite.get("name") != run or any(
        child.tag not in ("properties", "testcase") for child in suite
    ):
        raise ValueError("wrong run or unexpected suite structure")
    observed = {}
    failures = []
    missing_reads = {}
    for case in suite.findall("testcase"):
        nodeid = _test_id(case)
        status = [
            child.tag for child in case
            if child.tag not in ("properties", "system-out", "system-err")
        ]
        if nodeid in observed or len(status) > 1 or (status and status[0] not in _OUTCOMES):
            raise ValueError("ambiguous testcase")
        observed[nodeid] = _OUTCOMES[status[0]] if status else "passed"
        if expected_reads and observed[nodeid] == "passed":
            for name, key, digest in expected_reads.get(nodeid, ()):
                # Repeated reads must agree, even if the original was restored.
                values = {prop.get("value") for prop in case.findall(f"./properties/property[@name='{key}']")}
                if values != {digest}:
                    missing_reads.setdefault(name, []).append(nodeid)
        if diagnostics is not None and observed[nodeid] in ("failed", "error") and len(failures) < 10:
            message = case.find(status[0]).get("message", "")
            failures.append((nodeid, message))
    counts = Counter(observed.values())
    totals = {
        "tests": len(observed), "errors": counts["error"],
        "failures": counts["failed"], "skipped": counts["skipped"],
    }
    if any(suite.get(key) != str(count) for key, count in totals.items()):
        raise ValueError("inconsistent testcase counts")
    # Release details only after the whole report has been validated. Never
    # include them in the persistent result, even on a failed check.
    if diagnostics is not None:
        diagnostics.extend(failures)
    return observed, missing_reads


def _invoke(root, scratch, options, timeout):
    """Collect and check under the same interpreter, discovery rules and cache policy."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    env["PYTEST_DISABLE_PLUGIN_AUTOLOAD"] = "1"
    # -B alone can still read stale timestamp-based .pyc files.
    command = [
        sys.executable, "-IB", "-X", f"pycache_prefix={scratch / 'pycache'}",
        str(Path(__file__).resolve()), *options,
        "--rootdir=.", "--confcutdir=.", "-o", "addopts=",
        "-o", f"cache_dir={scratch / 'pytest-cache'}", "-o", "junit_family=xunit2",
        "-o", "xfail_strict=true", "-q", ".",
    ]
    return subprocess.run(
        command, cwd=root, env=env, timeout=timeout, stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ).returncode


def collect_ids(root: Path, files: list[str]) -> list[str]:
    """Resolve a fixed set of exact IDs. Collection is never a test verdict."""
    try:
        version("pytest")
        with TemporaryDirectory(prefix="buildsaga-") as directory:
            scratch = Path(directory)
            report = scratch / "items.json"
            code = _invoke(root, scratch, ["--buildsaga-items", str(report), "--collect-only"], 120)
            if code == 5:
                raise ValueError("pytest 未收集到用例，请核对文件名、测试环境与收集规则")
            if code or report.is_symlink() or not report.is_file():
                raise ValueError("pytest 收集失败，请在可信环境用 python -m pytest --collect-only . 检查导入和配置")
            with report.open("rb") as stream:
                data = stream.read(_MAX_REPORT + 1)
    except PackageNotFoundError:
        raise ValueError("当前 Python 环境缺少 pytest，请切换到项目测试环境") from None
    except subprocess.TimeoutExpired:
        raise ValueError("pytest 收集超时（120 秒），请先核对进程和现场") from None
    except OSError:
        raise ValueError("无法运行 pytest 或读取收集结果") from None
    if len(data) > _MAX_REPORT:
        raise ValueError("pytest 收集结果超过 16 MiB，请用 --require 指定用例")
    try:
        items = json.loads(data)
    except (ValueError, RecursionError):
        raise ValueError("pytest 收集结果无效") from None
    if not isinstance(items, list) or not all(isinstance(item, str) for item in items):
        raise ValueError("pytest 收集结果无效")
    wanted = set(files)
    selected = [item for item in items if item.partition("::")[0] in wanted]
    if {item.partition("::")[0] for item in selected} != wanted:
        raise ValueError("有指定文件未收集到用例，请核对路径、跳过条件和收集规则")
    return selected


def run_pytest(root: Path, required: list[str], diagnostics=None, *, timeout: int = 120,
               read_by=None, artifacts=None) -> dict:
    """Run the whole project. Only persist the verdict, IDs and report digest."""
    result = {
        "passed": False, "exit_code": None, "timeout": timeout,
        "cases": dict.fromkeys(required, "invalid"),
        "report_sha256": None,
    }
    if not required or len(required) != len(result["cases"]):
        return dict(result, reason="请提供至少一项必测用例并移除重复标识")
    expected_reads = {}
    if read_by:
        # The isolated child runs this file as a script. Only the parent needs
        # the package helper and the selected delivery scope.
        from .artifacts import read_key

        for name, nodes in read_by.items():
            if not nodes or not set(nodes).issubset(required) or not artifacts or not artifacts.get(name):
                return dict(result, reason="交付文件读取要求缺少对应的文件摘要或必测用例")
            for node in nodes:
                expected_reads.setdefault(node, []).append((name, read_key(name), artifacts[name]))
    try:
        root = root.resolve(strict=True)
        for nodeid in required:
            validate_nodeid(nodeid)
            path = root / nodeid.partition("::")[0]
            if not path.resolve().is_relative_to(root):
                return dict(result, reason="必测用例必须位于当前项目内")
        result["pytest_version"] = version("pytest")
    except PackageNotFoundError:
        return dict(result, reason="当前 Python 环境缺少 pytest，请安装后重试")
    except (ValueError, OSError, RuntimeError):
        return dict(result, reason="请检查项目根目录和必测用例的相对路径")

    run = uuid4().hex
    try:
        with TemporaryDirectory(prefix="buildsaga-") as directory:
            scratch = Path(directory)
            report = scratch / "junit.xml"
            options = ["-o", f"junit_suite_name={run}", f"--junitxml={report}"]
            exit_code = _invoke(root, scratch, options, timeout)
            result["exit_code"] = exit_code
            if report.is_symlink() or not report.is_file():
                return dict(result, reason="本次未生成 JUnit 报告，请检查 pytest 环境和配置")
            with report.open("rb") as stream:
                data = stream.read(_MAX_REPORT + 1)
    except subprocess.TimeoutExpired:
        return dict(result, reason=f"pytest 执行超时（{timeout} 秒），请检查耗时用例与现场，再决定是否调整 --timeout")
    except OSError:
        return dict(result, reason="无法运行 pytest 或读取报告，请检查环境与权限")

    if len(data) > _MAX_REPORT:
        return dict(result, reason="JUnit 报告超过 16 MiB，请精简报告内容")
    result["report_sha256"] = sha256(data).hexdigest()
    try:
        observed, missing = _parse_report(data, run, diagnostics, expected_reads=expected_reads)
    except (ET.ParseError, ValueError):
        if result["exit_code"] == 2:
            return dict(result, reason="pytest 中断且报告无效，请先核对现场。"
                        "在可信项目中用 python -m pytest --collect-only . 排查收集与导入错误")
        return dict(result, reason="报告损坏、过期或用例记录冲突，请核对本次测试并重新运行")

    result["cases"] = {name: observed.get(name, "missing") for name in required}
    if read_by:
        result["missing_reads"] = missing
        for nodes in missing.values():
            for node in nodes:
                result["cases"][node] = "unverified"
    result["outside_failures"] = sum(
        state in ("failed", "error") for name, state in observed.items()
        if name not in result["cases"]
    )
    if "missing" in result["cases"].values():
        return dict(result, reason="必测用例未出现在报告中，请核对标识与收集条件")
    if "skipped" in result["cases"].values():
        return dict(result, reason="必测用例被跳过，请检查跳过条件并重跑")
    if exit_code != 0 or any(state in ("failed", "error") for state in observed.values()):
        return dict(result, reason="测试套件未通过，请检查失败用例或运行环境")
    if missing:
        return dict(result, reason="必测用例缺少与交付路径及运行前内容一致的读取证据，请核对 read_artifact")
    return dict(result, passed=True, reason="本次测试套件成功，所有必测用例均已执行并通过")


if __name__ == "__main__":
    import pytest

    # Import pytest from the interpreter environment before enabling local imports.
    sys.path.insert(0, os.getcwd())
    args = sys.argv[1:]
    output = None
    if args[:1] == ["--buildsaga-items"]:
        output = Path(args[1])
        args = args[2:]
    labels = _Labels()
    status = pytest.main(args, plugins=[labels])
    if output and not status:
        with output.open("x", encoding="utf-8") as stream:
            json.dump(labels.collected, stream)
    sys.exit(status)
