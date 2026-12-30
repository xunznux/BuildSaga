"""Read a Git worktree and isolate BuildSaga's per-worktree state."""

from contextlib import ExitStack, contextmanager
import hashlib
import os
from pathlib import Path
import stat
import subprocess


_LOCAL = ".buildsaga/local"
_IGNORE = b"# BuildSaga private workspace\n*\n"


def _git(root: Path, *args: str, optional: bool = False) -> bytes:
    # A parent Git command (e.g. a hook) may point to another worktree/index.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    result = subprocess.run(
        ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", *args],
        cwd=root, env=env, capture_output=True,
    )
    if optional and result.returncode == 1:
        return b""
    if result.returncode:
        raise ValueError("无法读取 Git 工作区，请确认目录、仓库权限和 Git 状态")
    return result.stdout


def find_root(cwd: Path) -> Path:
    """Find the worktree containing cwd, including linked worktrees."""
    return Path(os.fsdecode(_git(cwd, "rev-parse", "--show-toplevel").removesuffix(b"\n")))


def _head(root: Path) -> str | None:
    return _git(root, "rev-parse", "--verify", "--quiet", "HEAD", optional=True).decode().strip() or None


def _private(name: str) -> bool:
    return name == _LOCAL or name.startswith(_LOCAL + "/")


def _check_entries(directory: Path, marker: Path) -> None:
    for path in directory.iterdir():
        info = path.lstat()
        if path.name == ".git" or (path.name == ".gitignore" and path != marker):
            raise ValueError("本地记录目录内存在额外的 Git 规则")
        if stat.S_ISDIR(info.st_mode):
            _check_entries(path, marker)
        elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("本地记录目录中存在链接或特殊文件")


def local_dir(root: Path, *, create: bool = False) -> Path | None:
    """Only opt in to a fresh, ignored store. Never adopt unmarked user files."""
    if root.resolve() != find_root(root):
        raise ValueError("请从 Git 工作区根目录定位本地记录")
    local = root / _LOCAL
    for path in (local.parent, local):
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError("本地记录路径存在链接或文件冲突")
    if not create and not local.exists():
        return None

    tracked = _git(root, "ls-files", "-z", "--", ".buildsaga")
    if head := _head(root):
        tracked += _git(root, "ls-tree", "-rz", "--name-only", head, "--", ".buildsaga")
    if any(p == ".buildsaga" or _private(p) for p in os.fsdecode(tracked).split("\0")):
        raise ValueError("本地记录路径已受 Git 跟踪，停止写入")
    if os.path.lexists(local.parent / ".git"):
        raise ValueError("本地记录路径位于嵌套仓库中")

    marker = local / ".gitignore"
    if not local.exists():
        local.parent.mkdir(mode=0o700, exist_ok=True)
        local.mkdir(mode=0o700)
        with marker.open("xb") as f:
            f.write(_IGNORE)
    if marker.is_symlink() or not marker.is_file() or marker.stat().st_size != len(_IGNORE):
        raise ValueError("本地记录目录已存在或忽略规则冲突，已保留原文件")
    _check_entries(local, marker)
    if marker.read_bytes() != _IGNORE:
        raise ValueError("本地记录目录已存在或忽略规则冲突，已保留原文件")
    probes = [
        f"{_LOCAL}/{p}" for p in (".gitignore", "state.sqlite", "state.sqlite-wal", "drafts/post.md")
    ]
    ignored = _git(root, "check-ignore", "--", *probes, optional=True)
    if ignored.decode().splitlines() != probes:
        raise ValueError("无法确认本地记录被 Git 忽略，停止写入")
    return local


@contextmanager
def _artifact_stream(root: Path, relative: Path, expected):
    """Open the file we inspected. Never follow a swapped link on POSIX."""
    with ExitStack() as stack:
        if os.open in os.supports_dir_fd and hasattr(os, "O_NOFOLLOW"):
            directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            stack.callback(os.close, directory)
            for part in relative.parts[:-1]:
                flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
                directory = os.open(part, flags, dir_fd=directory)
                stack.callback(os.close, directory)
            fd = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            stream = stack.enter_context(os.fdopen(fd, "rb"))
        else:
            stream = stack.enter_context((root / relative).open("rb"))
        info = os.fstat(stream.fileno())
        if not os.path.samestat(expected, info) or not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise OSError("交付文件在读取前已被替换或不是独立普通文件")
        yield stream, info


