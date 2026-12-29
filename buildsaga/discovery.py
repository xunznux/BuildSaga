"""Keep the author's product decisions separate from observed engineering results."""

from collections import Counter
from datetime import date
import html
import json
import re

from . import store


MAX_BYTES = 64 * 1024
NO_BRIEF = "找不到简报，用 idea 记录想法或用 history 查看已有版本"
DECISIONS = {"explore": "继续调研", "hold": "暂缓", "pilot": "小范围试验"}
KINDS = {"observation": "观察", "feedback": "反馈", "purchase": "购买行为",
         "simulation": "模拟", "inference": "推断"}
FIELDS = {"audience": "使用者", "problem": "场景与困难", "alternative": "现有做法",
          "assumption": "待验证假设", "goal": "首版目标", "excluded": "暂不做", "metric": "效果观察"}
_EVIDENCE = {"kind", "source", "date", "scope", "finding"}
_REQUIREMENT = {"id", "action", "expected", "counterexample"}


def _unique(items):
    if len(dict(items)) != len(items):
        raise ValueError("简报中有重复字段")
    return dict(items)


def _text(value):
    if not isinstance(value, str):
        raise ValueError("请用单行文字填写简报内容")
    return store.note(value)


def _items(data, key, fields):
    items = data.get(key, [])
    if not isinstance(items, list):
        raise ValueError(f"{key} 须为数组")
    for item in items:
        if not isinstance(item, dict) or item.keys() != fields:
            raise ValueError(f"{key} 每项应包含 " + ", ".join(sorted(fields)))
        yield {k: _text(v) for k, v in item.items()}


def read(raw: bytes) -> dict:
    if len(raw) > MAX_BYTES:
        raise ValueError("简报超过 64 KiB")
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (json.JSONDecodeError, UnicodeError, RecursionError):
        raise ValueError("请从标准输入提供一份 UTF-8 JSON 简报") from None
    if not isinstance(data, dict) or not {"decision", "reason", "next"} <= data.keys():
        raise ValueError("简报必须包含 decision、reason 和 next")
    if data.keys() - FIELDS.keys() - {"decision", "reason", "next", "evidence", "requirements"}:
        raise ValueError("简报含未知字段，请移除额外内容")
    result = {key: _text(value) for key, value in data.items()
              if key not in ("evidence", "requirements")}
    if result["decision"] not in DECISIONS:
        raise ValueError("decision 只能是 explore、hold 或 pilot")
    result["evidence"] = list(_items(data, "evidence", _EVIDENCE))
    for item in result["evidence"]:
        if item["kind"] not in KINDS:
            raise ValueError("未知的证据类型")
        try:
            if date.fromisoformat(item["date"]).isoformat() != item["date"]:
                raise ValueError
        except ValueError:
            raise ValueError("证据日期须为 YYYY-MM-DD") from None
    requirements = list(_items(data, "requirements", _REQUIREMENT))
    ids = {item["id"] for item in requirements}
    if len(ids) != len(requirements) or any(not re.fullmatch(r"R[1-9][0-9]*", rid) for rid in ids):
        raise ValueError("要求编号须唯一，格式为 R1、R2 等")
    if result["decision"] == "pilot":
        missing = [key for key in FIELDS if key not in result]
        if not requirements:
            missing.append("requirements")
        if missing:
            raise ValueError("小试简报还缺 " + ", ".join(missing))
    return dict(result, requirements=requirements)


def start(root, idea):
    idea = _text(idea)
    initial = dict(decision="explore", reason="已记录原始想法，需求与收益待验证",
                   next="找出谁在什么场景遇到困难、现有做法和一个能推翻假设的例子",
                   evidence=[], requirements=[])
    with store.database(root, write=True, create=True) as db:
        return store.add_brief(db, idea, initial)


def get(db, ref=None, *, latest=False):
    item = store.brief(db, ref, latest=latest)
    if not item:
        raise ValueError(NO_BRIEF)
    return item


def save(root, parent, raw):
    content = read(raw)
    with store.database(root, write=True, missing=NO_BRIEF) as db:
        previous = get(db, parent, latest=True)
        return store.add_brief(db, previous["idea"], content, previous)


def _literal(text):
    # Treat untrusted titles, links and image syntax as text when saving Markdown.
    return re.sub(r"([\\`*_\[\]#!|~])", r"\\\1", html.escape(text, quote=False))


