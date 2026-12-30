"""One local task at a time. Preserve every revision and test attempt."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from .evidence import validate_nodeid
from .workspace import local_dir

_SCHEMA = """
CREATE TABLE plans (
    stage TEXT PRIMARY KEY, task INTEGER NOT NULL, revision INTEGER NOT NULL,
    goal TEXT NOT NULL, source TEXT NOT NULL, reason TEXT NOT NULL,
    required TEXT NOT NULL, baseline TEXT NOT NULL, created TEXT NOT NULL,
    UNIQUE(task, revision)
);
CREATE TABLE runs (
    run_id TEXT PRIMARY KEY, stage TEXT NOT NULL REFERENCES plans(stage),
    started TEXT NOT NULL, snapshot TEXT NOT NULL, hypothesis TEXT NOT NULL,
    ended TEXT, result TEXT
);
CREATE UNIQUE INDEX one_active_run ON runs((1)) WHERE ended IS NULL;
CREATE TABLE reviews (
    stage TEXT PRIMARY KEY REFERENCES plans(stage),
    run_id TEXT NOT NULL REFERENCES runs(run_id), digest TEXT NOT NULL,
    follow_up TEXT NOT NULL, finished TEXT NOT NULL
);
CREATE TABLE followups (
    stage TEXT NOT NULL REFERENCES reviews(stage),
    checked TEXT NOT NULL, outcome TEXT NOT NULL, evidence TEXT NOT NULL
);
PRAGMA application_id = 1112752455;
PRAGMA user_version = 1;
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def note(value: str) -> str:
    value = value.strip()
    if not value or len(value) > 2000 or not value.isprintable():
        raise ValueError("请提供简短的单行说明")
    if re.search(r"BUILDSAGA_(PRIVATE|SECRET)|/Users/|/home/|[A-Z]:[\\/]Users[\\/]|"
                 r"BEGIN .*PRIVATE KEY|(?:sk-|ghp_|github_pat_)[\w-]{16,}", value, re.I):
        raise ValueError("输入疑含私有路径或凭据，请先脱敏")
    return value


@contextmanager
def database(root: Path, *, write=False, create=False, missing="尚无计划，请先运行 plan"):
    """Commit atomically. Read-only commands never initialize the project."""
    local = local_dir(root, create=create)
    if local is None or (not create and not (local / "state.sqlite").exists()):
        if write:
            raise ValueError(missing)
        yield None
        return
    path = local / "state.sqlite"
    fresh = not path.exists()
    mode = "rwc" if create else ("rw" if write else "ro")
    with closing(sqlite3.connect(f"{path.as_uri()}?mode={mode}", uri=True)) as db:
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        if fresh:
            db.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA + "\nCOMMIT;")
        with db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            if (db.execute("PRAGMA application_id").fetchone()[0] != 1112752455
                    or db.execute("PRAGMA user_version").fetchone()[0] not in (1, 2, 3, 4, 5, 6)):
                raise ValueError("记录库来源或版本不匹配，已保留原文件")
            yield db


def decode(row):
    data = dict(row)
    for key in ("required", "baseline", "snapshot", "result", "binding", "artifacts", "read_by"):
        if data.get(key) is not None:
            data[key] = json.loads(data[key])
    return data


def current(db) -> dict | None:
    row = db.execute("SELECT * FROM plans ORDER BY rowid DESC LIMIT 1").fetchone()
    return decode(row) if row else None


def attempts(db, stage: str) -> list[dict]:
    return [decode(r) for r in db.execute(
        "SELECT * FROM runs WHERE stage=? ORDER BY rowid", (stage,)
    )]


def last_scope(db, stage: str):
    """Fetch only the scope of the latest attempt, including interrupted attempts."""
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version < 5:
        return None
    fields = "artifacts, read_by" if version >= 6 else "artifacts"
    row = db.execute(
        f"SELECT {fields} FROM runs WHERE stage=? ORDER BY rowid DESC LIMIT 1", (stage,)
    ).fetchone()
    return decode(row) if row else None


def last_artifacts(db, stage: str):
    return (last_scope(db, stage) or {}).get("artifacts", {})


