"""Command-line entry point for both people and the Codex skill."""

import argparse
import json
from pathlib import Path
import sqlite3
import sys

from . import closing, discovery, lessons, relay, store, workflow
from .review import check_article
from .workspace import find_root


def parser():
    cli = argparse.ArgumentParser(prog="buildsaga", description="造物志 · 接手与核验本地项目")
    cli.add_argument("-C", "--directory", type=Path, default=Path.cwd(), help="目标仓库或子目录")
    cli.add_argument("--json", action="store_true", help="以 JSON 返回结果")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("skill", help="显示当前 BuildSaga 的 SKILL.md 绝对路径，无需 Git 仓库")
    for name, help_text in [
        ("inspect", "只读检查当前项目"), ("resume", "核对现状并给出下一步，不执行项目代码"),
        ("history", "列出历次需求、分工交接、运行和复盘"),
        ("progress", "对照历次目标、复验决定和当前有效的必测结果"),
    ]:
        commands.add_parser(name, help=help_text)
    idea = commands.add_parser("idea", help="记录一句脱敏的想法，无需测试或工程计划")
    idea.add_argument("text", help="谁遇到了什么困难，或你想探索的方向")
    brief = commands.add_parser("brief", help="查看需求简报，或从标准输入保存新修订")
    version = brief.add_mutually_exclusive_group()
    version.add_argument("id", nargs="?", help="简报版本，例如 i1，默认最近一次写入")
    version.add_argument("--save", metavar="ID", help="基于指定版本追加完整 JSON 简报")
    changes = commands.add_parser("changes", help="对照同一想法的两版简报、期间决定与依据")
    changes.add_argument("start", help="起始版本，例如 i2")
    changes.add_argument("end", nargs="?", help="结束版本，默认该想法的最新版本")
    for name, help_text in [("plan", "建立一个可验证的任务"), ("revise", "修订目标并保留旧版")]:
        cmd = commands.add_parser(name, help=help_text)
        cmd.add_argument("goal", nargs="?", help="可验收的目标，使用 --brief 时省略")
        cmd.add_argument("--source", help="需求来源，不含私密内容")
        cmd.add_argument("--require", action="append", help="必测 pytest nodeid，可多次指定")
        cmd.add_argument("--collect-file", action="append", metavar="PATH",
                         help="触发全项目 pytest 导入和收集钩子。保存指定文件的用例标识（含参数），仅限可信项目与已脱敏标识，可重复")
        cmd.add_argument("--brief", help="以小试简报为基线，例如 i2")
        cmd.add_argument("--map", action="append", default=[], metavar="R1=NODEID",
                         help="将简报要求映射到 pytest 用例，可重复")
        if name == "revise":
            cmd.add_argument("--reason", required=True, help="说明需求变化")
    handoff = commands.add_parser("handoff", help="记录分工和阻塞，不改变权限")
    handoff.add_argument("mode", choices=["auto", "hybrid", "learning"])
    handoff.add_argument("--reserve", help="交给用户处理的文件或功能")
    handoff.add_argument("--until", help="用户交还条件")
    handoff.add_argument("--handback", help="已交还人工范围的依据")
    handoff.add_argument("--learn", help="学习目标、预测或自测记录")
    handoff.add_argument("--block", help="阻塞整套核验的环境或权限条件")
    handoff.add_argument("--unblock", help="阻塞已解除的依据")
    handoff.add_argument("--next", help="可以独立推进的事项")
    export = commands.add_parser("export-handoff", help="向标准输出写入脱敏交接单，不含运行结果")
    export.add_argument("--decision", required=True, help="本次要交接的决定及原因，请先脱敏")
    receive = commands.add_parser(
        "import-handoff", help="从标准输入只读预览同一提交的交接单",
        description="默认只读预览，不建立计划或运行测试。只查进度时请省略 --apply。",
    )
    receive.add_argument("--apply", action="store_true", help="读取指定文件并在无本地任务或简报的新检出中建立待验证计划")
    check = commands.add_parser("check", help="在可信项目中运行完整 pytest 并核验必测项")
    delivery = check.add_mutually_exclusive_group()
    delivery.add_argument("--artifact", dest="artifacts", action="append", metavar="PATH",
                          help="记录交付文件的 SHA-256，路径相对 Git 根目录。重复指定完整清单，省略沿用同修订上次清单")
    delivery.add_argument("--no-artifacts", action="store_const", dest="artifacts", const=[],
                          help="本次起清空沿用的交付文件清单，历史保留")
    check.add_argument("--read-by", nargs=2, action="append", default=[], metavar=("PATH", "NODEID"),
                       help="要求指定必测项用 read_artifact 读取交付文件。可重复追加，同一修订沿用")
    check.add_argument("--timeout", type=int, metavar="SECONDS",
                       help="本次 pytest 超时秒数，默认 120")
    check.add_argument("--show-failures", action="store_true",
                       help="将本次前 10 项失败或错误的标识与消息摘要写到 stderr，可能含敏感数据")
    check.add_argument("--hypothesis", default="", help="修复后重试的依据")
    check.add_argument("--reopen", default="", help="暂停后追加一次重试的依据")
    resolve = commands.add_parser("resolve", help="确认执行已停止，记录中断现场，不重跑")
    resolve.add_argument("run_id")
    resolve.add_argument("--note", required=True, help="副作用核对结果")
    article = commands.add_parser("article", help="只读检查指定的 Markdown 与本地配图，独立于阶段收尾")
    article.add_argument("file", type=Path, help="Markdown 文件，按 -C 目录解析相对路径")
    review = commands.add_parser("review", help="准备阶段目录，核对内部复盘与工程证据")
    review.add_argument("--finish", action="store_true", help="核对复盘、工程检查与上轮待办后确认收尾")
    revisit = commands.add_parser("revisit", help="记录对之前阶段改进的复验结论")
    revisit.add_argument("stage", help="原阶段，如 t1-r1")
    revisit.add_argument("outcome", choices=["kept", "reverted", "deferred"])
    revisit.add_argument("--evidence", required=True, help="实测结果或延期原因")
    lesson = commands.add_parser("lesson", help="从已收尾阶段提取一条脱敏检查方法，输出 JSON")
    lesson.add_argument("stage")
    lesson.add_argument("--case", required=True, help="已通过的来源必测项")
    lesson.add_argument("--method", required=True, help="可复用的方法")
    lesson.add_argument("--boundary", required=True, help="不能直接迁移的条件")
    lesson.add_argument("--counterexample", required=True, help="能推翻判断的反例")
    adopt = commands.add_parser("adopt", help="从标准输入读取一条 JSON，绑定到本轮验证")
    adopt.add_argument("--require", required=True, help="目标项目中的必测项")
    adopt.add_argument("--implementation", action="append", required=True,
                       help="本次对照允许修改的 Python 实现文件，可重复指定")
    adopt.add_argument("--adapt", required=True, help="对照本项目业务的调整")
    return cli


