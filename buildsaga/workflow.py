"""Project-level operations. No database lock is held while pytest runs."""

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import sys

from . import closing, discovery, lessons, store
from .evidence import collect_ids, run_pytest, validate_filename, validate_nodeid
from .paths import artifact_name
from .workspace import changes, snapshot


def _artifact_paths(names):
    return {store.note(artifact_name(name)) for name in names}


def _scope(plan, previous, artifacts, pairs):
    """Reads are additive for this revision. A new file list cannot relax them."""
    paths = _artifact_paths(previous.get("artifacts", {}) if artifacts is None else artifacts)
    reads = {name: list(nodes) for name, nodes in previous.get("read_by", {}).items()}
    if artifacts == [] and (reads or pairs):
        raise ValueError("不能清空本修订的读取要求，验收范围变化请用 revise")
    for raw, node in pairs:
        path = store.note(artifact_name(raw))
        if node not in plan["required"]:
            raise ValueError("--read-by 必须对应当前计划的必测标识")
        if node not in reads.setdefault(path, []):
            reads[path].append(node)
    return paths.union(reads), reads


def _snapshot(root: Path, required: list[str], files=(), artifacts=()) -> dict:
    paths = set(files)
    for nodeid in required:
        validate_nodeid(nodeid)
        paths.add(nodeid.split("::", 1)[0])
    for name in paths:
        validate_filename(name)
        if name.startswith((".git/", ".buildsaga/")) or (root / name).resolve() != root / name:
            raise ValueError("必测文件必须是项目中的普通文件，不能使用链接或内部路径")
    state = snapshot(root, include=paths, artifacts=artifacts)
    state["runtime"] = _runtime()
    return state


def _delivery(plan, run):
    return run if run is not None else plan["baseline"].get("relay", {})


def _live(root, plan, run):
    paths = _delivery(plan, run).get("artifacts", {})
    return _snapshot(root, plan["required"], (), _artifact_paths(paths))


def _runtime():
    """Look up installed metadata without importing pytest or collecting tests."""
    try:
        pytest_version = version("pytest")
    except PackageNotFoundError:
        pytest_version = None
    return {"python": sys.version.split()[0], "pytest": pytest_version}


def _diff(before, after):
    paths = changes(before, after)
    if before["runtime"] != after["runtime"]:
        paths.append("<runtime>")
    return paths


def _plan(db):
    plan = store.current(db)
    if not plan:
        raise ValueError("尚无任务，请先运行 plan")
    return plan


def _require_handover(db, task):
    agreement = store.current_handoff(db, task)
    if agreement["block"] or agreement["reserve"]:
        raise ValueError("收尾前请先核对阻塞与人工交还条件，用 handoff 记录依据")


def _plan_target(root, db, reason):
    current = store.current(db) if db is not None else None
    if current and reason is None:
        _require_handover(db, current["task"])
        stage = current["stage"]
        runs = store.attempts(db, stage)
        if not runs or not closing.inspect_review(root, db, stage, runs[-1]["run_id"])["finished"]:
            raise ValueError("已有未收尾任务，请先 resume，需求变动使用 revise")
    return current


def _collect(root, goal, required, source, reason, files):
    """Check permission state before loading project hooks, without locking during pytest."""
    for value in [goal, source, *files, *required]:
        store.note(value)
    if reason is not None:
        store.note(reason)
    with store.database(root) as db:
        current = _plan_target(root, db, reason)
        if current:
            store.ensure_idle(db)
            if store.current_handoff(db, current["task"])["block"]:
                raise ValueError("整套核验仍有阻塞，请先 resume 核对条件")
        elif reason is not None:
            raise ValueError("没有可修订的计划")
    before = _snapshot(root, required, files)
    if not all((root / name).is_file() for name in files):
        raise ValueError("指定的测试文件不存在，请核对从 Git 根目录起算的相对路径")
    try:
        collected = collect_ids(root, files)
        for nodeid in collected:
            store.note(nodeid)
            validate_nodeid(nodeid)
        required = [*required, *collected]
        if len(set(required)) != len(required):
            raise ValueError("必测标识重复，请核对文件和显式标识")
    except ValueError as exc:
        # Imports and collection hooks may have written files even on failure.
        if _diff(before, _snapshot(root, required, files)):
            raise ValueError(f"收集期间工作区发生变化，请先核对改动和副作用。{exc}") from exc
        raise
    baseline = _snapshot(root, required)
    if _diff(before, baseline):
        raise ValueError("收集期间工作区发生变化，请先核对改动，再建立计划")
    return required, baseline, current


