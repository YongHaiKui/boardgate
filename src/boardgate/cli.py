"""BoardGate CLI：parse（生成 IR 快照）/ netlist（解析引擎网表）；diff 与 gate 子命令后续再加。"""

from __future__ import annotations

import argparse
import json
import sys

from .model import Snapshot
from .parse.eprj3 import ProjectFormatError, parse_project
from .parse.netlist import NetlistFormatError, read_netlist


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

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