def _skill_path() -> Path:
    """Resolve the bundled skill relative to this CLI, including editable installs."""
    package = Path(__file__).resolve().parent
    entry = Path("skills/buildsaga/SKILL.md")
    if (package / entry).is_file():
        return package / entry
    source = package.parent
    if (source / "pyproject.toml").is_file() and (source / entry).is_file():
        return source / entry
    raise ValueError("未找到随附的 SKILL.md，请检查 BuildSaga 安装包或源码是否完整")


def dispatch(args):
    if args.command == "skill":
        return {"path": str(_skill_path())}
    if args.command == "article":
        return check_article(args.directory / args.file)
    root = find_root(args.directory)
    if args.command == "export-handoff":
        return relay.export(root, args.decision)
    if args.command == "import-handoff":
        if sys.stdin.isatty():
            raise ValueError("请从标准输入提供脱敏交接单")
        return relay.receive(root, sys.stdin.buffer.read(relay.MAX_BYTES + 1), apply=args.apply)
    if args.command == "idea":
        return discovery.start(root, args.text)
    if args.command == "brief":
        if args.save is not None:
            if sys.stdin.isatty():
                raise ValueError("请从标准输入提供脱敏简报 JSON")
            return discovery.save(root, args.save, sys.stdin.buffer.read(discovery.MAX_BYTES + 1))
        with store.database(root) as db:
            return discovery.get(db, args.id)
    if args.command == "changes":
        with store.database(root) as db:
            return discovery.compare(db, args.start, args.end)
    if args.command == "lesson":
        return lessons.export(root, args.stage, args.case, args.method, args.boundary, args.counterexample)
    if args.command == "adopt":
        if sys.stdin.isatty():
            raise ValueError("请从管道或重定向提供经验条目")
        lessons.adopt(root, sys.stdin.buffer.read(lessons.MAX_BYTES + 1), args.require, args.adapt,
                      args.implementation)
        return workflow.resume(root)
    if args.command == "history":
        with store.database(root) as db:
            return store.history(db)
    if args.command in ("inspect", "resume", "progress"):
        return workflow.resume(root, progress=args.command == "progress")
    if args.command in ("plan", "revise"):
        source = args.source if args.source is not None or args.brief is not None else "用户要求"
        return workflow.make_plan(root, args.goal, args.require, source, getattr(args, "reason", None),
                                  brief_id=args.brief, pairs=args.map, collect_files=args.collect_file)
    if args.command == "handoff":
        return workflow.handoff(root, args.mode, reserve=args.reserve, until=args.until,
                                handback=args.handback, learn=args.learn, block=args.block,
                                unblock=args.unblock, next_step=args.next)
    if args.command == "resolve":
        return workflow.resolve(root, args.run_id, args.note)
    if args.command == "review":
        return workflow.review(root, finish=args.finish)
    if args.command == "revisit":
        closing.revisit(root, args.stage, args.outcome, args.evidence)
        return workflow.resume(root)
    diagnostics = [] if args.show_failures else None
    data = workflow.check(root, hypothesis=args.hypothesis, reopen=args.reopen,
                          diagnostics=diagnostics, timeout=args.timeout, artifacts=args.artifacts,
                          read_by=args.read_by)
    for nodeid, message in diagnostics or ():
        print(f"pytest  {_excerpt(nodeid)}  {_excerpt(message)}", file=sys.stderr)
    return data


