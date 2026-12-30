"""Validate repository-relative names before using them as delivery inputs."""

from pathlib import Path


def artifact_name(name: str) -> str:
    if not isinstance(name, str):
        raise ValueError("交付文件名必须是文本")
    path = Path(name)
    canonical = path.as_posix()
    if (name.removeprefix("./") != canonical or canonical.strip() != canonical
            or not canonical.isprintable() or not path.parts or path.is_absolute()
            or any(part.startswith(".") for part in path.parts)
            or "\\" in name or ":" in name):
        raise ValueError("交付文件请使用相对 Git 根目录的普通路径，排除隐藏路径和上级目录")
    return canonical
