"""BoardGate CLI：目前只提供 parse（生成 IR 快照），后续会加 diff / gate subcommand。"""

from __future__ import annotations

import argparse
import json
import sys

from .model import Snapshot
from .parse.eprj3 import ProjectFormatError, parse_project


def _cmd_parse(args: argparse.Namespace) -> int:
    try:
        snapshot = parse_project(args.project)
    except ProjectFormatError as exc:
        print(f"[boardgate] 解析失败：{exc}", file=sys.stderr)
        return 2

    text = snapshot.to_json()
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text + "\n")
        summary = {
            "out": args.out,
            "sheets": len(snapshot.sheets),
            "components": len(snapshot.components),
            "netlabels": len(snapshot.netlabels),
            "wires": len(snapshot.wires),
            "warnings": len(snapshot.warnings),
        }
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(text)
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="boardgate", description="给 .eprj3 工程做合并前设计门禁")
    sub = ap.add_subparsers(dest="command", required=True)

    p = sub.add_parser("parse", help="把一个 .eprj3 工程目录解析成 IR 快照 JSON")
    p.add_argument("project", help="工程目录，或索引文件 *.eprj3")
    p.add_argument("-o", "--out", help="输出 JSON 路径；省略则打印到 stdout")
    p.set_defaults(func=_cmd_parse)

    return ap


def main(argv: list[str] | None = None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