def make_plan(root, goal, required, source, reason=None, *, brief_id=None, pairs=(), collect_files=None):
    if brief_id is not None:
        if goal is not None or required or source is not None or collect_files:
            raise ValueError("使用 --brief 时目标和来源取自简报，请只用 --map 指定验收用例")
        mapping = discovery.mappings(pairs)
        required = list(dict.fromkeys(node for nodes in mapping.values() for node in nodes))
    elif pairs or not goal or not (required or collect_files):
        raise ValueError("请提供目标和 --require 或 --collect-file，或使用 --brief 和 --map")
    if collect_files:
        required, baseline, previous = _collect(root, goal, required or [], source, reason, collect_files)
    else:
        baseline = _snapshot(root, required)
    missing = discovery.NO_BRIEF if brief_id is not None else "尚无计划，请先运行 plan"
    with store.database(root, write=True, create=reason is None and brief_id is None, missing=missing) as db:
        current = _plan_target(root, db, reason)
        if collect_files and current != previous:
            raise ValueError("收集期间计划发生变化，请先 resume 核对当前任务")
        if brief_id is not None:
            item = discovery.baseline(db, brief_id, mapping, current if reason is not None else None)
            goal, source = item["goal"], f"简报 {item['id']}"
        stage = store.plan(db, goal, required, baseline, source=source, reason=reason)
        if brief_id is not None:
            store.link_brief(db, stage, brief_id, mapping)
    return resume(root)


def handoff(root, mode, *, reserve=None, until=None, handback=None, learn=None,
            block=None, unblock=None, next_step=None):
    """Record an agreement. Mode changes never release human scope or grant access."""
    if mode not in {"auto", "hybrid", "learning"}:
        raise ValueError("未知分工模式")
    with store.database(root, write=True) as db:
        plan = _plan(db)
        store.ensure_idle(db)
        state = store.current_handoff(db, plan["task"])
        stage = plan["stage"]
        if not state["block"] and not state["reserve"]:
            runs = store.attempts(db, stage)
            if (runs and closing.inspect_review(root, db, stage, runs[-1]["run_id"])["finished"]
                    and _status(plan, runs[-1], _live(root, plan, runs[-1]))[0] == "passed"):
                raise ValueError("该阶段已收尾，请先建立新任务或修订需求")
        if (reserve is None) != (until is None):
            raise ValueError("请同时说明人工范围 --reserve 和交还条件 --until")
        if handback is not None:
            if not state["reserve"] or reserve is not None:
                raise ValueError("请单独交还已有的人工范围")
            state["reserve"] = state["until"] = ""
        if reserve is not None:
            scope = store.note(reserve), store.note(until)
            if state["reserve"] and scope != (state["reserve"], state["until"]):
                raise ValueError("请先用 --handback 记录原范围的交还依据")
            state["reserve"], state["until"] = scope
        if mode == "hybrid" and not state["reserve"]:
            raise ValueError("协作模式需要明确人工范围和交还条件")
        if unblock is not None:
            if not state["block"] or block is not None:
                raise ValueError("请单独解除已有阻塞")
            state["block"] = ""
        if block is not None:
            block = store.note(block)
            if state["block"] and block != state["block"]:
                raise ValueError("请先用 --unblock 记录原阻塞的解除依据")
            state["block"] = block
        if learn is not None:
            state["learn"] = store.note(learn)
        if mode == "learning" and not state["learn"]:
            raise ValueError("学习模式需要 --learn 记录目标、预测或自测结果")
        if next_step is not None:
            state["next"] = store.note(next_step)
        elif not state["block"] and not state["reserve"]:
            state["next"] = ""
        state.update(mode=mode, handback=store.note(handback) if handback is not None else "",
                     unblock=store.note(unblock) if unblock is not None else "")
        store.save_handoff(db, plan["stage"], state)
    return resume(root)


