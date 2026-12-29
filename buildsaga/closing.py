"""Link the Skill's reader review to one test attempt and retrieve follow-ups."""

from . import store
from .review import check_review, review_dir
from .workspace import local_dir


def inspect_review(root, db, stage, run_id, *, create=False):
    local = local_dir(root)
    if create:
        review_dir(local, stage, create=True)
    report = check_review(local, stage, evidence=run_id or "")
    record = db.execute("SELECT * FROM reviews WHERE stage=?", (stage,)).fetchone()
    report["finished"] = bool(
        record and record["run_id"] == run_id and record["digest"] == report["digest"]
    )
    if record and not report["finished"]:
        report["gaps"].append("上次收尾后运行或材料有变，需重新审读并确认")
    if not report["finished"]:
        # A deferral must be reconsidered in the next task. Revising the
        # current task does not invalidate an already recorded explanation.
        since = _task_start(db, stage)
        for item in pending(db):
            if item["stage"] == stage:
                continue
            if not db.execute(
                "SELECT 1 FROM followups WHERE stage=? AND checked>=?",
                (item["stage"], since),
            ).fetchone():
                report["complete"] = False
                report["gaps"].append(f"请用 revisit {item['stage']} 记录复验结果或延期原因")
    return report


def finish(db, stage, run_id, report):
    if not report["complete"] or report["finished"]:
        return
    db.execute(
        """INSERT INTO reviews VALUES (?,?,?,?,?)
           ON CONFLICT(stage) DO UPDATE SET run_id=excluded.run_id, digest=excluded.digest,
           follow_up=excluded.follow_up, finished=excluded.finished""",
        (stage, run_id, report["digest"], report["follow_up"], store.now()),
    )


def pending(db):
    return [dict(row) for row in db.execute("""
        SELECT reviews.stage, follow_up, outcome, evidence
        FROM reviews LEFT JOIN followups ON followups.rowid=(
            SELECT max(f.rowid) FROM followups AS f
            WHERE f.stage=reviews.stage AND f.checked>=reviews.finished
        )
        WHERE outcome IS NULL OR outcome='deferred'
        ORDER BY reviews.rowid
    """)]


def _task_start(db, stage):
    return db.execute(
        "SELECT created FROM plans WHERE task=(SELECT task FROM plans WHERE stage=?) AND revision=1",
        (stage,),
    ).fetchone()[0]


def revisit(root, stage, outcome, evidence):
    if outcome not in {"kept", "reverted", "deferred"}:
        raise ValueError("未知的复验结论")
    evidence = store.note(evidence)
    with store.database(root, write=True) as db:
        current = store.current(db)
        if not current or current["stage"] == stage:
            raise ValueError("请在后续阶段复验之前的改进")
        prior = db.execute(
            "SELECT * FROM followups WHERE stage=? ORDER BY rowid DESC LIMIT 1", (stage,)
        ).fetchone()
        if (prior and prior["outcome"] == outcome and prior["evidence"] == evidence
                and prior["checked"] >= _task_start(db, current["stage"])):
            return
        if not any(item["stage"] == stage for item in pending(db)):
            raise ValueError("没有对应的待复验记录")
        db.execute("INSERT INTO followups VALUES (?,?,?,?)", (stage, store.now(), outcome, evidence))
