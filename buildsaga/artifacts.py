"""Opt-in evidence for one pytest item's actual input bytes."""

from hashlib import sha256
import os
from pathlib import Path

from .paths import artifact_name
from .workspace import _artifact_bytes


def read_key(name: str) -> str:
    # Ordinary pytest can also write the properties to its own JUnit report.
    return "buildsaga.read." + sha256(name.encode("utf-8")).hexdigest()


def read_artifact(request, path: str | Path) -> bytes:
    """Read a file relative to pytest's root and mark the bytes returned to this test.

    Pass pytest's built-in request fixture. The user property records a read,
    which does not tell us how the test uses the returned bytes.
    """
    name = artifact_name(os.fspath(path))
    data = _artifact_bytes(request.config.rootpath, Path(name))
    request.node.user_properties.append((read_key(name), sha256(data).hexdigest()))
    return data
