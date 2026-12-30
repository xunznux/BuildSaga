"""Check the handoff that a reader reaches, without executing documentation."""

from io import BytesIO
import os
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile

from markdown_it import MarkdownIt
import pytest

from buildsaga import read_artifact
from buildsaga.__main__ import _skill_path


TITLE = "换工作树接续"
GUIDE = "references/delivery.md"
PREVIEW = "buildsaga --json -C target import-handoff < handoff.json"
APPLY = "buildsaga --json -C target import-handoff --apply < handoff.json"


def shell_blocks(markdown, title, level):
    """Only fenced examples in the named section count. Ignore comments and other sections."""
    blocks = MarkdownIt().parse(markdown)
    matches = [i for i, token in enumerate(blocks)
               if token.type == "heading_open"
               and blocks[i + 1].content == title]
    assert len(matches) == 1, f"Expected one heading for {title}"
    assert blocks[matches[0]].tag == f"h{level}"
    commands = []
    for block in blocks[matches[0] + 3:]:
        if block.type == "heading_open" and int(block.tag[1:]) <= level:
            break
        assert block.type != "code_block", "Unexpected indented code next to copyable commands"
        if block.type == "fence":
            assert block.info.strip() == "sh"
            commands.append(block.content.strip())
    return commands


def assert_handoff(entry, guide):
    # The link label is plain text. Check its exact target before opening that chapter.
    links = []
    for block in MarkdownIt().enable("table").parse(entry):
        if block.type == "inline":
            for token, label in zip(block.children, block.children[1:]):
                if token.type == "link_open" and label.content == TITLE:
                    path, _, fragment = token.attrGet("href").partition("#")
                    links.append((path, unquote(fragment)))
    assert links == [(GUIDE, TITLE)]
    assert shell_blocks(guide, TITLE, 2) == [PREVIEW, APPLY]


def test_handoff_instructions(request):
    """For release checks, pass the same relative wheel path here and to --read-by."""
    if "BUILDSAGA_TEST_WHEEL" in os.environ:
        data = read_artifact(request, os.environ["BUILDSAGA_TEST_WHEEL"])
        prefix = "buildsaga/skills/buildsaga/"
        with ZipFile(BytesIO(data)) as archive:
            entry = archive.read(prefix + "SKILL.md").decode()
            guide = archive.read(prefix + GUIDE).decode()
    else:
        skill = _skill_path()
        entry = skill.read_text(encoding="utf-8")
        guide = (skill.parent / GUIDE).read_text(encoding="utf-8")
    assert_handoff(entry, guide)


def test_usage_separates_preview():
    usage = (Path(__file__).resolve().parents[1] / "docs/usage.md").read_text(encoding="utf-8")
    for title in ("在新工作树接手", "Resume in a new checkout"):
        export, preview, apply = shell_blocks(usage, title, 3)
        assert export.startswith("buildsaga -C source export-handoff ") and "\n" not in export
        assert preview == "buildsaga -C target import-handoff < handoff.json"
        assert apply.splitlines() == [
            "buildsaga -C target import-handoff --apply < handoff.json",
            "buildsaga -C target progress",
        ]


def test_handoff_controls():
    entry = f"[{TITLE}]({GUIDE}#{TITLE})"
    preview = f"```sh\n{PREVIEW}\n```\n"
    apply = f"```sh\n{APPLY}\n```\n"
    heading = f"## {TITLE}\n\n"
    guide = heading + preview + apply
    assert_handoff(entry, guide + "\n## 计划\n\n" + apply)
    with pytest.raises(AssertionError):
        assert_handoff(entry.replace(f"#{TITLE}", "#计划"), guide + "\n## 计划\n")
    with pytest.raises(AssertionError):
        assert_handoff(entry.replace("#", "%23"), guide)
    with pytest.raises(AssertionError):
        assert_handoff(entry, f"### {TITLE}\n\n" + guide)
    for body in (f"    {APPLY}\n\n" + preview + apply, apply + apply, apply + preview, f"<!--\n{preview}{apply}-->\n",
                 preview + "\n## 计划\n" + apply, preview.replace(PREVIEW, PREVIEW + "\n" + APPLY) + apply):
        with pytest.raises(AssertionError):
            assert_handoff(entry, heading + body)
