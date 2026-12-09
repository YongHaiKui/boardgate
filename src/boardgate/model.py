"""BoardGate 规范化中间表示（IR）数据模型。

设计原则：
1. 只描述「设计意图」层面的东西：有哪些器件、它们连成什么网络、物料与工艺参数是什么。
   坐标、颜色、字体这类排版信息不作为一等公民（只在需要时作为定位线索保留）。
2. IR 必须可由两条路径产出且字段一致：
   - 文本路径：离线解析 .eprj3 目录（无需客户端，跑在 GitHub runner 上）
   - 引擎路径：客户端 CLI 导出网表 / BOM 后归一化（提供真实连通性）
3. 每个对象的 id 一律使用格式内部 uuid，绝不用名称。图页名可重名（W1 实测过两张同名 P1），
   名称只作为显示字段。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
from typing import Any

IR_SCHEMA = "boardgate-ir/0.4"

# 位号 / 值 / 器件名的属性键候选（不同来源工程的键名不完全一致，按顺序取第一个非空）
# 实测：客户端 Source API 写入的器件用 Designator / Value，手工画的旧工程用 Reference
REF_KEYS = ("Designator", "Reference", "@Reference", "Part Number")
VALUE_KEYS = ("Value", "@Value", "Name")
DEVICE_KEYS = ("DeviceName", "Device")
# 图纸类器件（图框/标题栏）不是电路器件，规则引擎必须排除，否则「位号缺失」类规则会误报
DRAWING_PREFIXES = ("Drawing-Symbol", "Frame", "Title-Block", "TitleBlock")


def _first(attrs: dict[str, Any], keys: tuple[str, ...]) -> str | None:
    for k in keys:
        v = attrs.get(k)
        if isinstance(v, str) and v.strip():
            return v
        if isinstance(v, (int, float)):
            return str(v)
    return None


@dataclass
class Component:
    """原理图上的一个器件实例。"""

    id: str                      # 图页文档内 COMPONENT 记录的 id
    sheet_uuid: str              # 所属图页文档 uuid
    ref: str | None              # 位号，如 R12 / U3；未标注时为 None
    value: str | None            # 值或型号文本
    device_name: str | None      # 关联库器件名
    device_uuid: str | None
    footprint_name: str | None
    part_id: str | None          # 多部件符号里选中的 PART，形如「电阻.1」
    multi_part_group: str | None
    mirrored: bool
    rotation: float | None
    x: float | None
    y: float | None
    symbol_name: str | None = None
    # True 表示图框/标题栏这类非电气图形，差分与规则必须忽略
    drawing: bool = False
    attrs: dict[str, str] = field(default_factory=dict)

    @property
    def key(self) -> str:
        """跨工程稳定的复合键：图页 uuid + 图元 id。"""
        return f"{self.sheet_uuid}/{self.id}"


@dataclass
class NetLabel:
    id: str
    sheet_uuid: str
    text: str
    x: float | None = None
    y: float | None = None


@dataclass
class Wire:
    id: str
    sheet_uuid: str
    points: list[dict[str, float]] = field(default_factory=list)
    # 连接性名字：来自 WIRE 上的 NET 属性（客户端 addNetLabel / 网络标签落到这里）
    net: str | None = None

    @property
    def endpoints(self) -> tuple[dict[str, float] | None, dict[str, float] | None]:
        if not self.points:
            return None, None
        return self.points[0], self.points[-1]


@dataclass
class Sheet:
    uuid: str
    title: str
    schematic_uuid: str
    schematic_name: str | None
    board_uuid: str | None
    file: str | None             # 相对工程根的路径
    doc_types: list[str] = field(default_factory=list)   # 该文件里出现的文档类型
    component_count: int = 0
    netlabel_count: int = 0
    wire_count: int = 0


@dataclass
class Project:
    name: str
    file: str
    format: str | None           # "folder" 表示 .eprj3
    boards: list[dict[str, Any]] = field(default_factory=list)
    pcbs: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Snapshot:
    """一份工程的 IR 快照，差分引擎的输入单元。"""

    project: Project
    sheets: list[Sheet] = field(default_factory=list)
    components: list[Component] = field(default_factory=list)
    netlabels: list[NetLabel] = field(default_factory=list)
    wires: list[Wire] = field(default_factory=list)
    # 引擎路径：由网表导出的连通性真值；文本路径下为空，差分引擎需按「连通性未知」处理
    nets: list[dict[str, Any]] = field(default_factory=list)
    # 引擎路径才有：网表里出现的器件在文本侧找不到对应器件时记在这里
    netlist_only_refs: list[str] = field(default_factory=list)
    # PCB 侧（IR v0.3）：铜层与走线，形状见 parse/pcb.py
    pcb: Any = None
    source: dict[str, Any] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    schema: str = IR_SCHEMA

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["pcb"] = self.pcb.to_dict() if hasattr(self.pcb, "to_dict") else None
        return data | {"schema": self.schema}

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent, sort_keys=False)

    # 便捷索引
    def components_by_ref(self) -> dict[str, list[Component]]:
        out: dict[str, list[Component]] = {}
        for c in self.components:
            if c.ref:
                out.setdefault(c.ref, []).append(c)
        return out

    def electrical_components(self) -> list[Component]:
        """排除图框/标题栏之后的真实器件。"""
        return [c for c in self.components if not c.drawing]

    def nets_by_name(self) -> dict[str, dict[str, Any]]:
        return {n["name"]: n for n in self.nets}

    def merge_netlist(self, netlist) -> None:
        """把引擎导出的网表并进快照：填 nets，并交叉核对器件位号。

        网表是连通性的唯一真值来源（文本侧的 WIRE/NET 属性只能说明「这根线叫什么」，
        不能说明引脚是否真的接上），因此这一步是 W3 之后所有连通性规则的唯一入口。
        """
        self.nets = [n.to_dict() for n in netlist.nets]
        self.source["netlist"] = {"header": netlist.header, "nets": len(netlist.nets)}
        ir_refs = {c.ref for c in self.electrical_components() if c.ref}
        nl_refs = netlist.refs()
        missing = sorted(nl_refs - ir_refs)
        if missing:
            self.netlist_only_refs = missing
            self.warnings.append(f"网表里有、原理图文本侧找不到的器件：{', '.join(missing)}")
        extra = sorted(ir_refs - nl_refs)
        if extra:
            self.warnings.append(f"原理图文本侧有、网表里没有的器件：{', '.join(extra)}")