def _evidence_line(e):
    return (f"{KINDS[e['kind']]} · {e['date']} · {_literal(e['source'])}"
            f"（{_literal(e['scope'])}）　{_literal(e['finding'])}")


def markdown(item):
    decision = item["decision"]
    lines = [f"# {_literal(item['idea'])}", "", f"**{item['id']} · {DECISIONS[decision]}**"]
    if item["parent"]:
        lines[-1] += f"　上版 {item['parent']}"
    lines += ["", _literal(item["reason"])]
    for key, label in FIELDS.items():
        if key in item:
            lines += ["", f"**{label}**　{_literal(item[key])}"]
    lines += ["", "## 依据与局限", ""]
    for e in item["evidence"]:
        lines.append("- " + _evidence_line(e))
    if not item["evidence"]:
        lines.append("尚无来源记录。")
    lines += ["", "来源由撰写者提供，实际用户收益待验证。"]
    for r in item["requirements"]:
        lines += ["", f"## {r['id']}　{_literal(r['action'])}", "",
                  "**预期**　" + _literal(r["expected"]), "",
                  "**反例**　" + _literal(r["counterexample"])]
    lines += ["", ("**重启条件**" if decision == "hold" else "**下一步**") + "　" + _literal(item["next"])]
    return "\n".join(lines)


def mappings(pairs):
    result = {}
    for pair in pairs:
        rid, separator, node = pair.partition("=")
        if not separator or not node or not re.fullmatch(r"R[1-9][0-9]*", rid):
            raise ValueError("请用 --map R1=tests/test_app.py::test_example 对应每项要求")
        nodes = result.setdefault(rid, [])
        if node in nodes:
            raise ValueError("同一要求下不能重复映射用例")
        nodes.append(node)
    return result


def baseline(db, ref, mapping, previous):
    """Check the decision and the latest revision under the same lock as plan creation."""
    item = get(db, ref, latest=True)
    if item["decision"] != "pilot":
        raise ValueError("只有决定小范围试验（pilot）的最新版简报可以转为计划")
    if previous:
        old = store.linked_brief(db, previous["task"])
        if old and old["origin"] != item["origin"]:
            raise ValueError("修订必须沿用同一个想法，不能替换原任务的来源")
    required = {r["id"] for r in item["requirements"]}
    if required != mapping.keys():
        raise ValueError("请核对缺少或多出的需求映射 " + "、".join(sorted(required ^ mapping.keys())))
    return item


def trace(item, status, cases):
    """Summarize test execution per requirement, never infer market validation."""
    checks = {}
    for rid, nodes in item["mapping"].items():
        if status == "stale":
            checks[rid] = "stale"
        elif status in ("failed", "incomplete", "passed"):
            states = {cases.get(node, "unverified") for node in nodes}
            checks[rid] = next(s for s in ("invalid", "error", "failed", "missing", "skipped",
                                           "unverified", "passed") if s in states)
        else:
            checks[rid] = "unverified"
    info = {k: item[k] for k in ("id", "origin", "stage", "goal", "metric", "mapping", "superseded")}
    if item["superseded"]:
        info["latest"] = {k: item["latest"][k] for k in ("id", "decision", "reason", "next")}
    return dict(info, checks=checks)


def _delta(before, after):
    return {key: {"before": before.get(key), "after": after.get(key)}
            for key in dict.fromkeys([*before, *after]) if before.get(key) != after.get(key)}


def requirement_changes(before, after):
    return _delta({r["id"]: r for r in before["requirements"]},
                  {r["id"]: r for r in after["requirements"]})


def _difference(items, others):
    """Ignore order, retaining multiplicity even when two sources have the same URL."""
    counts = Counter(frozenset(item.items()) for item in others)
    result = []
    for item in items:
        key = frozenset(item.items())
        if counts[key]:
            counts[key] -= 1
        else:
            result.append(item)
    return result


