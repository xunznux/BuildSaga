"""Check a local stage review and its illustrated draft without rewriting either.

The on-disk protocol is documented in skills/buildsaga/references/review.md.
The reader signs off on meaning. This module checks structure and freshness.
"""

import hashlib
from pathlib import Path
import re
import stat
from xml.etree import ElementTree
import zlib


_PRIVATE = re.compile(
    rb"BUILDSAGA_(?:PRIVATE|SECRET)|/Users/|/home/|[A-Z]:[\\/]Users[\\/]|"
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:sk-|ghp_|github_pat_)[\w-]{16,}",
    re.I,
)
_IMAGE = re.compile(r"!\[([^\[\]\n]+)\]\(([\w./-]+)\)")
_PLACEHOLDER = re.compile(r"(?i)^(todo|tbd|fixme|待补充?|占位[图符]?|暂无|略|示意图|图片|图\s*\d*)[。.!！…]*$")


def review_dir(local: Path, stage: str, *, create: bool = False) -> Path:
    """Use the worktree's verified local directory, creating only missing folders."""
    if (not re.fullmatch(r"[\w-]+", stage) or local.parent.is_symlink()
            or local.is_symlink() or not local.is_dir()):
        raise ValueError("无效的阶段标识或本地目录")
    path = local
    for part in ("reviews", stage):
        path /= part
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise ValueError("阶段目录存在链接或文件冲突")
        if create:
            path.mkdir(mode=0o700, exist_ok=True)
    return path


def _read(base: Path, name: str) -> bytes:
    path = base
    if Path(name).is_absolute() or ".." in Path(name).parts:
        raise ValueError
    for part in Path(name).parts:
        path /= part
        if path.is_symlink():
            raise ValueError
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 16 * 1024**2:
        raise ValueError
    data = path.read_bytes()
    if not data or _PRIVATE.search(data):
        raise ValueError
    return data


def _check_svg(data: bytes) -> None:
    text = data.decode("utf-8")
    if re.search(r"<!DOCTYPE|<!ENTITY|<\?xml-stylesheet", text, re.I):
        raise ValueError
    root = ElementTree.fromstring(text)
    if root.tag != "{http://www.w3.org/2000/svg}svg":
        raise ValueError
    shapes = {"path", "rect", "line", "circle", "ellipse", "polyline", "polygon", "text"}
    allowed = shapes | {"svg", "g", "defs", "marker", "tspan", "style", "title", "desc", "clipPath"}
    visible = False
    for node in root.iter():
        kind = node.tag.removeprefix("{http://www.w3.org/2000/svg}")
        if kind not in allowed or any(
            key.lower().startswith("on") or key.endswith("href") for key in node.attrib
        ):
            raise ValueError
        # Keep local arrowheads, reject external CSS, URLs and escapes.
        style = " ".join(node.attrib.values()) + (node.text or "" if kind == "style" else "")
        if re.search(r"@|\\|/\*|url\s*\((?!#)", style, re.I):
            raise ValueError
        visible |= kind in shapes
    if not visible:
        raise ValueError


