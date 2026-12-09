"""整板体检（audit）：不看变更，只看「这块板子现在有没有硬伤」。

与门禁的分工：
- `gate` 判**这次改动**引入了什么，用于 PR 拦截；
- `audit` 判**当前这一版**的绝对状态，用于周期性巡检、接手别人的工程、量产前自查。

同一块板子在两个入口的结论可以不同：`gate` 对「一直如此」的毛病不吭声，
`audit` 会把它列出来。所以 audit 默认只报告不拦（`--fail-on` 才拦）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from .diff import BLOCK, INFO, WARN
from .model import Snapshot
from .rules import (MIN_TRACK_MIL, MIN_VIA_RING_MIL, Finding, GateReport, caps_on_net, component_kind,
                    is_ground_net, is_power_net)

AuditFn = Callable[[Snapshot], list[Finding]]

AUDIT_RULES: list[tuple[str, str, AuditFn]] = []


def audit_rule(rule_id: str, title: str):
    def deco(fn: AuditFn) -> AuditFn:
        AUDIT_RULES.append((rule_id, title, fn))
        return fn
    return deco


@audit_rule("A001", "电源网络必须有去耦电容")
def a001_decoupling(snap: Snapshot) -> list[Finding]:
    out = []
    names = sorted({n["name"] for n in snap.nets if is_power_net(n["name"]) or is_ground_net(n["name"])})
    for name in names:
        net = next(n for n in snap.nets if n["name"] == name)
        pins = [p for p in net.get("pins", []) if p.get("ref")]
        if not pins:
            continue
        by_ref = {c.ref: c for c in snap.electrical_components() if c.ref}
        non_cap = [p["ref"] for p in pins if component_kind(by_ref[p["ref"]]) != "cap" and p["ref"] in by_ref]
        caps = caps_on_net(snap, name)
        if caps:
            continue
        out.append(
            Finding(
                "A001", WARN, f"{name} 无去耦电容",
                f"{name} 上挂了 {', '.join(sorted(set(non_cap))) or '器件'}，但没有一个电容做旁路。"
                + ("地网络本该汇聚所有去耦回流。" if is_ground_net(name) else ""),
                [], [name],
            )
        )
    return out


@audit_rule("A002", "位号不得重复")
def a002_dup_ref(snap: Snapshot) -> list[Finding]:
    seen: dict[str, int] = {}
    for c in snap.electrical_components():
        if c.ref:
            seen[c.ref] = seen.get(c.ref, 0) + 1
    dups = sorted(r for r, n in seen.items() if n > 1)
    if not dups:
        return []
    return [Finding("A002", BLOCK, "位号重复", f"重复位号：{', '.join(dups)}。", [], dups)]


@audit_rule("A003", "电气器件必须有值")
def a003_missing_value(snap: Snapshot) -> list[Finding]:
    out = []
    for c in snap.electrical_components():
        if (c.value or "").strip():
            continue
        out.append(
            Finding(
                "A003", WARN, f"{c.ref or c.id} 缺值",
                f"{c.ref or c.id}（{c.symbol_name or '未知符号'}）没有值字段，BOM 与贴片都会缺规格。",
                [], [c.ref or c.id],
            )
        )
    return out


@audit_rule("A004", "导线必须归属网络")
def a004_wire_without_net(snap: Snapshot) -> list[Finding]:
    orphans = [w.id for w in snap.wires if not (w.net or "").strip()]
    if not orphans:
        return []
    return [
        Finding("A004", WARN, "导线未命名网络",
                f"{len(orphans)} 段导线没有网络名（{', '.join(orphans[:5])}{' …' if len(orphans) > 5 else ''}），"
                "在网表里会并成无名网络或直接丢失。", [], orphans[:5])
    ]


@audit_rule("A005", "网表必须与原理图同版")
def a005_netlist_mismatch(snap: Snapshot) -> list[Finding]:
    if snap.netlist_only_refs:
        return [
            Finding("A005", BLOCK, "网表与原理图不同版",
                    f"网表里出现原理图没有的器件：{', '.join(snap.netlist_only_refs)}。",
                    [], snap.netlist_only_refs)
        ]
    return []


@audit_rule("A006", "走线宽度不得低于工艺下限")
def a006_track_width(snap: Snapshot) -> list[Finding]:
    if snap.pcb is None or not snap.pcb.tracks:
        return []
    thin = [t for t in snap.pcb.tracks if t.width_mil < MIN_TRACK_MIL]
    if not thin:
        return []
    detail = "、".join(f"{t.net or '(无名)'} L{t.layer_id} {t.width_mil:g}mil" for t in thin[:5])
    return [
        Finding("A006", WARN, "走线低于工艺下限",
                f"{len(thin)} 条走线宽度小于 {MIN_TRACK_MIL:g} mil（{detail}"
                f"{' …' if len(thin) > 5 else ''}），嘉立创常规工艺做不出来或需加价。",
                [], [t.id for t in thin[:5]])
    ]


@audit_rule("A007", "原理图网络在 PCB 上必须有走线")
def a007_unrouted_net(snap: Snapshot) -> list[Finding]:
    """只在 PCB 已经开始布线（≥1 条走线）时判，避免空 PCB 的工程被刷屏。"""
    if snap.pcb is None or not snap.pcb.tracks:
        return []
    routed = set(snap.pcb.tracks_by_net())
    schematic_nets = {n["name"] for n in snap.nets if n.get("name")}
    missing = sorted(schematic_nets - routed)
    if not missing:
        return []
    return [
        Finding("A007", WARN, "网络未布线",
                f"原理图里有、PCB 上没有走线的网络：{', '.join(missing)}。"
                "确认是未布完还是漏同步。",
                [], missing)
    ]


@audit_rule("A008", "过孔环宽不得低于工艺下限")
def a008_via_ring(snap: Snapshot) -> list[Finding]:
    if snap.pcb is None or not snap.pcb.vias:
        return []
    thin = [v for v in snap.pcb.vias if v.ring_mil < MIN_VIA_RING_MIL]
    if not thin:
        return []
    detail = "、".join(f"{v.net or '(无)'} 孔径{v.hole_mil:g}/外径{v.diameter_mil:g}（环宽 {v.ring_mil:g}mil）"
                      for v in thin[:5])
    return [
        Finding("A008", WARN, "过孔环宽不足",
                f"{len(thin)} 个过孔环宽小于 {MIN_VIA_RING_MIL:g} mil（{detail}"
                f"{' …' if len(thin) > 5 else ''}），打样时焊环容易断裂。",
                [], [v.id for v in thin[:5]])
    ]


@audit_rule("A009", "覆铜网络必须在原理图里存在")
def a009_pour_net(snap: Snapshot) -> list[Finding]:
    if snap.pcb is None or not snap.pcb.pours:
        return []
    schematic_nets = {n["name"] for n in snap.nets if n.get("name")}
    if not schematic_nets:           # 没并网表时无法判，不假装通过
        return []
    out = []
    for p in snap.pcb.pours:
        if p.net and p.net not in schematic_nets:
            out.append(Finding("A009", WARN, "覆铜网络不存在",
                               f"覆铜 {p.name or '(无名)'} L{p.layer_id} 挂的网络 {p.net} 在原理图里找不到，"
                               "可能是改了网络名却没重新铺铜。",
                               [], [p.id]))
    return out


@audit_rule("A010", "焊盘必须归属网络")
def a010_pad_net(snap: Snapshot) -> list[Finding]:
    if snap.pcb is None or not snap.pcb.pads:
        return []
    floating = [p for p in snap.pcb.pads if not p.net]
    if not floating:
        return []
    return [
        Finding("A010", WARN, "焊盘未挂网络",
                f"{len(floating)} 个焊盘没有网络（"
                + "、".join(f"{p.number}@L{p.layer_id}" for p in floating[:5]) + "），不会被连通性检查覆盖。",
                [], [p.id for p in floating[:5]])
    ]


def audit_snapshot(snap: Snapshot) -> GateReport:
    report = GateReport(schema="boardgate-audit/0.1")
    for _id, _title, fn in AUDIT_RULES:
        report.findings.extend(fn(snap))
    order = {BLOCK: 0, WARN: 1, INFO: 2}
    report.findings.sort(key=lambda f: (order[f.severity], f.rule_id))
    return report


def audit_to_dict(report: GateReport, snap: Snapshot) -> dict[str, Any]:
    data = report.to_dict()
    data["audited"] = {
        "sheets": len(snap.sheets),
        "electrical_components": len(snap.electrical_components()),
        "nets": len(snap.nets),
        "wires": len(snap.wires),
    }
    return data