def compare(db, start, end=None):
    """Compare the two snapshots, retaining intervening decisions and evidence changes."""
    first = get(db, start)
    stop = None
    if end is not None:
        last = get(db, end)
        if first["origin"] != last["origin"] or int(end[1:]) <= int(start[1:]):
            raise ValueError("请按先后顺序指定同一想法的两个不同版本")
        stop = int(end[1:])
    keys = ("id", "decision", "reason", "next")
    decisions = [{k: first[k] for k in keys}]
    current = first
    seen = {frozenset(e.items()) for e in first["evidence"]}
    for item in store.later_briefs(db, first, stop):
        old, new = current["evidence"], item["evidence"]
        added, restored = [], []
        for evidence in _difference(new, old):
            key = frozenset(evidence.items())
            if key in seen and evidence not in old:
                restored.append(evidence)
            else:
                added.append(evidence)
        seen.update(frozenset(e.items()) for e in new)
        decisions.append({**{k: item[k] for k in keys}, "added": added, "restored": restored,
                          "omitted": _difference(old, new)})
        current = item
    if current is first:
        raise ValueError("该版本没有后续简报，请用 brief 查看内容或指定更早的版本")
    return {
        "origin": first["origin"], "idea": first["idea"], "from": start, "to": current["id"],
        "decisions": decisions, "requirements": requirement_changes(first, current),
        "fields": _delta({k: first.get(k) for k in FIELDS}, {k: current.get(k) for k in FIELDS}),
    }


def requirement_label(change):
    if change["before"] is None:
        return "新增"
    return "未列出" if change["after"] is None else "修改"


def changes_markdown(report):
    lines = [f"# {_literal(report['idea'])}　{report['from']} → {report['to']}",
             "", "## 逐版决定与依据", "", f"起点依据见 brief {report['from']}。逐版比较条目，重新列入不算新实测。"]
    for step in report["decisions"]:
        lines += ["", f"### {step['id']} · {DECISIONS[step['decision']]}", "",
                  _literal(step["reason"]), "", "**后续**　" + _literal(step["next"]), ""]
        for key, label in (("added", "本版列入"), ("restored", "重新列入"), ("omitted", "未列出")):
            for e in step.get(key, ()):
                lines.append(f"- {label} · " + _evidence_line(e))
    lines += ["", "## 首尾范围变化", ""]
    for key, diff in report["fields"].items():
        lines.append(f"- **{FIELDS[key]}**　{_literal(diff['before'] or '未列出')} → "
                     f"{_literal(diff['after'] or '未列出')}")
    if not report["fields"]:
        lines.append("范围字段相同。")
    lines += ["", "## 首尾验收变化", ""]
    for rid, diff in report["requirements"].items():
        lines += [f"### {requirement_label(diff)} {rid}", ""]
        for key, label in (("before", "原"), ("after", "新")):
            if row := diff[key]:
                lines += [f"- {label}操作　{_literal(row['action'])}",
                          f"- {label}预期　{_literal(row['expected'])}",
                          f"- {label}反例　{_literal(row['counterexample'])}"]
        lines.append("")
    if not report["requirements"]:
        lines += ["两版列出的要求相同。", ""]
    lines.append("仅对照简报。核对改动与测试请看 progress，旧结果不能证明新要求。")
    return "\n".join(lines)


def comparison(before, after):
    """Compare declared requirements. Never carry test verdicts onto a new brief."""
    diffs = requirement_changes(before, after)
    result = {
        "from": before["id"], "to": after["id"],
        "added": [rid for rid, diff in diffs.items() if not diff["before"]],
        "omitted": [rid for rid, diff in diffs.items() if not diff["after"]],
        "modified": [rid for rid, diff in diffs.items() if diff["before"] and diff["after"]],
    }
    return result


def adopted_changes(db, task, linked, *, progress):
    """Look back to the last change per requirement, even across wording-only revisions."""
    versions = store.adoptions(db, task)
    newer, old_nodes = next(versions)
    pending = set(linked["mapping"])
    review = {}
    latest = None
    for older, prior in versions:
        delta = comparison(older, newer)
        if latest is None:
            latest = delta
            latest["reused"] = []
        for rid in delta["added"] + delta["modified"]:
            if rid not in pending:
                continue
            pending.remove(rid)
            if set(linked["mapping"][rid]) <= old_nodes:
                review[rid] = {"from": older["id"], "to": newer["id"]}
                if latest is delta:
                    latest["reused"].append(rid)
        if not pending:
            break
        newer, old_nodes = older, prior
    info = {}
    if latest and (progress or latest["reused"]):
        info["comparison"] = latest
    if review:
        info["recheck"] = [row | review[row["id"]] for row in linked["requirements"]
                           if row["id"] in review]
    return info