def timeline(db):
    """Compact historical pointers, without exporting worktree snapshots."""
    return [dict(row) for row in db.execute("""
        SELECT p.stage, p.goal, p.source, p.reason, r.run_id,
               v.run_id AS reviewed_run_id, v.finished AS reviewed_at, f.outcome, f.evidence
        FROM plans p
        LEFT JOIN runs r ON r.rowid=(SELECT max(rowid) FROM runs WHERE stage=p.stage)
        LEFT JOIN reviews v ON v.stage=p.stage
        LEFT JOIN followups f ON f.rowid=(
            SELECT max(rowid) FROM followups WHERE stage=p.stage AND checked>=v.finished
        )
        ORDER BY p.rowid
    """)]


def current_handoff(db, task: int) -> dict:
    if db.execute("PRAGMA user_version").fetchone()[0] >= 2:
        row = db.execute("""
            SELECT h.* FROM handoffs h JOIN plans p USING(stage)
            WHERE p.task=? ORDER BY h.rowid DESC LIMIT 1
        """, (task,)).fetchone()
        if row:
            return dict(row)
    return dict(mode="auto", reserve="", until="", block="", next="", learn="",
                handback="", unblock="")


def _ensure_handoffs(db):
    # Upgrade on first use, atomically with the record. An old client must
    # reject this store rather than overlook a pending human handback.
    if db.execute("PRAGMA user_version").fetchone()[0] == 1:
        db.execute("""CREATE TABLE handoffs (
            stage TEXT NOT NULL REFERENCES plans(stage), created TEXT NOT NULL,
            mode TEXT NOT NULL, reserve TEXT NOT NULL, until TEXT NOT NULL,
            block TEXT NOT NULL, next TEXT NOT NULL, learn TEXT NOT NULL,
            handback TEXT NOT NULL, unblock TEXT NOT NULL
        )""")
        db.execute("PRAGMA user_version=2")


def save_handoff(db, stage, state):
    _ensure_handoffs(db)
    db.execute("""INSERT INTO handoffs VALUES (
        :stage, :created, :mode, :reserve, :until, :block, :next, :learn, :handback, :unblock
    )""", {**state, "stage": stage, "created": now()})


def _ensure_lessons(db):
    _ensure_handoffs(db)
    if db.execute("PRAGMA user_version").fetchone()[0] == 2:
        db.execute("""CREATE TABLE lessons (
            stage TEXT PRIMARY KEY REFERENCES plans(stage), created TEXT NOT NULL,
            binding TEXT NOT NULL
        )""")
        db.execute("PRAGMA user_version=3")


def save_lesson(db, stage, binding):
    _ensure_lessons(db)
    db.execute("INSERT INTO lessons VALUES (?,?,?)", (stage, now(), json.dumps(binding)))


def lesson(db, task):
    if db.execute("PRAGMA user_version").fetchone()[0] < 3:
        return None
    row = db.execute("""
        SELECT l.* FROM lessons l JOIN plans p USING(stage)
        WHERE p.task=? ORDER BY l.rowid DESC LIMIT 1
    """, (task,)).fetchone()
    return decode(row) if row else None


def _ensure_briefs(db):
    # An earlier client must still be able to write the result of its active run.
    if db.execute("PRAGMA user_version").fetchone()[0] < 4:
        ensure_idle(db)
        _ensure_lessons(db)
        db.execute("""CREATE TABLE briefs (
            id INTEGER PRIMARY KEY, origin INTEGER REFERENCES briefs(id),
            parent INTEGER UNIQUE REFERENCES briefs(id), idea TEXT NOT NULL,
            content TEXT NOT NULL, created TEXT NOT NULL
        )""")
        db.execute("""CREATE TABLE brief_links (
            stage TEXT PRIMARY KEY REFERENCES plans(stage),
            brief INTEGER NOT NULL REFERENCES briefs(id), mapping TEXT NOT NULL
        )""")
        db.execute("PRAGMA user_version=4")


def add_brief(db, idea, content, previous=None):
    """Append one immutable snapshot, migrating only on the first explicit write."""
    _ensure_briefs(db)
    origin = previous["origin"][1:] if previous else None
    parent = previous["id"][1:] if previous else None
    cursor = db.execute(
        "INSERT INTO briefs(origin,parent,idea,content,created) VALUES (?,?,?,?,?)",
        (origin, parent, idea, json.dumps(content, ensure_ascii=False), now()),
    )
    return brief(db, f"i{cursor.lastrowid}")


def _brief(row):
    return dict(json.loads(row["content"]), id=f"i{row['id']}", idea=row["idea"],
                origin=f"i{row['origin'] or row['id']}", created=row["created"],
                parent=f"i{row['parent']}" if row["parent"] else None)