def _excerpt(value: str) -> str:
    """Bound terminal output and keep test-controlled escape sequences inert."""
    text = "".join(char if char.isprintable() else " " for char in value[:240])
    return text + ("…" if len(value) > 240 else "")


_LABELS = {
    "discovery": "梳理需求中",
    "empty": "未建立任务", "planned": "待验证", "pending": "上次运行未结束",
    "passed": "工程检查通过", "incomplete": "验证不完整", "failed": "检查失败",
    "stale": "证据过期", "blocked": "需要处理阻塞",
}


def summary(data, *, show_review=False):
    lines = [f"{data.get('stage', '')}  {_LABELS[data['status']]}  {data.get('goal', '')}".strip()]
    if data["status"] == "empty" and (runtime := data.get("runtime")):
        lines.append(f"当前环境  Python {runtime['python']} · pytest {_excerpt(runtime['pytest'] or '未找到')}")
    linked = data.get("brief")
    if linked:
        lines.append(f"需求基线 {linked['id']} · {linked['stage']}（仅对应工程检查）")
        if newer := linked.get("latest"):
            lines.append(f"  同一想法 {newer['id']} · {discovery.DECISIONS[newer['decision']]}　{newer['reason']}")
            lines.append("  本计划仍按原基线核验。新简报建议　" + newer["next"])
        for key, title in (("proposal", "尚未纳入计划"), ("comparison", "已纳入计划")):
            if not (comp := linked.get(key)):
                continue
            labels = (("added", "新增"), ("modified", "修改"), ("omitted", "未列出"))
            changes = [label + " " + "、".join(comp[key]) for key, label in labels if comp[key]]
            detail = "，".join(changes) or "列出的要求相同"
            lines.append(f"  {title}  changes {comp['from']} {comp['to']}　{detail}")
        for item in linked.get("recheck", ()):
            lines.append(f"  {item['id']} 仅沿用旧用例标识，需复核断言（changes {item['from']} {item['to']}）")
            lines.append("    操作  " + _excerpt(item["action"]))
            lines.append("    预期  " + _excerpt(item["expected"]))
            lines.append("    反例  " + _excerpt(item["counterexample"]))
        for rid, state in linked["checks"].items():
            lines.append(f"  {rid}  {state}  " + "、".join(linked["mapping"][rid]))
        lines.append("用户效果待验证  " + linked["metric"])
    item = data.get("discovery")
    if item and (not linked or item["id"] not in (linked["id"], linked.get("latest", {}).get("id"))):
        lines.append(f"最近简报 {item['id']} · {discovery.DECISIONS[item['decision']]}　{item['idea']}")
        if data["status"] == "discovery":
            lines.append("理由  " + item["reason"])
        else:
            lines.append(f"  简报独立保存，查看用 brief {item['id']}")
    if data.get("timeline"):
        scope = f"仅对应简报 {linked['id']} 的工程检查" if linked else "仅工程检查"
        lines.append(f"当前必测项通过  {data['verified']}/{len(data['required'])}（{scope}）")
        for item in data["timeline"]:
            lines.append(f"  {item['stage']}  {item['goal']}  ·  {item['source']}")
            if item["reason"]:
                lines.append("    修订  " + item["reason"])
            if item["reviewed_at"]:
                lines.append("    历史收尾  " + item["reviewed_run_id"])
            if item["outcome"]:
                lines.append(f"    复验  {item['outcome']}  {item['evidence']}")
    if lesson := data.get("lesson"):
        labels = {"candidate": "待验证", "failed": "发现失败", "paired": "已有前后对照，需复核",
                  "stale": "需要重验"}
        lines.append("经验 " + lesson["id"][:12] + "  " + labels[lesson["state"]])
        lines.append("  实现范围  " + "、".join(lesson["implementation"]))
        for label, key in [("方法", "method"), ("边界", "boundary"), ("反例", "counterexample"),
                           ("调整", "adapt"), ("用例", "required"), ("失败", "failed_run"),
                           ("通过", "passed_run")]:
            if lesson[key]:
                lines.append(f"  {label}  {lesson[key]}")
    if handoff := data.get("handoff"):
        lines.append("分工  " + handoff["mode"])
        if handoff["reserve"]:
            lines.append(f"人工范围  {handoff['reserve']}  交还条件  {handoff['until']}")
        if handoff["block"]:
            lines.append("核验阻塞  " + handoff["block"])
        if handoff["learn"]:
            lines.append("学习记录  " + handoff["learn"])
        if data.get("prior_step"):
            lines.append("核验前交接（请核对是否仍需处理）  " + data["prior_step"])
    if data.get("changed"):
        lines.append("变更  " + "、".join(data["changed"]))
    if ticket := data.get("relay"):
        lines.append(f"新工作树交接  {ticket['head'][:12]}  ·  {ticket['decision']}")
        if not data["run_id"]:
            lines.append("未继承旧验收结果，请在本地重新核验")
        labels = {"different": "内容不同", "unavailable": "缺失或不可读", "excluded": "已移出本次范围"}
        for path, kind in data["relay_changes"].items():
            lines.append(f"  与来源对比  {labels[kind]}  {path}  来源 SHA-256 {ticket['artifacts'][path]}")
    if data.get("run_id"):
        lines.append("运行  " + data["run_id"])
    for path, digest in data.get("artifacts", {}).items():
        origin = "运行前交付文件" if data.get("run_id") else "来源交付文件"
        lines.append(f"{origin}  {path}  SHA-256 {digest}")
        if not data.get("read_by", {}).get(path):
            lines.append("  仅核对文件快照，未要求测试提供读取证据")
        for node in data.get("read_by", {}).get(path, []):
            label = "缺少读取证据" if node in data["missing_reads"].get(path, []) else "要求读取"
            lines.append(f"  {label}  {node}")
    for item in data.get("required", []):
        state = data["cases"].get(item, "unverified")
        if data["status"] == "stale":
            state = f"过期 ({state})"
        lines.append(f"  {state:12} {item}")
    if count := data.get("outside_failures"):
        prefix = "上次（已过期）" if data["status"] == "stale" else "上次"
        lines.append(f"{prefix}必测清单外有 {count} 项失败或出错")
    if data.get("observation") and data["observation"] != data["next"]:
        lines.append("上次  " + data["observation"])
    if report := data.get("review"):
        lines.append("阶段复盘  " + ("已收尾" if report["finished"] else "待完成"))
        if show_review:
            lines.append("目录  " + report["path"])
            lines.extend(f"  · {gap}" for gap in report["gaps"])
    for item in data.get("followups", []):
        lines.append(f"待复验 {item['stage']}  {item['follow_up']}")
        if item["evidence"]:
            lines.append("上次延期  " + item["evidence"])
    lines.append("下一步  " + data["next"])
    return "\n".join(lines)


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        data = dispatch(args)
    except (ValueError, sqlite3.Error, OSError) as exc:
        if isinstance(exc, sqlite3.Error):
            error = "无法使用记录库，请核对数据库完整性与权限，保留原文件"
        elif isinstance(exc, OSError):
            error = "无法访问工作区或运行 Git，请检查路径、权限和环境"
        else:
            error = str(exc)
        if args.json:
            print(json.dumps({"error": error}, ensure_ascii=False))
        else:
            print(f"BuildSaga · {error}", file=sys.stderr)
        return 2
    if args.command == "export-handoff":
        print(json.dumps(data, ensure_ascii=False))
    elif args.json or args.command in ("history", "lesson") or "preview" in data:
        print(json.dumps(data, ensure_ascii=False, indent=None if args.json else 2))
    elif args.command == "article":
        if data["gaps"]:
            print("\n".join(data["gaps"]))
        else:
            print("图文文件已检查，内容与发布权限需另行核实")
            print("article_digest  " + data["article_digest"])
    elif args.command == "skill":
        print(data["path"])
    elif args.command == "changes":
        print(discovery.changes_markdown(data))
    elif args.command in ("idea", "brief"):
        print(discovery.markdown(data))
    else:
        print(summary(data, show_review=args.command == "review"))
    if args.command == "article":
        return int(bool(data["gaps"]))
    if args.command == "review" and args.finish:
        return int(not data["review"]["finished"])
    return int(args.command == "check" and data["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())
