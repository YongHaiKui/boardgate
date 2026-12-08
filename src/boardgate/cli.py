"""BoardGate CLI：parse（生成 IR 快照）/ netlist（解析引擎网表）；diff 与 gate 子命令后续再加。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .diff import BLOCK, INFO, WARN, diff_snapshots
from .model import Snapshot
from .parse.eprj3 import ProjectFormatError, parse_project
from .parse.netlist import NetlistFormatError, read_netlist
from .parse.bom import BomFormatError, read_bom
from .bomdiff import compare_bom
from .audit import audit_snapshot, audit_to_dict
from .rules import run_rules

EXIT_FAIL_ON = 1


def _cmd_parse(args: argparse.Namespace) -> int:
    try:
        snapshot = parse_project(args.project)
    except ProjectFormatError as exc:
        print(f"[boardgate] 解析失败：{exc}", file=sys.stderr)
        return 2

    if args.netlist:
        try:
            netlist = read_netlist(args.netlist)
        except NetlistFormatError as exc:
            print(f"[boardgate] 网表解析失败：{exc}", file=sys.stderr)
            return 2
        snapshot.merge_netlist(netlist)

    text = snapshot.to_json()
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        summary = {
            "out": args.out,
            "sheets": len(snapshot.sheets),
            "components": len(snapshot.components),
            "electrical_components": len(snapshot.electrical_components()),
            "netlabels": len(snapshot.netlabels),
            "wires": len(snapshot.wires),
            "nets": len(snapshot.nets),
            "warnings": len(snapshot.warnings),
        }
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(text)
    return 0


def _cmd_netlist(args: argparse.Namespace) -> int:
    try:
        netlist = read_netlist(args.netlist)
    except NetlistFormatError as exc:
        print(f"[boardgate] 网表解析失败：{exc}", file=sys.stderr)
        return 2
    print(json.dumps(netlist.to_dict(), ensure_ascii=False, indent=2))
    return 0


def _gate_on(old_path: str, new_path: str, old_nl: str | None, new_nl: str | None,
             bom_old: str | None = None, bom_new: str | None = None):
    old = _load(old_path, old_nl)
    new = _load(new_path, new_nl)
    result = diff_snapshots(old, new)
    bom_diff = None
    if bom_old and bom_new:
        bom_diff = compare_bom(read_bom(bom_old), read_bom(bom_new))
    return run_rules(old, new, result, bom_diff=bom_diff)


def _cmd_gate(args: argparse.Namespace) -> int:
    try:
        report = _gate_on(args.old, args.new, args.netlist_old, args.netlist_new,
                          args.bom_old, args.bom_new)
    except (ProjectFormatError, NetlistFormatError, BomFormatError) as exc:
        print(f"[boardgate] 解析失败：{exc}", file=sys.stderr)
        return 2

    text = report.markdown() if args.format == "md" else json.dumps(report.to_dict(), ensure_ascii=False, indent=2)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(json.dumps({"verdict": report.verdict(), "counts": report.counts()}, ensure_ascii=False))
    else:
        print(text)

    if args.exit_zero:
        return 0
    return EXIT_FAIL_ON if report.blocked else 0


def _cmd_bom(args: argparse.Namespace) -> int:
    try:
        result = compare_bom(read_bom(args.old), read_bom(args.new))
    except BomFormatError as exc:
        print(f"[boardgate] BOM 解析失败：{exc}", file=sys.stderr)
        return 2
    if args.format == "json":
        text = json.dumps(result.to_dict(), ensure_ascii=False, indent=2)
    else:
        lines = [f"BOM 变更：{len(result.events)} 项（{result.old_lines} 行 → {result.new_lines} 行）", ""]
        for e in result.events:
            mark = {"warn": "⚠", "info": "·"}.get(e.severity, "·")
            lines.append(f"{mark} `{e.kind}` {e.summary}")
        text = "\n".join(lines)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(json.dumps(result.summary(), ensure_ascii=False))
    else:
        print(text)
    return 0


def _cmd_audit(args: argparse.Namespace) -> int:
    try:
        snapshot = _load(args.project, args.netlist)
    except (ProjectFormatError, NetlistFormatError) as exc:
        print(f"[boardgate] 解析失败：{exc}", file=sys.stderr)
        return 2
    report = audit_snapshot(snapshot)
    text = (report.markdown("整板体检 · BoardGate") if args.format == "md"
            else json.dumps(audit_to_dict(report, snapshot), ensure_ascii=False, indent=2))
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(json.dumps({"verdict": report.verdict(), "counts": report.counts()}, ensure_ascii=False))
    else:
        print(text)

    counts = report.counts()
    if args.fail_on == "block" and counts[BLOCK]:
        return EXIT_FAIL_ON
    if args.fail_on == "warn" and (counts[BLOCK] or counts[WARN]):
        return EXIT_FAIL_ON
    return 0


def _cmd_demo(args: argparse.Namespace) -> int:
    root = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
    base = root / "w3_sample"
    changed = root / "w3_changed"
    try:
        report = _gate_on(
            str(base), str(changed),
            str(base / "netlist-truth.Protel2.txt"),
            str(changed / "netlist-truth.Protel2.txt"),
        )
    except (ProjectFormatError, NetlistFormatError) as exc:
        print(f"[boardgate] 演示夹具缺失或损坏：{exc}", file=sys.stderr)
        return 2
    print(report.markdown("设计门禁 · BoardGate（演示：真实两版工程）") if args.format == "md"
          else json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
    print(f"\n[boardgate] verdict = {report.verdict()}（演示数据，不依赖桌面客户端）", file=sys.stderr)
    return 0


def _load(project: str, netlist: str | None) -> Snapshot:
    snapshot = parse_project(project)
    if netlist:
        snapshot.merge_netlist(read_netlist(netlist))
    return snapshot


def _cmd_diff(args: argparse.Namespace) -> int:
    try:
        old = _load(args.old, args.netlist_old)
        new = _load(args.new, args.netlist_new)
    except (ProjectFormatError, NetlistFormatError) as exc:
        print(f"[boardgate] 解析失败：{exc}", file=sys.stderr)
        return 2

    result = diff_snapshots(old, new)

    text = result.markdown() if args.format == "md" else result.to_json()
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        print(json.dumps(result.to_dict()["summary"], ensure_ascii=False))
    else:
        print(text)

    if args.fail_on != "none":
        threshold = {"block": BLOCK, "warn": WARN}[args.fail_on]
        hit = [e for e in result.events if e.severity == BLOCK or (threshold == WARN and e.severity == WARN)]
        if hit:
            print(f"[boardgate] --fail-on {args.fail_on}：命中 {len(hit)} 条", file=sys.stderr)
            return EXIT_FAIL_ON
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="boardgate", description="给 .eprj3 工程做合并前设计门禁")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("parse", help="把一个 .eprj3 工程目录解析成 IR 快照 JSON")
    p.add_argument("project", help="工程目录，或索引文件 *.eprj3")
    p.add_argument("-o", "--out", help="输出 JSON 路径；省略则打印到 stdout")
    p.add_argument(
        "--netlist",
        help="引擎导出的 Protel2 网表；给了它才会填 IR 的 nets（连通性真值来源）",
    )
    p.set_defaults(func=_cmd_parse)

    n = sub.add_parser("netlist", help="单独解析 Protel2 网表，输出器件与网络结构")
    n.add_argument("netlist", help="网表文件路径")
    n.set_defaults(func=_cmd_netlist)

    d = sub.add_parser("diff", help="比对两个 .eprj3 工程，输出语义化变更事件")
    d.add_argument("old", help="旧版工程目录（通常是 git checkout 出来的基线）")
    d.add_argument("new", help="新版工程目录")
    d.add_argument("--netlist-old", help="旧版网表；给了才会比网络与引脚归属")
    d.add_argument("--netlist-new", help="新版网表")
    d.add_argument("-o", "--out", help="输出文件路径；省略则打印到 stdout")
    d.add_argument("--format", choices=("json", "md"), default="json", help="输出格式，默认 json")
    d.add_argument(
        "--fail-on", choices=("none", "warn", "block"), default="none",
        help="命中该级别及以上事件时以退出码 1 返回（给 CI 用），默认 none",
    )
    d.set_defaults(func=_cmd_diff)

    g = sub.add_parser("gate", help="跑规则门禁：阻断/警告/提示 + PR 评论 markdown")
    g.add_argument("old", help="旧版工程目录（基线）")
    g.add_argument("new", help="新版工程目录")
    g.add_argument("--netlist-old")
    g.add_argument("--netlist-new")
    g.add_argument("--bom-old", help="旧版 BOM（客户端导出的 csv，UTF-16/UTF-8 均可）")
    g.add_argument("--bom-new", help="新版 BOM")
    g.add_argument("-o", "--out")
    g.add_argument("--format", choices=("json", "md"), default="md", help="默认 md（直接贴 PR）")
    g.add_argument("--exit-zero", action="store_true", help="即使有阻断也退 0（只报告不拦）")
    g.set_defaults(func=_cmd_gate)

    a = sub.add_parser("audit", help="整板体检：不判变更，只看当前这版有没有硬伤")
    a.add_argument("project")
    a.add_argument("--netlist")
    a.add_argument("-o", "--out")
    a.add_argument("--format", choices=("json", "md"), default="md")
    a.add_argument("--fail-on", choices=("none", "warn", "block"), default="none",
                   help="默认只报告；warn=有警告即退 1；block=有阻断才退 1")
    a.set_defaults(func=_cmd_audit)

    b = sub.add_parser("bom", help="两版 BOM 差分（客户端导出的 csv，UTF-16/UTF-8 均可）")
    b.add_argument("old")
    b.add_argument("new")
    b.add_argument("-o", "--out")
    b.add_argument("--format", choices=("json", "md"), default="md")
    b.set_defaults(func=_cmd_bom)

    m = sub.add_parser("demo", help="用仓库自带的两版夹具跑门禁，不依赖桌面客户端")
    m.add_argument("--format", choices=("json", "md"), default="md")
    m.set_defaults(func=_cmd_demo)

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