def brief(db, ref=None, *, latest=False):
    if db is None or db.execute("PRAGMA user_version").fetchone()[0] < 4:
        return None
    if ref is None:
        row = db.execute("SELECT * FROM briefs ORDER BY id DESC LIMIT 1").fetchone()
    else:
        if not re.fullmatch(r"i[1-9][0-9]{0,17}", ref):
            raise ValueError("请提供简报版本，例如 i1")
        row = db.execute("SELECT * FROM briefs WHERE id=?", (ref[1:],)).fetchone()
    if row and latest and db.execute("SELECT 1 FROM briefs WHERE parent=?", (row["id"],)).fetchone():
        raise ValueError("简报已有更新，先用 history 确认这个想法的最新版本")
    return _brief(row) if row else None


def history(db) -> dict:
    if db is None:
        return {"plans": [], "runs": [], "reviews": [], "followups": [], "handoffs": [], "lessons": [],
                "briefs": [], "brief_links": []}
    version = db.execute("PRAGMA user_version").fetchone()[0]
    artifacts = "artifacts" if version >= 5 else "'{}' AS artifacts"
    if version >= 6:
        artifacts += ",read_by"
    # Keep a received decision discoverable after revision, without exporting
    # the potentially large map of private worktree filenames.
    plans = [decode(r) for r in db.execute(
        "SELECT stage,goal,source,required,reason,created FROM plans ORDER BY rowid")]
    if version >= 6:
        for plan in plans:
            if plan["source"].startswith("交接单 "):
                row = db.execute("SELECT baseline FROM plans WHERE stage=?", (plan["stage"],)).fetchone()
                if packet := decode(row)["baseline"].get("relay"):
                    plan["relay"] = packet
    return {
        "plans": plans,
        "runs": [decode(r) for r in db.execute(
            f"SELECT run_id,stage,started,ended,hypothesis,result,{artifacts} FROM runs ORDER BY rowid")],
        "reviews": [dict(r) for r in db.execute("SELECT * FROM reviews ORDER BY rowid")],
        "followups": [dict(r) for r in db.execute("SELECT * FROM followups ORDER BY rowid")],
        "handoffs": [dict(r) for r in db.execute("SELECT * FROM handoffs ORDER BY rowid")]
        if version >= 2 else [],
        "lessons": [decode(r) for r in db.execute("SELECT * FROM lessons ORDER BY rowid")]
        if version >= 3 else [],
        "briefs": [_brief(r) for r in db.execute("SELECT * FROM briefs ORDER BY id")]
        if version >= 4 else [],
        "brief_links": [dict(stage=r["stage"], id=f"i{r['brief']}", mapping=json.loads(r["mapping"]))
                        for r in db.execute("SELECT * FROM brief_links ORDER BY rowid")]
        if version >= 4 else [],
    }


def ensure_idle(db):
    if db.execute("SELECT 1 FROM runs WHERE ended IS NULL").fetchone():
        raise ValueError("上次检查尚未结束，请先 resume 核实现场")


def plan(db, goal: str, required: list[str], baseline: dict, *, source: str,
         reason: str | None = None) -> str:
    ensure_idle(db)
    goal, source = note(goal), note(source)
    if not required or len(required) != len(set(required)):
        raise ValueError("至少需要一项检查，且必测标识不能重复")
    for item in required:
        note(item)
        validate_nodeid(item)
    old = current(db)
    if reason is not None:
        reason = note(reason)
        if not old:
            raise ValueError("没有可修订的计划")
        if set(old["required"]) - set(required):
            raise ValueError("修订不能移除既有必测项，请保留原检查并追加新要求")
        task, revision = old["task"], old["revision"] + 1
    else:
        if old and not db.execute("SELECT 1 FROM reviews WHERE stage=?", (old["stage"],)).fetchone():
            raise ValueError("已有未收尾任务，请先 resume，需求变动使用 revise")
        task, revision = (old["task"] + 1 if old else 1), 1
    stage = f"t{task}-r{revision}"
    db.execute("INSERT INTO plans VALUES (?,?,?,?,?,?,?,?,?)", (
        stage, task, revision, goal, source, reason or "", json.dumps(required),
        json.dumps(baseline), now(),
    ))
    return stage


def _ensure_artifacts(db):
    if db.execute("PRAGMA user_version").fetchone()[0] < 5:
        # Older clients could otherwise overwrite the active scope on a retry.
        _ensure_briefs(db)
        db.execute("ALTER TABLE runs ADD COLUMN artifacts TEXT NOT NULL DEFAULT '{}'")
        db.execute("PRAGMA user_version=5")