def _status(plan, run, live):
    if not run:
        return "planned", "确认必测项后运行 check", _diff(plan["baseline"], live)
    diff = _diff(run["snapshot"], live)
    result = run["result"]
    if result is None:
        return "pending", "检查可能仍在运行。确认已停止并核对副作用后用 resolve 记录现场", diff
    if diff or result.get("during"):
        changed = sorted(set(diff + result.get("during", [])))
        if not result["passed"]:
            return "stale", "保留现有改动，先排查上次的缺口，核对断言能否识别反例，再运行 check", changed
        return "stale", "保留现有改动，核对变更后重新运行 check", changed
    if result["passed"]:
        return "passed", "必测项通过。请复核原始需求和反例，再做阶段复盘", []
    if result["exit_code"] is None:
        return "blocked", result["reason"], []
    state = "incomplete" if result["exit_code"] in (0, 5) else "failed"
    return state, result["reason"], []


def _retry(db, plan, live):
    """A revision, interrupted process or missing dependency cannot reset the budget."""
    task = plan["task"]
    inherited = plan["baseline"].get("relay", {}).get("retry", {})
    if plan["revision"] > 1:
        # Imported retry limits apply across local revisions until the first valid pass.
        row = db.execute("SELECT baseline FROM plans WHERE task=? AND revision=1", (task,)).fetchone()
        inherited = store.decode(row)["baseline"].get("relay", {}).get("retry", {})
    failures = []
    rows = db.execute(
        "SELECT runs.* FROM runs JOIN plans USING(stage) "
        "WHERE plans.task=? AND runs.ended IS NOT NULL ORDER BY runs.rowid DESC", (task,)
    )
    for row in rows:
        run = store.decode(row)
        result = run["result"]
        if result["exit_code"] is None or result.get("during"):
            continue
        if result["passed"]:
            inherited = {}
            break
        failures.append(run)
        if len(failures) == 3:
            break
    repeated = False
    if len(failures) >= 2:
        last, previous = failures[:2]
        repeated = (last["snapshot"] == previous["snapshot"] == live
                    and last["result"]["cases"] == previous["result"]["cases"]
                    and last["result"]["exit_code"] == previous["result"]["exit_code"])
    count = min(3, len(failures) + inherited.get("failures", 0))
    return {"failures": count, "paused": repeated or count >= 3 or inherited.get("paused", False),
            "hypotheses": [r["hypothesis"] for r in failures if r["hypothesis"]]}


