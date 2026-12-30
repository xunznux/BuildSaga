"""A portable plan for the same Git commit. No runs, private history or file contents."""

from hashlib import sha256
import json
import re

from . import store, workflow
from .evidence import validate_nodeid
from .paths import artifact_name
from .workspace import clean_head

MAX_BYTES = 64 * 1024
_ASSIGNMENT = ("mode", "reserve", "until", "block", "learn", "next")
_FIELDS = {"version", "head", "goal", "decision", "required", "artifacts", "read_by", "handoff", "retry"}


def _unique(items):
    result = dict(items)
    if len(items) != len(result):
        raise ValueError("交接单字段重复")
    return result


def _text(value, *, optional=False):
    if optional and value == "":
        return
    if not isinstance(value, str) or store.note(value) != value:
        raise ValueError("请核对交接单文字和隐私")


def _list(values):
    if (not isinstance(values, list) or not values or not all(isinstance(v, str) for v in values)
            or len(set(values)) != len(values)):
        raise ValueError("交接单需列出不重复的必测标识")


def _packet(data):
    """Validate fields again on receipt. A matching digest does not authenticate a sender."""
    if (not isinstance(data, dict) or set(data) != _FIELDS
            or type(data["version"]) is not int or data["version"] != 1):
        raise ValueError("交接单字段或版本不匹配")
    _text(data["goal"])
    _text(data["decision"])
    if not isinstance(data["head"], str) or not re.fullmatch("[0-9a-f]{40}([0-9a-f]{24})?", data["head"]):
        raise ValueError("交接单缺少来源提交")
    _list(data["required"])
    for node in data["required"]:
        _text(node)
        validate_nodeid(node)
        artifact_name(node.partition("::")[0])
    files, reads = data["artifacts"], data["read_by"]
    if not isinstance(files, dict) or not isinstance(reads, dict):
        raise ValueError("交接单缺少交付文件清单")
    for path, value in files.items():
        _text(path)
        if artifact_name(path) != path or not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
            raise ValueError("请核对交付路径和摘要")
    for path, nodes in reads.items():
        _list(nodes)
        if path not in files or not set(nodes).issubset(data["required"]):
            raise ValueError("读取要求与交付文件或必测项不匹配")
    handoff = data["handoff"]
    if not isinstance(handoff, dict) or set(handoff) != set(_ASSIGNMENT):
        raise ValueError("交接单缺少分工")
    for value in handoff.values():
        _text(value, optional=True)
    mode = handoff["mode"]
    if (mode not in {"auto", "hybrid", "learning"}
            or bool(handoff["reserve"]) != bool(handoff["until"])
            or (mode == "hybrid" and not handoff["reserve"])
            or (mode == "learning" and not handoff["learn"])):
        raise ValueError("请核对分工、交还条件或学习目标")
    retry = data["retry"]
    if (not isinstance(retry, dict) or set(retry) != {"failures", "paused"}
            or type(retry["failures"]) is not int or not 0 <= retry["failures"] <= 3
            or type(retry["paused"]) is not bool or (retry["failures"] == 3 and not retry["paused"])
            or (retry["failures"] < 2 and retry["paused"])):
        raise ValueError("交接单重试状态有误")
    raw = json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    packet = dict(data, id=sha256(raw).hexdigest())
    if len(json.dumps(packet, ensure_ascii=False).encode()) + 1 > MAX_BYTES:
        raise ValueError("交接单不能超过 64 KiB")
    return packet


def read(raw: bytes):
    if len(raw) > MAX_BYTES:
        raise ValueError("交接单不能超过 64 KiB")
    try:
        packet = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise ValueError("请提供一份无重复字段的 UTF-8 JSON 交接单") from None
    if not isinstance(packet, dict) or "id" not in packet:
        raise ValueError("交接单缺少指纹")
    supplied = packet.pop("id")
    verified = _packet(packet)
    if verified["id"] != supplied:
        raise ValueError("交接单指纹不匹配，请回到来源核对")
    return verified


def export(root, decision):
    head = clean_head(root)
    state = workflow.resume(root)
    if "stage" not in state or state["status"] == "pending" or state["head"] != head:
        raise ValueError("请在有计划且无未结束检查的工作树导出交接单")
    if state.get("brief", {}).get("superseded"):
        raise ValueError("简报已有更新，请核对最新决定和计划范围，勿交接过期目标")
    assignment = {key: state["handoff"][key] for key in _ASSIGNMENT}
    if state.get("prior_step") or state["review"]["finished"]:
        assignment["next"] = ""
    return _packet({
        "version": 1, "head": head, "goal": state["goal"], "decision": decision,
        "required": state["required"], "artifacts": state["artifacts"], "read_by": state["read_by"],
        "handoff": assignment,
        "retry": {key: state["retry"][key] for key in ("failures", "paused")},
    })


def _empty(db):
    if db is not None and (store.current(db) or store.brief(db)):
        raise ValueError("当前工作树已有计划或简报，请先 resume，勿覆盖本地记录")


def receive(root, raw, *, apply=False):
    packet = read(raw)
    if clean_head(root) != packet["head"]:
        raise ValueError("当前提交与交接单不符，请在相同提交的新检出中接手")
    with store.database(root) as db:
        _empty(db)
    if not apply:
        # An unreviewed packet cannot cause reads of named ignored paths.
        return {
            "preview": packet,
            "next": ("只读预览，未建立计划、未核验交付文件、未运行测试。只查进度请停在这里。"
                     "核对来源、目标、路径、分工和决定，获准接手后再用 --apply 建立待验证计划"),
        }
    baseline = workflow._snapshot(root, packet["required"], artifacts=set(packet["artifacts"]))
    baseline["relay"] = packet
    with store.database(root, write=True, create=True) as db:
        _empty(db)
        if clean_head(root) != packet["head"] or baseline["head"] != packet["head"]:
            raise ValueError("接收期间工作树发生变化，请重新核对")
        store.ensure_read_scope(db)
        stage = store.plan(db, packet["goal"], packet["required"], baseline,
                           source="交接单 " + packet["id"][:12])
        store.save_handoff(db, stage, dict(packet["handoff"], handback="", unblock=""))
    return workflow.resume(root)
