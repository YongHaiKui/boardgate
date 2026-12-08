"""Protel NETLIST 2.0 解析：把引擎导出的网表当作连通性真值。

实测样本（4.1.126 OFFLINE，`sch_ManufactureData.getNetlistFile(name,'Protel2')`）：

    PROTEL NETLIST 2.0
    [
    DESIGNATOR
    R1
    FOOTPRINT
    R0603
    ...
    *
    ]
    (
    A
    R1-2 Res_0603-2 Input
    R2-1 Res_0603-1 Input
    )
    (
    3V3
    R1-1 Res_0603-1 Input
    )

要点：
1. 器件块用 `[ ... * ]` 包，块内是「键一行、值一行」交替，空值也占一行（如 DESCRIPTION 后面跟空行）。
   因此不能按 `key: value` 解析，必须按奇偶位置。
2. 网络块用 `( 网络名 ... )` 包，首行只有网络名（可能带尾空格），其后每行 `位号-引脚 器件-引脚 IO类型`。
3. 器件块的 DESIGNATOR 与网络块里的位号同源，可用于交叉校验。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

HEADER_PREFIX = "PROTEL NETLIST"
PIN_RE = re.compile(r"^([^\s\-]+)-([^\s\-]+)\s+([^\s\-]+)-([^\s\-]+)\s*(\S*)")

# 器件块里值得进 IR 的字段（键名就是网表里的原文）
COMPONENT_FIELDS = (
    "DESIGNATOR",
    "FOOTPRINT",
    "PARTTYPE",
    "DESCRIPTION",
    "Value",
    "Unique ID",
    "Device",
    "Supplier Footprint",
    "Symbol",
)


class NetlistFormatError(ValueError):
    pass


@dataclass
class NetPin:
    ref: str
    pin: str
    part: str | None
    io: str | None


@dataclass
class Net:
    name: str
    pins: list[NetPin] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "pins": [p.__dict__ for p in self.pins]}


@dataclass
class NetlistComponent:
    ref: str
    fields: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"ref": self.ref, **self.fields}


@dataclass
class Netlist:
    header: str
    components: list[NetlistComponent] = field(default_factory=list)
    nets: list[Net] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "header": self.header,
            "components": [c.to_dict() for c in self.components],
            "nets": [n.to_dict() for n in self.nets],
        }

    def refs(self) -> set[str]:
        return {c.ref for c in self.components}


def _is_header(line: str) -> bool:
    return line.upper().startswith(HEADER_PREFIX)


def parse_protel_netlist(text: str) -> Netlist:
    lines = [ln.rstrip("\n\r") for ln in text.splitlines()]
    header = ""
    idx = 0
    for i, ln in enumerate(lines):
        if _is_header(ln):
            header = ln.strip()
            idx = i + 1
            break

    components: list[NetlistComponent] = []
    nets: list[Net] = []
    n = len(lines)

    while idx < n:
        line = lines[idx]
        stripped = line.strip()

        if stripped == "[":
            idx += 1
            pending: str | None = None
            fields: dict[str, str] = {}
            while idx < n:
                cur = lines[idx]
                if cur.strip() == "*":
                    idx += 1
                    break
                if cur.strip() == "]":
                    break
                if pending is None:
                    pending = cur.strip()
                else:
                    fields[pending] = cur.strip()
                    pending = None
                idx += 1
            # 跳过块尾的 ']'
            while idx < n and lines[idx].strip() in ("]", ""):
                if lines[idx].strip() == "]":
                    idx += 1
                    break
                idx += 1
            ref = fields.get("DESIGNATOR") or fields.get("Designator")
            if not ref:
                raise NetlistFormatError("器件块缺少 DESIGNATOR")
            kept = {k: fields[k] for k in COMPONENT_FIELDS if k in fields}
            components.append(NetlistComponent(ref=ref, fields=kept))
            continue

        if stripped == "(":
            idx += 1
            name = ""
            pins: list[NetPin] = []
            while idx < n and lines[idx].strip() != ")":
                cur = lines[idx]
                s = cur.strip()
                if s:
                    m = PIN_RE.match(s)
                    if m:
                        pins.append(NetPin(ref=m.group(1), pin=m.group(2), part=m.group(3), io=m.group(5) or None))
                    elif not name:
                        name = s
                idx += 1
            idx += 1  # 跳过 ')'
            if not name:
                raise NetlistFormatError("网络块缺少网络名")
            nets.append(Net(name=name, pins=pins))
            continue

        idx += 1

    if not components and not nets:
        raise NetlistFormatError("网表里没有解析到任何器件或网络")
    return Netlist(header=header, components=components, nets=nets)


def read_netlist(path) -> Netlist:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return parse_protel_netlist(fh.read())