def resume(root: Path, *, progress=False) -> dict:
    """Derive validity from current files, never from the previous summary."""
    with store.database(root) as db:
        plan = store.current(db) if db is not None else None
        extra = {}
        if progress:
            extra = {"timeline": store.timeline(db) if plan else [], "verified": 0}
        if latest := store.brief(db):
            extra["discovery"] = {k: latest[k] for k in ("id", "idea", "decision", "reason", "next")}
            if not plan:
                return {**extra, "status": "discovery", "next": latest["next"]}
        if not plan:
            runtime = _runtime()
            action = ("收到同一提交的交接单时，用 import-handoff 只读预览。"
                      "新任务用 idea 记录想法，目标明确时用 plan 约定必测项")
            if runtime["pytest"] is None:
                action += "。当前环境未找到 pytest，收集或核验前请切换到项目测试环境"
            return {**extra, "status": "empty", "runtime": runtime, "next": action}
        runs = store.attempts(db, plan["stage"])
        run = runs[-1] if runs else None
        live = _live(root, plan, run)
        status, action, changed = _status(plan, run, live)
        scope = _delivery(plan, run)
        if relay := plan["baseline"].get("relay"):
            extra["relay"] = relay
            extra["relay_changes"] = {}
            for path, digest in relay["artifacts"].items():
                if path not in scope["artifacts"]:
                    extra["relay_changes"][path] = "excluded"
                    continue
                value = live["files"][path]["worktree"]
                if not value or value.partition(":")[2] != digest:
                    extra["relay_changes"][path] = "different" if value else "unavailable"
            if not run and extra["relay_changes"]:
                action = "交付文件缺失或与来源记录不同，先核对实际交付对象再运行 check"
        result = (run and run["result"]) or {}
        if linked := store.linked_brief(db, plan["task"]):
            extra["brief"] = discovery.trace(linked, status, result.get("cases", {}))
            if progress and linked["superseded"]:
                extra["brief"]["proposal"] = discovery.comparison(linked, linked["latest"])
            extra["brief"].update(discovery.adopted_changes(db, plan["task"], linked, progress=progress))
        run_id = run["run_id"] if run else None
        review = closing.inspect_review(root, db, plan["stage"], run_id)
        followups = closing.pending(db)
        handover = store.current_handoff(db, plan["task"])
        if status == "passed":
            action = ("本阶段已收尾，可用 plan 建立下一项任务" if review["finished"]
                      else "核实需求覆盖和反例，运行 review 完成复盘与图文稿")
            if handover["reserve"]:
                action = "按约定等待人工交还，再核对现场并收尾"
        if handover["block"]:
            action = f"核实阻塞已解除后，用 handoff {handover['mode']} --unblock 记录依据"
        retry = _retry(db, plan, live)
        if status != "pending" and retry["failures"]:
            if retry["paused"]:
                paused = "已暂停重复修复。确认有新条件或获准追加预算后，用 --reopen 说明理由"
                action = action + "。" + paused if handover["block"] else paused
            else:
                action += "。重试时用 --hypothesis 说明新的修复依据"
        if status != "pending" and handover["next"] and not review["finished"]:
            step = handover["next"]
            if status == "passed" and handover["created"] <= run["started"] and not handover["block"]:
                # Preserve the agreement, but a fix suggested before this pass may be done.
                extra["prior_step"] = step
            else:
                end = " " if step.endswith(("。", "！", "？", ".", "!", "?")) else "。"
                action = "可独立推进 " + step + end + action
        if linked and linked["superseded"] and status != "pending":
            newer = linked["latest"]
            decision = discovery.DECISIONS[newer["decision"]]
            notice = f"同一想法的简报 {newer['id']} 已选择{decision}，先核对新决定和原计划范围"
            action = notice + "。" + action if handover["block"] or handover["reserve"] or retry["paused"] else notice
        if progress and status in ("passed", "failed", "incomplete"):
            extra["verified"] = sum(result["cases"].get(key) == "passed" for key in plan["required"])
        return {
            **extra,
            "lesson": lessons.observation(db, plan, runs, status),
            "handoff": handover,
            "stage": plan["stage"], "goal": plan["goal"], "source": plan["source"],
            "reason": plan["reason"], "required": plan["required"],
            "status": status, "next": action, "changed": changed, "retry": retry,
            "head": live["head"], "branch": live["branch"], "runtime": live["runtime"],
            "run_id": run_id, "artifacts": scope.get("artifacts", {}), "review": review, "followups": followups,
            "read_by": scope.get("read_by", {}),
            "missing_reads": result.get("missing_reads", {}),
            "started": run["started"] if run else None, "ended": run["ended"] if run else None,
            "tested_head": run["snapshot"]["head"] if run else None,
            "cases": result.get("cases", {}), "exit_code": result.get("exit_code"),
            "outside_failures": result.get("outside_failures"),
            "observation": result.get("reason"), "report_sha256": result.get("report_sha256"),
        }