def _artifact(root: Path, relative: Path, expected) -> str:
    with _artifact_stream(root, relative, expected) as (stream, info):
        return f"{info.st_mode:o}:" + hashlib.file_digest(stream, "sha256").hexdigest()


def _artifact_bytes(root: Path, relative: Path) -> bytes:
    """Read one validated relative path using the same safeguards as snapshot."""
    path = root
    for part in relative.parts[:-1]:
        path /= part
        if path.is_symlink():
            raise ValueError("交付路径中不能使用链接")
    info = (path / relative.name).lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("交付文件必须为独立普通文件")
    with _artifact_stream(root, relative, info) as (stream, _):
        return stream.read()


def _worktree(root: Path, name: str, *, artifact=False) -> str | None:
    """Hash a regular file or the link itself, never the link target."""
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError("工作区路径越界")
    path = root
    for part in relative.parts[:-1]:
        path /= part
        if path.is_symlink():
            return None
    path /= relative.name
    try:
        info = path.lstat()
        mode = info.st_mode
    except (FileNotFoundError, NotADirectoryError):
        return None
    if artifact:
        if not stat.S_ISREG(mode) or info.st_nlink != 1:
            return None
        return _artifact(root, relative, info)
    if stat.S_ISDIR(mode):
        return None  # a tracked file replaced by a directory
    if stat.S_ISLNK(mode):
        return "link:" + hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()
    if not stat.S_ISREG(mode):
        raise ValueError("工作区含无法核验的特殊文件")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return f"{mode:o}:{digest}"


def snapshot(root: Path, *, include=(), artifacts=()) -> dict:
    """Capture index identities independently of current file contents."""
    if root.resolve() != find_root(root):
        raise ValueError("快照需要 Git 工作区根目录")
    head = _head(root)
    ref = _git(root, "symbolic-ref", "--quiet", "--short", "HEAD", optional=True)
    index = {}
    # -t distinguishes new paths from stage records even for names with tabs.
    listing = _git(root, "ls-files", "-z", "-t", "--stage", "--others", "--exclude-standard")
    for entry in os.fsdecode(listing).split("\0"):
        if not entry:
            continue
        tag, _, record = entry.partition(" ")
        if tag == "?":
            identity, path = None, record
            if path.endswith("/"):
                raise ValueError("存在未跟踪的嵌套仓库，无法可靠核验")
        else:
            identity, path = record.split("\t", 1)
            if tag not in ("H", "S") or identity.startswith("160000 ") or not identity.endswith(" 0"):
                raise ValueError("存在子模块或未解决的合并冲突，无法可靠核验")
        if not _private(path):
            index[path] = identity
    # Explicitly required tests can live under ignored paths. A missing file
    # must also be represented, so creating it invalidates previous evidence.
    for name in (*include, *artifacts):
        index.setdefault(name, None)
    files = {}
    for path in sorted(index):
        try:
            value = _worktree(root, path, artifact=path in artifacts)
        except OSError:
            if path not in artifacts:
                raise
            # Loss of access after starting a run invalidates its evidence.
            value = None
        files[path] = {"index": index[path], "worktree": value}
    return {"head": head, "branch": os.fsdecode(ref).strip() or None, "files": files}


def changes(before: dict, after: dict) -> list[str]:
    """Return commit and branch markers followed by changed relative paths."""
    result = []
    if before["head"] != after["head"]:
        result.append("<HEAD>")
    if before["branch"] != after["branch"]:
        result.append("<branch>")
    old, new = before["files"], after["files"]
    result.extend(name for name in sorted(old.keys() | new.keys()) if old.get(name) != new.get(name))
    return result


def clean_head(root: Path) -> str:
    """Limit a portable plan to committed work without staging or resetting edits."""
    head = _head(root)
    if not head or _git(root, "status", "--porcelain=v1", "-z", "--untracked-files=normal"):
        raise ValueError("交接单需要有提交且无未提交改动的工作树。请保留人工修改，核对 Git 状态")
    # Git status can silently omit local edits to assume-unchanged or sparse paths.
    if any(entry and not entry.startswith(b"H ") for entry in _git(root, "ls-files", "-v", "-z").split(b"\0")):
        raise ValueError("索引可能隐藏本地改动，请用 git ls-files -v 核对后再交接")
    return head
