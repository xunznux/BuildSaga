import subprocess
import sys

from wheel.wheelfile import WheelFile

GUIDE = "kitdemo/docs/guide.md"
IMAGE = "kitdemo/docs/view.svg"
SETUP = "kitdemo/docs/setup.md"
BODY = """![Preview](view.svg)
[Setup](setup.md)

[Web](https://example.invalid/)
[Here](#start)
`[Not a link](absent.md)`
"""


def check(tmp_path, body, *files):
    wheel = tmp_path / "kitdemo-1.0-py3-none-any.whl"
    with WheelFile(str(wheel), "w") as archive:
        archive.writestr("kitdemo/__init__.py", "")
        archive.writestr(GUIDE, body)
        for name in files:
            archive.writestr(name, "<svg/>" if name.endswith(".svg") else "# Start")
        archive.writestr(
            "kitdemo-1.0.dist-info/METADATA",
            "Metadata-Version: 2.1\nName: kitdemo\nVersion: 1.0\n",
        )
        archive.writestr(
            "kitdemo-1.0.dist-info/WHEEL",
            "Wheel-Version: 1.0\nGenerator: tests\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
    before = wheel.read_bytes()
    result = subprocess.run(
        [sys.executable, "-m", "guidecheck", str(wheel), GUIDE],
        capture_output=True, text=True, timeout=10,
    )
    assert wheel.read_bytes() == before
    assert not result.stderr, result.stderr
    return result.returncode, sorted(result.stdout.splitlines())


def test_complete(tmp_path):
    assert check(tmp_path, BODY, IMAGE, SETUP) == (0, [])


def test_missing_and_restored(tmp_path):
    decoys = ("kitdemo/other/view.svg", "kitdemo/other/setup.md")
    assert check(tmp_path, BODY, *decoys, SETUP) == (1, [f"{GUIDE} -> {IMAGE}"])
    assert check(tmp_path, BODY, *decoys, IMAGE) == (1, [f"{GUIDE} -> {SETUP}"])
    assert check(tmp_path, BODY, *decoys) == (
        1, [f"{GUIDE} -> {SETUP}", f"{GUIDE} -> {IMAGE}"],
    )
    assert check(tmp_path, BODY, *decoys, IMAGE, SETUP) == (0, [])
    stale = BODY.replace("view.svg", "old.svg")
    assert check(tmp_path, stale, IMAGE, SETUP) == (
        1, [f"{GUIDE} -> kitdemo/docs/old.svg"],
    )


def test_parent_directory(tmp_path):
    body = "![Preview](../images/view.svg)\n[Setup](setup%20page.md#start)"
    page = "kitdemo/docs/setup page.md"
    assert check(tmp_path, body, page, "kitdemo/images/view.svg") == (0, [])
    assert check(tmp_path, body, page) == (1, [f"{GUIDE} -> kitdemo/images/view.svg"])


def test_relative_aliases_and_archive_boundary(tmp_path):
    body = """![Preview](./../images/view.svg)
[Same](../images/./view.svg?preview#full)
[Outside](../../../missing.md)
[Absolute](/missing.md)
"""
    image = "kitdemo/images/view.svg"
    assert check(tmp_path, body) == (1, [f"{GUIDE} -> {image}"])
    assert check(tmp_path, body, image) == (0, [])


def run(wheel, *extra):
    return subprocess.run(
        [sys.executable, "-m", "guidecheck", str(wheel), GUIDE, *extra],
        capture_output=True, timeout=10,
    )


def test_invalid_inputs(tmp_path):
    import struct
    import zipfile

    wheel = tmp_path / "kitdemo-1.0-py3-none-any.whl"

    def invalid():
        result = run(wheel)
        assert result.returncode == 2 and not result.stdout
        assert result.stderr and b"Traceback" not in result.stderr

    invalid()
    wheel.write_bytes(b"invalid")
    invalid()
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("kitdemo/other.md", "other")
    invalid()
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(GUIDE, b"\xff")
    invalid()
    with zipfile.ZipFile(wheel, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(GUIDE, BODY)
    data = bytearray(wheel.read_bytes())
    name, extra = struct.unpack_from("<HH", data, 26)
    data[30 + name + extra] |= 6  # Reserved first DEFLATE block type, ZIP directory still readable.
    wheel.write_bytes(data)
    invalid()
    assert check(tmp_path, BODY, IMAGE, SETUP) == (0, [])


def test_directory_references_are_out_of_scope(tmp_path):
    body = "[Docs](./) [Up](..) [Folder](images/) [File](setup.md)"
    assert check(tmp_path, body, SETUP) == (0, [])
    assert check(tmp_path, body) == (1, [f"{GUIDE} -> {SETUP}"])


def test_csv_export(tmp_path):
    wheel = tmp_path / "kitdemo-1.0-py3-none-any.whl"
    args = ("--format", "csv")
    header = b"guide,missing\n"
    assert check(tmp_path, BODY, IMAGE, SETUP) == (0, [])
    assert run(wheel).stdout == b""
    result = run(wheel, *args)
    assert (result.returncode, result.stdout, result.stderr) == (0, header, b"")
    check(tmp_path, "[A](z.md) [B](a,b.md) [C](z.md)")
    result = run(wheel, *args)
    expected = header + f'{GUIDE},"kitdemo/docs/a,b.md"\n{GUIDE},kitdemo/docs/z.md\n'.encode()
    assert (result.returncode, result.stdout, result.stderr) == (1, expected, b"")
    wheel.write_bytes(b"bad archive")
    result = run(wheel, *args)
    assert result.returncode == 2 and not result.stdout and result.stderr