def check(root: Path, *, hypothesis: str = "", reopen: str = "", diagnostics=None,
          timeout: int | None = None, artifacts=None, read_by=()) -> dict:
    # Reject invalid waits before opening a run. Poll backends may use signed 32-bit ms.
    if timeout is not None and (type(timeout) is not int or not 1 <= timeout <= 2_147_483):
        raise ValueError("请用 --timeout 指定 1 到 2147483 之间的整数秒数")
    with store.database(root, write=True) as db:
        plan = _plan(db)
        store.ensure_idle(db)
        if store.current_handoff(db, plan["task"])["block"]:
            raise ValueError("整套核验仍有阻塞，请先 resume 核对条件")
        previous = _delivery(plan, store.last_scope(db, plan["stage"]))
        paths, reads = _scope(plan, previous, artifacts, read_by)
        before = _snapshot(root, plan["required"], artifacts=paths)
        digests = {}
        for path in sorted(paths):
            value = before["files"][path]["worktree"]
            if value is None:
                raise ValueError(f"无法核验交付文件 {path}，请检查文件是否存在、可读且不是链接或目录")
            digests[path] = value.partition(":")[2]
        retry = _retry(db, plan, before)
        hypothesis = store.note(hypothesis) if hypothesis else ""
        if retry["paused"] and not reopen:
            raise ValueError("已暂停重复修复，核实新条件或追加预算后用 --reopen 说明理由")
        if reopen and not retry["paused"]:
            raise ValueError("目前无需追加预算")
        if retry["failures"] and (not hypothesis or hypothesis in retry["hypotheses"]):
            raise ValueError("请用 --hypothesis 提供新的修复假设")
        if reopen:
            reopen = store.note(reopen)
        run_id = store.begin(db, plan["stage"], before, hypothesis, artifacts=digests, read_by=reads)

    # A crash leaves an open attempt. Recovery must not repeat a command.
    options = {} if timeout is None else {"timeout": timeout}
    if reads:
        options.update(read_by=reads, artifacts=digests)
    result = run_pytest(root, plan["required"], diagnostics, **options)
    if reopen:
        result["reopen"] = reopen
    after = _snapshot(root, plan["required"], artifacts=paths)
    result["during"] = _diff(before, after)
    with store.database(root, write=True) as db:
        # Preserve the evidence link even after a later revision or task.
        if result["passed"] and not result["during"] and store.lesson(db, plan["task"]):
            runs = store.attempts(db, plan["stage"])
            runs[-1]["result"] = result
            comparison = lessons.observation(db, plan, runs, "passed")
            if comparison["state"] == "paired":
                result["comparison"] = {k: comparison[k] for k in ("id", "failed_run", "passed_run")}
        store.finish(db, run_id, result)
    return resume(root)


def resolve(root: Path, run_id: str, observation: str) -> dict:
    with store.database(root, write=True) as db:
        store.finish(db, run_id, {
            "passed": False, "exit_code": None, "cases": {},
            "reason": "中断已核对，请决定是否重验。记录为 " + store.note(observation),
        })
    return resume(root)


def review(root, *, finish=False):
    with store.database(root, write=True) as db:
        plan = _plan(db)
        stage = plan["stage"]
        runs = store.attempts(db, stage)
        run = runs[-1] if runs else None
        run_id = run["run_id"] if run else None
        report = closing.inspect_review(root, db, stage, run_id, create=True)
        if finish:
            _require_handover(db, plan["task"])
            state, _, _ = _status(plan, run, _live(root, plan, run))
            if state != "passed":
                raise ValueError("收尾需要当前修订的有效工程检查，请先 resume")
            closing.finish(db, stage, run_id, report)
    return resume(root)
