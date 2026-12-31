import hashlib

import pytest

from buildsaga.review import check_review, review_dir


STAGE = "t1-r1"
RUN = "0123456789abcdef" * 2
RETRO = """## 保留
保留查重，可以定位重复写入。
## 纠偏
把完整性检查补到验收条件里。
## 证据
{run}
缺 C 时只有新加的第三项检查会失败。
## 下一步
负责人是测试工程师，复验时机是下次导入。用重复入账作反例，若漏检则回退。
"""


def inspect_stage(local):
    return check_review(local, STAGE, evidence=RUN)


@pytest.fixture
def draft(tmp_path):
    base = review_dir(tmp_path, STAGE, create=True)
    (base / "review.md").write_text(RETRO.format(run=RUN))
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


@pytest.mark.parametrize("old,new", [
    ("复验时机", "时间"),
    ("保留查重，可以定位重复写入。", "TODO"),
    (RUN, ""),
    ("负责人", "BUILDSAGA_PRIVATE_CANARY"),
])
def test_review_requires_evidence_and_followup(tmp_path, draft, old, new):
    file = draft / "review.md"
    file.write_text(file.read_text().replace(old, new))
    result = inspect_stage(tmp_path)
    assert not result["complete"] and not result["follow_up"]


def test_linked_paths_refused(tmp_path, draft):
    file = draft / "review.md"
    file.rename(tmp_path / "outside")
    file.symlink_to(tmp_path / "outside")
    assert not inspect_stage(tmp_path)["complete"]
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
    assert not workflow.review(project, finish=True)["review"]["finished"]
    review = path / "review.md"
    text = RETRO.format(run=checked["run_id"]) + "## 写作素材\n待核对重试成本。\n"
    review.write_text(text)
    for _ in range(2):
        finished = workflow.review(project, finish=True)
        assert finished["review"]["finished"]
    assert "反例" in finished["followups"][0]["follow_up"]

    article = path / "article.md"
    article.write_text("人工修订\n![缺图](missing.svg)\n")
    assert workflow.resume(project)["review"]["finished"]
    review.write_text(text + "修订复盘\n")
    assert not workflow.resume(project)["review"]["finished"]
    with pytest.raises(ValueError, match="收尾"):
        workflow.make_plan(project, "新任务", required, "新目标")
    assert workflow.resume(project)["status"] == "passed"
    review.write_text(text)
    assert article.read_text().startswith("人工修订")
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
        (path / "review.md").write_text(RETRO.format(run=checked["run_id"]))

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
    original = retro.read_text()
    retro.write_text(original + "编辑中")
    workflow.handoff(root, "hybrid", reserve="index.html", until="交回页面")
    retro.write_text(original)
    with pytest.raises(ValueError, match="交还"):
        workflow.make_plan(root, "新任务", required, "通知")
    workflow.handoff(root, "auto", handback="人工交回")
    tests.write_text("def test_keep(): assert False\n")
    last = workflow.check(root)
    state = workflow.handoff(root, "auto", block="当前测试环境需重新配置")
    assert state["status"] == last["status"] == "failed"
    row = workflow.resume(root, progress=True)["timeline"][0]
    assert row["run_id"] == last["run_id"] and row["reviewed_run_id"] == first["run_id"]


def test_legacy_review_survives_article_edits(tmp_path, draft):
    # Through a11 a completed stage hashed review bytes plus the signed article digest.
    signed = "a" * 64
    retro = draft / "review.md"
    text = RETRO.format(run=RUN) + f"## 审读\n{signed}\nAI 通过\n双向复验。\n"
    retro.write_text(text)
    old = hashlib.sha256(text.encode() + signed.encode()).hexdigest()
    for change in (None, "人工改稿", "BUILDSAGA_PRIVATE_SAMPLE"):
        if change:
            (draft / "article.md").write_text(change)
        assert inspect_stage(tmp_path)["digest"] == old
    retro.write_text(text.replace("双向复验", "改写记录"))
    assert inspect_stage(tmp_path)["digest"] != old