def _check_png(data: bytes) -> None:
    """Verify the container and chunk integrity. A reviewer still checks rendering."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"):
        raise ValueError
    offset = 8
    pixels = False
    while offset + 12 <= len(data):
        size = int.from_bytes(data[offset:offset + 4], "big")
        end = offset + 8 + size
        chunk = data[offset + 4:end]
        if end + 4 > len(data) or zlib.crc32(chunk) != int.from_bytes(data[end:end + 4], "big"):
            raise ValueError
        pixels |= chunk.startswith(b"IDAT") and size > 0
        offset = end + 4
        if chunk == b"IEND" and pixels and offset == len(data):
            return
    raise ValueError


def _sections(text: str) -> dict[str, str]:
    # Headings and images inside fenced code examples are not document structure.
    sections = {}
    current = ""
    fence = ""
    for line in text.splitlines():
        if fence:
            if line.strip().startswith(fence):
                fence = ""
        elif match := re.match(r" {0,3}(`{3,}|~{3,})", line):
            fence = match[1]
        elif line.startswith("## "):
            current = line[3:].strip()
            if current in sections:
                raise ValueError
            sections[current] = []
        elif current and line.strip():
            sections[current].append(line.strip())
    if fence:
        raise ValueError
    return {key: "\n".join(lines) for key, lines in sections.items()}


def _content(text: str) -> bool:
    text = text.strip()
    return bool(re.search(r"\w", text) and not _PLACEHOLDER.fullmatch(text))


def _article(base: Path, gaps: list[str]) -> str | None:
    data = _read(base, "article.md")
    text = data.decode("utf-8")
    if re.search(r"<(?:script|iframe|img|object|embed)\b|javascript:|file://", text, re.I):
        raise ValueError
    sections = _sections(text)
    digest = hashlib.sha256(hashlib.sha256(data).digest())
    for label, target in (("项目图解", "技术讲解"), ("技术讲解", "项目图解")):
        body = sections.get(label, "")
        prose = re.sub(r"!?\[[^\]\n]*\]\([^)]*\)|^#+ .*", "", body, flags=re.M)
        if not _content(prose):
            gaps.append(f"{label}缺少正文")
        if not re.search(r"(?<!!)\[[^\]\n]+\]\(#" + target + r"\)", body):
            gaps.append(f"{label}缺少指向{target}的链接")
        images = _IMAGE.findall(body)
        if not images or len(images) != body.count("!["):
            gaps.append(f"{label}需有本地配图和替代文本")
        for alt, name in images:
            try:
                if not _content(alt):
                    raise ValueError
                raw = _read(base, name)
                if name.lower().endswith(".svg"):
                    _check_svg(raw)
                elif name.lower().endswith(".png"):
                    _check_png(raw)
                else:
                    raise ValueError
                digest.update(hashlib.sha256(raw).digest())
            except (OSError, ValueError, ElementTree.ParseError):
                gaps.append(f"{label}配图或替代文本无效，检查相对路径、文件内容与隐私")
    return None if gaps else digest.hexdigest()


def check_review(local: Path, stage: str, *, evidence: str) -> dict:
    """Report gaps and a resumable action only for a complete, current review."""
    base = review_dir(local, stage)
    gaps = []
    try:
        article = _article(base, gaps)
    except (OSError, ValueError):
        article = None
        gaps.append("article.md 缺失、格式错误或疑含隐私")
    follow_up = ""
    digest = None
    try:
        data = _read(base, "review.md")
        sections = _sections(data.decode("utf-8"))
        for label in ("保留", "纠偏"):
            if not _content(sections.get(label, "")):
                gaps.append(f"复盘缺少{label}依据")
        run, _, observation = sections.get("证据", "").partition("\n")
        if not evidence or run != evidence or not _content(observation):
            gaps.append("证据首行应为本次运行标识，另起一行写观察结果")
        follow_up = sections.get("下一步", "")
        if not all(key in follow_up for key in ("负责人", "时机", "反例", "回退")):
            gaps.append("下一步需说明负责人、复验时机、反例和回退条件")
        signed, _, notes = sections.get("审读", "").partition("\n")
        verdict, _, findings = notes.partition("\n")
        if signed != article or verdict not in {"AI 通过", "人工 通过"} or not _content(findings):
            gaps.append("审读需对应当前图文指纹，记录试读者、结论和发现")
        if not gaps:
            digest = hashlib.sha256(data + article.encode()).hexdigest()
    except (OSError, ValueError):
        gaps.append("review.md 缺失、格式错误或疑含隐私")
    return {
        "path": f".buildsaga/local/reviews/{stage}",
        "complete": not gaps,
        "gaps": gaps,
        "follow_up": "" if gaps else follow_up,
        "article_digest": article,
        "digest": digest,
    }
