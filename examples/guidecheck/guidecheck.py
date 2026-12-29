"""Check the local file references in one Markdown guide inside a wheel."""

import argparse
import csv
import posixpath
import sys
import zipfile
import zlib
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
            path = unquote(link.path, errors="strict")
            if not path.isprintable():
                raise ValueError("Control character in link target")
            if posixpath.basename(path) not in ("", ".", ".."):
                yield path


def missing_files(wheel: str, guide: str):
    with zipfile.ZipFile(wheel) as archive:
        if not guide.isprintable() or guide.endswith("/"):
            raise ValueError("Expected a file path inside the wheel")
        try:
            body = archive.read(guide).decode("utf-8")
        except KeyError:
            raise ValueError(f"Guide not found in wheel: {guide}") from None
        directory = posixpath.dirname(guide)
        members = set(archive.namelist())
        for relative in local_paths(body):
            # ZIP member names use '/' and do not resolve '..' on lookup.
            target = posixpath.normpath(posixpath.join(directory, relative))
            if target == ".." or target.startswith(("../", "/")):
                continue
            if target not in members:
                yield target


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel")
    parser.add_argument("guide", help="Markdown path inside the wheel")
    parser.add_argument("--format", choices=("text", "csv"), default="text",
                        help="text is silent on success, csv always includes a header on a valid check")
    args = parser.parse_args()
    try:
        missing = sorted(set(missing_files(args.wheel, args.guide)))
    except (OSError, ValueError, RuntimeError, EOFError, zlib.error, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
    if args.format == "csv":
        sys.stdout.reconfigure(encoding="utf-8", newline="")
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(("guide", "missing"))
        writer.writerows((args.guide, path) for path in missing)
    else:
        for path in missing:
            print(f"{args.guide} -> {path}")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
