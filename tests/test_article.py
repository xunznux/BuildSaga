"""Optional local file checks have no effect on stage closure."""

import json
import struct
import zlib

import pytest

from buildsaga.__main__ import main
from buildsaga.review import check_article


ARTICLE = """# 为什么还要看原账单？

## 项目图解

账本只剩两笔，看不到缺失的第三笔。拿原单核对才知道少了哪一笔。

![从三笔变成两笔](assets/flow.svg)

[核对的实现](#技术讲解)

## 技术讲解

把输入中的 C 拿掉再跑，查重没有比较原始清单，所以两项检查仍然通过。

![输入有三项而输出只有两项](assets/data.png)

[回到原单核对](#项目图解)
"""
SVG = '<svg xmlns="http://www.w3.org/2000/svg"><text y="12">A B C</text></svg>'


def png():
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data)))

    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", 2, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\x00\x00\x00\xff"))
            + chunk(b"IEND", b""))


@pytest.fixture
def draft(tmp_path):
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets/data.png").write_bytes(png())
    (tmp_path / "assets/flow.svg").write_text(SVG)
    (tmp_path / "article.md").write_text(ARTICLE)
    return tmp_path


def test_optional_article_cli(tmp_path, capsys):
    args = ["--json", "-C", str(tmp_path), "article", "study.md"]
    assert main(args) == 1
    assert json.loads(capsys.readouterr().out)["gaps"]
    assert not list(tmp_path.iterdir())
    file = tmp_path / "study.md"
    file.write_text("# 一次回退\n\n根据复测，我们撤回了缓存。")
    assert main(args) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["article_digest"] and not report["gaps"]
    assert list(tmp_path.iterdir()) == [file]
    file.write_text("BUILDSAGA_PRIVATE_SAMPLE")
    assert main(args[1:]) == 1
    warning = capsys.readouterr().out
    assert "隐私" in warning and "BUILDSAGA_PRIVATE" not in warning


@pytest.mark.parametrize("name", ["article.md", "assets/flow.svg"])
def test_digest_tracks_draft_and_assets(draft, name):
    original = check_article(draft / "article.md")
    assert original["article_digest"] and not original["gaps"]
    file = draft / name
    file.write_text(file.read_text() + "\n")
    changed = check_article(draft / "article.md")
    assert changed["article_digest"] != original["article_digest"]


def test_code_sample_is_not_an_image(draft):
    path = draft / "article.md"
    path.write_text("正文\n```md\n![示例](missing.svg)\n```")
    assert not check_article(path)["gaps"]
    path.write_text("正文\n![示例](missing.svg)")
    assert check_article(path)["gaps"]


@pytest.mark.parametrize("old,new", [
    ("从三笔变成两笔", ""),
    ("assets/flow.svg", "../flow.svg"),
    ("assets/flow.svg", "https://example.org/flow.svg"),
    ("账本只剩两笔", "BUILDSAGA_PRIVATE_CANARY"),
    ("账本只剩两笔", "/Users/synthetic/example"),
    ("拿原单核对才知道少了哪一笔。", "<script>alert(1)</script>"),
])
def test_incomplete_or_unsafe_draft(tmp_path, draft, old, new):
    (draft / "article.md").write_text(ARTICLE.replace(old, new))
    result = check_article(draft / "article.md")
    assert result["gaps"] and not result["article_digest"]


@pytest.mark.parametrize("bad", [
    "", "<svg/>", "bad", SVG.replace("<text", '<text onclick="f()"'),
    SVG.replace("</svg>", "<script>alert(1)</script></svg>"),
    SVG.replace("</svg>", '<image href="file:///private/image" /></svg>'),
])
def test_invalid_svg(tmp_path, draft, bad):
    (draft / "assets/flow.svg").write_text(bad)
    assert not check_article(draft / "article.md")["article_digest"]


@pytest.mark.parametrize("bad", [b"", b"not a png", png()[:-4], png().replace(b"IDAT", b"XXXX")])
def test_invalid_png(tmp_path, draft, bad):
    (draft / "assets/data.png").write_bytes(bad)
    assert not check_article(draft / "article.md")["article_digest"]


def test_linked_paths_refused(tmp_path, draft):
    file = draft / "assets/flow.svg"
    file.rename(tmp_path / "outside")
    file.symlink_to(tmp_path / "outside")
    assert not check_article(draft / "article.md")["article_digest"]
