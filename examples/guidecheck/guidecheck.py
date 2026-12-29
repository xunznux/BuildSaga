"""Check the local file references in one Markdown guide inside a wheel."""

import argparse
import posixpath
import zipfile
from urllib.parse import unquote, urlsplit

from markdown_it import MarkdownIt


def local_paths(body: str):
    for block in MarkdownIt("commonmark").parse(body):
        for token in block.children or ():
            if token.type == "image":
                url = token.attrGet("src")
            elif token.type == "link_open":
                url = token.attrGet("href")
            else:
                continue
            link = urlsplit(url)
            if link.scheme or link.netloc or not link.path or link.path.startswith("/"):
                continue
            yield unquote(link.path)


def missing_files(wheel: str, guide: str):
    with zipfile.ZipFile(wheel) as archive:
        document = zipfile.Path(archive, guide)
        body = document.read_text(encoding="utf-8")
        directory = posixpath.dirname(guide)
        for relative in local_paths(body):
            # ZIP member names use '/' and do not resolve '..' on lookup.
            target = posixpath.normpath(posixpath.join(directory, relative))
            if target == ".." or target.startswith(("../", "/")):
                continue
            if not zipfile.Path(archive, target).is_file():
                yield target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel")
    parser.add_argument("guide", help="Markdown path inside the wheel")
    args = parser.parse_args()
    try:
        missing = sorted(set(missing_files(args.wheel, args.guide)))
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    for path in missing:
        print(f"{args.guide} -> {path}")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