def ensure_read_scope(db):
    # A pre-v6 client cannot safely repeat checks with required reads.
    ensure_idle(db)
    _ensure_artifacts(db)
    if db.execute("PRAGMA user_version").fetchone()[0] < 6:
        # A v5 writer may have checked the version before acquiring its lock.
        # Backfill only historical runs. New runs must explicitly declare even {}.
        db.execute("ALTER TABLE runs ADD COLUMN read_by TEXT NOT NULL DEFAULT ''")
        db.execute("UPDATE runs SET read_by='{}'")
        db.execute("""CREATE TRIGGER require_read_scope BEFORE INSERT ON runs
                      WHEN NEW.read_by='' BEGIN
                          SELECT RAISE(ABORT, '请升级 BuildSaga 后重新检查');
                      END""")
        db.execute("PRAGMA user_version=6")


def begin(db, stage: str, snapshot: dict, hypothesis: str = "", *, artifacts=None, read_by=None) -> str:
    ensure_idle(db)
    if read_by:
        ensure_read_scope(db)
    elif artifacts:
        _ensure_artifacts(db)
    run_id = uuid4().hex
    fields = dict(run_id=run_id, stage=stage, started=now(), snapshot=json.dumps(snapshot),
                  hypothesis=hypothesis)
    if artifacts:
        fields["artifacts"] = json.dumps(artifacts)
    if db.execute("PRAGMA user_version").fetchone()[0] >= 6:
        fields["read_by"] = json.dumps(read_by or {})
    columns = ",".join(fields)
    values = ",".join("?" for _ in fields)
    db.execute(f"INSERT INTO runs({columns}) VALUES ({values})", tuple(fields.values()))
    return run_id


def finish(db, run_id: str, result: dict):
    row = db.execute("SELECT result FROM runs WHERE run_id=?", (run_id,)).fetchone()
    if not row:
        raise ValueError("找不到该次运行")
    if row["result"] is not None:
        if json.loads(row["result"]) != result:
            raise ValueError("已有不同的运行结果，拒绝覆盖")
        return
    db.execute("UPDATE runs SET ended=?, result=? WHERE run_id=?",
               (now(), json.dumps(result), run_id))


def link_brief(db, stage, ref, mapping):
    db.execute("INSERT INTO brief_links VALUES (?,?,?)",
               (stage, ref[1:], json.dumps(mapping, ensure_ascii=False)))


def linked_brief(db, task):
    """A direct engineering revision retains its original product baseline."""
    if db.execute("PRAGMA user_version").fetchone()[0] < 4:
        return None
    row = db.execute("""
        SELECT b.*, l.stage, l.mapping,
               EXISTS(SELECT 1 FROM briefs WHERE parent=b.id) AS superseded
        FROM brief_links l JOIN plans p USING(stage) JOIN briefs b ON b.id=l.brief
        WHERE p.task=? ORDER BY p.revision DESC LIMIT 1
    """, (task,)).fetchone()
    if row:
        item = dict(_brief(row), stage=row["stage"], mapping=json.loads(row["mapping"]),
                    superseded=bool(row["superseded"]))
        if item["superseded"]:
            newest = db.execute("""
                SELECT * FROM briefs WHERE origin=? ORDER BY id DESC LIMIT 1
            """, (item["origin"][1:],)).fetchone()
            item["latest"] = _brief(newest)
        return item


def later_briefs(db, start, end):
    """Visit only this idea in chronological order, optionally stopping at a given revision."""
    rows = db.execute("""
        SELECT * FROM briefs
        WHERE origin=? AND id>? AND (? IS NULL OR id<=?)
        ORDER BY id
    """, (start["origin"][1:], start["id"][1:], end, end))
    for row in rows:
        yield _brief(row)


def adoptions(db, task):
    """Each distinct adopted brief and the plan's required IDs just before adoption."""
    rows = db.execute("""
        WITH first_use AS (
            SELECT l.brief, min(p.revision) AS revision
            FROM brief_links l JOIN plans p USING(stage)
            WHERE p.task=? GROUP BY l.brief
        )
        SELECT b.*, prior.required FROM first_use f JOIN briefs b ON b.id=f.brief
        LEFT JOIN plans prior ON prior.task=? AND prior.revision=f.revision-1
        ORDER BY f.revision DESC
    """, (task, task))
    for row in rows:
        yield _brief(row), set(json.loads(row["required"])) if row["required"] else set()
