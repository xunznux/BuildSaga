import struct
import zlib

import pytest

from buildsaga.review import check_review, review_dir


STAGE = "t1-r1"
RUN = "0123456789abcdef" * 2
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
RETRO = """## 保留
保留查重，可以定位重复写入。
## 纠偏
把完整性检查补到验收条件里。
## 证据
{run}
缺 C 时只有新加的第三项检查会失败。
## 下一步
负责人是测试工程师，复验时机是下次导入。用重复入账作反例，若漏检则回退。
## 审读
{digest}
AI 通过
图解交代了核对原单的代价，技术部分核对了编号，没有验证金额。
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


def inspect_stage(local):
    return check_review(local, STAGE, evidence=RUN)


@pytest.fixture
def draft(tmp_path):
    base = review_dir(tmp_path, STAGE, create=True)
    (base / "assets").mkdir()
    (base / "assets/data.png").write_bytes(png())
    (base / "assets/flow.svg").write_text(SVG)
    (base / "article.md").write_text(ARTICLE)
    first = inspect_stage(tmp_path)
    assert first["article_digest"] and not first["complete"]
    (base / "review.md").write_text(RETRO.format(run=RUN, digest=first["article_digest"]))
    return base


def test_missing_stage_read_only_and_no_overwrite(tmp_path):
    assert not inspect_stage(tmp_path)["complete"]
    assert not list(tmp_path.iterdir())
    base = review_dir(tmp_path, STAGE, create=True)
    assert list(base.iterdir()) == []
    (base / "article.md").write_text("人工整理的原稿")
    for _ in range(2):
        review_dir(tmp_path, STAGE, create=True)
        assert not inspect_stage(tmp_path)["complete"]
    assert (base / "article.md").read_text() == "人工整理的原稿"


def test_check_is_repeatable_and_bound_to_run(tmp_path, draft):
    result = inspect_stage(tmp_path)
    assert result["complete"] and not result["gaps"]
    assert result["path"] == ".buildsaga/local/reviews/t1-r1"
    assert "重复入账" in result["follow_up"]
    assert result == inspect_stage(tmp_path)
    stale = check_review(tmp_path, STAGE, evidence="new")
    assert not stale["complete"] and not stale["follow_up"]
    retro = draft / "review.md"
    retro.write_text(retro.read_text().replace("查重", "重复检查"))
    assert inspect_stage(tmp_path)["digest"] != result["digest"]


@pytest.mark.parametrize("name", ["article.md", "assets/flow.svg"])
def test_changed_article_requires_fresh_review(tmp_path, draft, name):
    original = inspect_stage(tmp_path)
    file = draft / name
    file.write_text(file.read_text() + "\n")
    result = inspect_stage(tmp_path)
    assert result["article_digest"] != original["article_digest"]
    assert not result["complete"] and any("审读" in gap for gap in result["gaps"])


@pytest.mark.parametrize("old,new", [
    ("## 技术讲解", "### 技术讲解"),
    ("## 项目图解", "```md\n## 项目图解\n```"),
    ("#技术讲解)", "#项目图解)"),
    ("从三笔变成两笔", ""),
    ("assets/flow.svg", "../flow.svg"),
    ("assets/flow.svg", "https://example.org/flow.svg"),
    ("账本只剩两笔", "BUILDSAGA_PRIVATE_CANARY"),
    ("账本只剩两笔", "/Users/synthetic/example"),
    ("拿原单核对才知道少了哪一笔。", "<script>alert(1)</script>"),
])
def test_incomplete_or_unsafe_draft(tmp_path, draft, old, new):
    (draft / "article.md").write_text(ARTICLE.replace(old, new))
    result = inspect_stage(tmp_path)
    assert not result["complete"] and not result["article_digest"]


@pytest.mark.parametrize("bad", [
    "", "<svg/>", "bad", SVG.replace("<text", '<text onclick="f()"'),
    SVG.replace("</svg>", "<script>alert(1)</script></svg>"),
    SVG.replace("</svg>", '<image href="file:///private/image" /></svg>'),
])
def test_invalid_svg(tmp_path, draft, bad):
    (draft / "assets/flow.svg").write_text(bad)
    assert not inspect_stage(tmp_path)["article_digest"]


@pytest.mark.parametrize("bad", [b"", b"not a png", png()[:-4], png().replace(b"IDAT", b"XXXX")])
def test_invalid_png(tmp_path, draft, bad):
    (draft / "assets/data.png").write_bytes(bad)
    assert not inspect_stage(tmp_path)["article_digest"]


@pytest.mark.parametrize("old,new", [
    ("AI 通过", "AI 未通过"),
    ("复验时机", "时间"),
    ("保留查重，可以定位重复写入。", "TODO"),
    (RUN, ""),
    ("负责人", "BUILDSAGA_PRIVATE_CANARY"),
])
def test_review_requires_evidence_followup_and_explicit_readthrough(tmp_path, draft, old, new):
    file = draft / "review.md"
    file.write_text(file.read_text().replace(old, new))
    result = inspect_stage(tmp_path)
    assert not result["complete"] and not result["follow_up"]


def test_linked_paths_refused(tmp_path, draft):
    file = draft / "assets/flow.svg"
    file.rename(tmp_path / "outside")
    file.symlink_to(tmp_path / "outside")
    assert not inspect_stage(tmp_path)["article_digest"]
    with pytest.raises(ValueError):
        review_dir(tmp_path, "../outside", create=True)
    (tmp_path / "reviews/other").symlink_to(draft)
    with pytest.raises(ValueError):
        review_dir(tmp_path, "other", create=True)


def test_review_survives_new_sessions_and_rechecks_edits(tmp_path):
    import subprocess
    from buildsaga import closing, store, workflow

    project = tmp_path.resolve()
    subprocess.run(["git", "init", "-q"], check=True, cwd=project)
    tests = project / "test_app.py"
    tests.write_text("def test_keep(): assert True\n")
    required = ["test_app.py::test_keep"]
    workflow.make_plan(project, "核对账单", required, "原需求")
    checked = workflow.check(project)
    initial = workflow.review(project)
    assert not initial["review"]["complete"]
    path = project / initial["review"]["path"]
    (path / "assets").mkdir()
    (path / "assets/flow.svg").write_text(SVG)
    (path / "assets/data.png").write_bytes(png())
    article = path / "article.md"
    article.write_text(ARTICLE, encoding="utf-8")
    digest = workflow.review(project)["review"]["article_digest"]
    assert digest
    assert not workflow.review(project, finish=True)["review"]["finished"]
    assert article.read_text(encoding="utf-8") == ARTICLE

    review = path / "review.md"
    review.write_text(RETRO.format(run=checked["run_id"], digest=digest), encoding="utf-8")
    for _ in range(2):
        finished = workflow.review(project, finish=True)
        assert finished["review"]["finished"]
    assert "反例" in finished["followups"][0]["follow_up"]

    article.write_text(ARTICLE + "人工修订\n", encoding="utf-8")
    assert not workflow.resume(project)["review"]["finished"]
    with pytest.raises(ValueError, match="收尾"):
        workflow.make_plan(project, "新任务", required, "新目标")
    assert workflow.resume(project)["status"] == "passed"
    assert article.read_text(encoding="utf-8").endswith("人工修订\n")
    # Restoring exactly the reviewed content restores the sign-off.
    article.write_text(ARTICLE, encoding="utf-8")
    new = workflow.make_plan(project, "检查重复写入", required, "上次复盘")
    assert new["stage"] == "t2-r1" and new["followups"] == finished["followups"]
    for _ in range(2):
        closing.revisit(project, STAGE, "deferred", "没有新样本")
    assert workflow.resume(project)["followups"][0]["outcome"] == "deferred"
    closing.revisit(project, STAGE, "kept", "重复输入被成功识别")
    assert workflow.resume(project)["followups"] == []
    with store.database(project) as db:
        records = store.history(db)
        assert len(records["followups"]) == 2
        assert len(records["reviews"]) == 1
    assert not subprocess.check_output(["git", "ls-files", "--others", "--exclude-standard",
                                        "--", ".buildsaga"], cwd=project)


def test_cannot_finish_with_outdated_evidence(tmp_path):
    import subprocess
    from buildsaga import workflow

    project = tmp_path.resolve()
    subprocess.run(["git", "init", "-q"], check=True, cwd=project)
    test = project / "test_app.py"
    test.write_text("def test_ok(): pass\n")
    workflow.make_plan(project, "核对账单", ["test_app.py::test_ok"], "原需求")
    workflow.check(project)
    test.write_text("def test_ok(): assert False\n")
    with pytest.raises(ValueError, match="工程检查"):
        workflow.review(project, finish=True)
    assert not workflow.resume(project)["review"]["finished"]


def test_old_followups_need_a_decision_in_each_new_task(tmp_path):
    """A deferral belongs to this task, not every future one."""
    import subprocess
    from buildsaga import closing, store, workflow

    project = tmp_path.resolve()
    subprocess.run(["git", "init", "-q"], check=True, cwd=project)
    item = "test_app.py::test_check"
    (project / "test_app.py").write_text("def test_check(): pass\n")

    def prepare(goal):
        workflow.make_plan(project, goal, [item], "交付")
        checked = workflow.check(project)
        path = project / workflow.review(project)["review"]["path"]
        (path / "assets").mkdir()
        (path / "assets/flow.svg").write_text(SVG)
        (path / "assets/data.png").write_bytes(png())
        (path / "article.md").write_text(ARTICLE)
        digest = workflow.review(project)["review"]["article_digest"]
        (path / "review.md").write_text(RETRO.format(run=checked["run_id"], digest=digest))

    prepare("初始")
    assert workflow.review(project, finish=True)["review"]["finished"]
    prepare("第二轮")
    state = workflow.review(project, finish=True)
    assert state["status"] == "passed" and not state["review"]["finished"]
    assert any("revisit t1-r1" in gap for gap in state["review"]["gaps"])
    for _ in range(2):
        closing.revisit(project, STAGE, "deferred", "上游尚无重试样本")
    assert workflow.review(project, finish=True)["review"]["finished"]
    prepare("第三轮")
    closing.revisit(project, "t2-r1", "reverted", "对照样本中漏掉原有记录")
    assert not workflow.review(project, finish=True)["review"]["finished"]
    closing.revisit(project, STAGE, "deferred", "上游尚无重试样本")
    assert workflow.review(project, finish=True)["review"]["finished"]
    with store.database(project) as db:
        assert len(store.history(db)["followups"]) == 3


def test_handoff_after_reopening_does_not_lose_previous_review(tmp_path, draft):
    import shutil
    import subprocess
    from buildsaga import workflow

    root = (tmp_path / "repo").resolve()
    root.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=root, check=True)
    tests = root / "test_app.py"
    tests.write_text("def test_keep(): pass\n")
    required = ["test_app.py::test_keep"]
    workflow.make_plan(root, "初始", required, "设计")
    first = workflow.check(root)
    base = root / first["review"]["path"]
    shutil.copytree(draft, base)
    retro = base / "review.md"
    retro.write_text(retro.read_text().replace(RUN, first["run_id"]))
    assert workflow.review(root, finish=True)["review"]["finished"]
    article = base / "article.md"
    original = article.read_text()
    article.write_text(original + "编辑中")
    workflow.handoff(root, "hybrid", reserve="index.html", until="交回页面")
    article.write_text(original)
    with pytest.raises(ValueError, match="交还"):
        workflow.make_plan(root, "新任务", required, "通知")
    workflow.handoff(root, "auto", handback="人工交回")
    tests.write_text("def test_keep(): assert False\n")
    last = workflow.check(root)
    state = workflow.handoff(root, "auto", block="当前测试环境需重新配置")
    assert state["status"] == last["status"] == "failed"
    row = workflow.resume(root, progress=True)["timeline"][0]
    assert row["run_id"] == last["run_id"] and row["reviewed_run_id"] == first["run_id"]
