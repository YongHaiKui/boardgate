"""规则引擎：把差分事件翻译成「该不该拦」的判定。

分工（README 里写死的那条）：
- 差分只负责「改了什么」，事实、可复现；
- 规则负责「这算不算问题」，全部确定性、无模型参与；
- AI 只负责把这些判定叙述成人话，不参与判定。

规则只判**变更**，不做整板体检：PR 门禁要看的是「这次改动引入了什么」，
不是「这块板子自古以来的全部毛病」。需要体检时另走 `--audit`（后续）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

from .diff import BLOCK, INFO, WARN, ChangeEvent, DiffResult
from .model import Component, Snapshot

POWER_NET_HINTS = ("VCC", "VDD", "VBAT", "VBUS", "3V3", "5V", "12V", "1V8", "2V5")
GROUND_NET_HINTS = ("GND", "AGND", "DGND", "VSS")
_POWER_NET_RE = re.compile(r"^[+-]?\d+V\d*$")


def is_power_net(name: str) -> bool:
    up = name.upper()
    if up in GROUND_NET_HINTS:
        return False
    return any(h in up for h in POWER_NET_HINTS) or bool(_POWER_NET_RE.match(up))


def is_ground_net(name: str) -> bool:
    return name.upper() in GROUND_NET_HINTS


def component_kind(c: Component) -> str:
    """粗分类，仅用于规则判定：cap / res / other。

    依据符号名与值文本，不用库分类（离线文本里拿不到官方器件类别）。
    """
    sym = (c.symbol_name or "").lower()
    val = (c.value or "").strip().lower()
    if "cap" in sym or "电容" in (c.symbol_name or ""):
        return "cap"
    if val.endswith("f") and any(ch.isdigit() for ch in val):
        return "cap"
    if "res" in sym or "电阻" in (c.symbol_name or ""):
        return "res"
    if (val.endswith("ω") or val.endswith("r")) and any(ch.isdigit() for ch in val):
        return "res"
    return "other"


def caps_on_net(snapshot: Snapshot, net_name: str) -> list[str]:
    net = next((n for n in snapshot.nets if n["name"] == net_name), None)
    if not net:
        return []
    refs = {p["ref"] for p in net.get("pins", []) if p.get("ref")}
    by_ref = {c.ref: c for c in snapshot.electrical_components() if c.ref}
    return sorted(r for r in refs if r in by_ref and component_kind(by_ref[r]) == "cap")


@dataclass
class Finding:
    rule_id: str
    severity: str
    title: str
    detail: str
    events: list[str] = field(default_factory=list)   # 关联的差分事件 kind
    keys: list[str] = field(default_factory=list)     # 关联对象键

    def to_dict(self) -> dict[str, Any]:
        return {
            "rule": self.rule_id,
            "severity": self.severity,
            "title": self.title,
            "detail": self.detail,
            "events": self.events,
            "objects": self.keys,
        }


@dataclass
class RuleContext:
    old: Snapshot
    new: Snapshot
    diff: DiffResult
    bom_diff: Any = None   # BomDiffResult | None

    def events(self, *kinds: str) -> list[ChangeEvent]:
        return [e for e in self.diff.events if e.kind in kinds]


RuleFn = Callable[[RuleContext], list[Finding]]

RULES: list[tuple[str, str, RuleFn]] = []


def rule(rule_id: str, title: str):
    def deco(fn: RuleFn) -> RuleFn:
        RULES.append((rule_id, title, fn))
        return fn
    return deco


# ---------------------------------------------------------------- 规则


@rule("R001", "禁止在合并中删除器件")
def rule_component_removed(ctx: RuleContext) -> list[Finding]:
    out = []
    for e in ctx.events("component_removed"):
        out.append(
            Finding(
                "R001", BLOCK, "删除器件",
                f"{e.summary}；器件身份（Unique ID）随删除销毁，PCB 关联会断，需走 replace 而非 remove + add。",
                ["component_removed"], [e.object_key],
            )
        )
    return out


@rule("R002", "电源/地网络去耦不得清空")
def rule_decoupling(ctx: RuleContext) -> list[Finding]:
    out = []
    touched = set()
    for e in ctx.events("net_pins_changed", "net_removed"):
        touched.add(e.object_key)
    for name in sorted(touched):
        if not (is_power_net(name) or is_ground_net(name)):
            continue
        before = caps_on_net(ctx.old, name)
        after = caps_on_net(ctx.new, name)
        if len(before) == 0 and len(after) == 0:
            continue
        if len(after) == 0:
            out.append(
                Finding(
                    "R002", BLOCK, f"{name} 去耦被清空",
                    f"{name} 上的去耦电容 {', '.join(before)} 全部消失（{len(before)} → 0），"
                    "电源阻抗在该节点失去旁路，需确认是否有意为之。",
                    ["net_pins_changed", "net_removed"], [name],
                )
            )
        elif len(after) < len(before):
            out.append(
                Finding(
                    "R002", WARN, f"{name} 去耦电容减少",
                    f"{name} 去耦电容 {len(before)} → {len(after)}（{'、'.join(before)} → {'、'.join(after) or '无'}）。",
                    ["net_pins_changed"], [name],
                )
            )
    return out


@rule("R003", "无源器件值变更需复核")
def rule_value_change(ctx: RuleContext) -> list[Finding]:
    out = []
    for e in ctx.events("component_modified"):
        if "value" not in (e.before or {}):
            continue
        ref = e.summary.split(" ")[0]
        comp = next((c for c in ctx.new.electrical_components() if c.ref == ref), None)
        kind = component_kind(comp) if comp else "other"
        sev = WARN if kind in ("cap", "res") else INFO
        out.append(
            Finding(
                "R003", sev, f"{ref} 值变更",
                f"{e.summary}；{'影响阻抗/时间常数，需复核并同步 BOM 与丝印' if kind in ('cap', 'res') else '需确认规格书与 BOM 一致'}。",
                ["component_modified"], [e.object_key],
            )
        )
    return out


@rule("R004", "封装变更需同步钢网与 BOM")
def rule_footprint_change(ctx: RuleContext) -> list[Finding]:
    out = []
    for e in ctx.events("component_modified"):
        if "footprint_name" not in (e.before or {}):
            continue
        out.append(
            Finding(
                "R004", WARN, "封装变更",
                f"{e.summary}；封装改动会影响钢网开孔与贴装，务必确认 PCB 已同步。",
                ["component_modified"], [e.object_key],
            )
        )
    return out


@rule("R005", "网络改名要同步固件与丝印")
def rule_net_renamed(ctx: RuleContext) -> list[Finding]:
    out = []
    for e in ctx.events("net_renamed"):
        out.append(
            Finding(
                "R005", WARN, "网络改名",
                f"{e.summary}；固件宏、测试点与丝印标注若引用旧名会静默失配。",
                ["net_renamed"], [e.object_key],
            )
        )
    for e in ctx.events("net_removed"):
        out.append(
            Finding(
                "R005", WARN, "网络被删除",
                f"{e.summary}；确认不是误删网标导致的悬空。",
                ["net_removed"], [e.object_key],
            )
        )
    return out


@rule("R006", "网表必须与原理图同版")
def rule_netlist_stale(ctx: RuleContext) -> list[Finding]:
    out = []
    if ctx.new.netlist_only_refs:
        out.append(
            Finding(
                "R006", BLOCK, "网表与原理图不是同一版",
                f"网表里出现原理图中不存在的器件：{', '.join(ctx.new.netlist_only_refs)}。"
                "合并前必须重新导出网表，否则门禁判定基于错误的连通性。",
                [], ctx.new.netlist_only_refs,
            )
        )
    elif not ctx.old.nets or not ctx.new.nets:
        out.append(
            Finding(
                "R006", INFO, "连通性未比对",
                "有一侧缺网表，本次跳过全部网络类判定（降级 skipped，不默认通过）。",
                ["connectivity_unavailable"], [],
            )
        )
    return out


@rule("R007", "引脚不得悬空")
def rule_pin_disconnected(ctx: RuleContext) -> list[Finding]:
    return [
        Finding("R007", WARN, "引脚悬空", f"{e.summary}；确认是刻意 NC 还是漏连。",
                ["pin_disconnected"], [e.object_key])
        for e in ctx.events("pin_disconnected")
    ]


@rule("R008", "位号不得重复")
def rule_duplicate_designator(ctx: RuleContext) -> list[Finding]:
    seen: dict[str, int] = {}
    for c in ctx.new.electrical_components():
        if c.ref:
            seen[c.ref] = seen.get(c.ref, 0) + 1
    dups = sorted(ref for ref, n in seen.items() if n > 1)
    if not dups:
        return []
    return [
        Finding("R008", BLOCK, "位号重复", f"新版工程存在重复位号：{', '.join(dups)}。", ["component_added"], dups)
    ]


@rule("R009", "BOM 必须跟着工程一起改")
def rule_bom_drift(ctx: RuleContext) -> list[Finding]:
    if ctx.bom_diff is None:
        return []
    out = []
    for e in ctx.bom_diff.events:
        if e.kind == "bom_part_removed":
            out.append(Finding("R009", WARN, "BOM 少了料", f"{e.summary}；确认是删除还是漏导。",
                               ["bom_part_removed"], [e.key]))
        elif e.kind == "bom_spec_changed":
            out.append(Finding("R009", WARN, "BOM 规格变了", f"{e.summary}；采购与贴片必须同步新规格。",
                               ["bom_spec_changed"], [e.key]))
        elif e.kind == "bom_part_added":
            out.append(Finding("R009", INFO, "BOM 新增料", f"{e.summary}。", ["bom_part_added"], [e.key]))
    return out


MIN_TRACK_MIL = 6.0   # 嘉立创常规工艺最小线宽（2 层板 1oz 铜）


@rule("R010", "走线不得改细到工艺下限以下")
def rule_track_width(ctx: RuleContext) -> list[Finding]:
    out = []
    for e in ctx.events("pcb_track_width_changed"):
        before, after = e.before, e.after
        if isinstance(before, (int, float)) and isinstance(after, (int, float)) and after < before:
            violated = after < MIN_TRACK_MIL
            out.append(
                Finding(
                    "R010", BLOCK if violated else WARN,
                    "走线改细" + ("到工艺下限以下" if violated else ""),
                    f"{e.summary}；线宽变细会抬升电流密度与阻抗，需确认载流与工艺余量。",
                    ["pcb_track_width_changed"], [e.object_key],
                )
            )
    return out


@rule("R011", "铜层数变化要重报打样")
def rule_copper_layers(ctx: RuleContext) -> list[Finding]:
    return [
        Finding("R011", WARN, "铜层数变化",
                f"{e.summary}；层数变更会让打样报价与叠层参数整体失效。",
                ["pcb_copper_layers_changed"], [e.object_key])
        for e in ctx.events("pcb_copper_layers_changed")
    ]


MIN_VIA_RING_MIL = 5.0   # 过孔环宽下限（嘉立创常规工艺约 0.13mm）


@rule("R012", "过孔环宽不得低于工艺下限")
def rule_via_ring(ctx: RuleContext) -> list[Finding]:
    out = []
    for e in ctx.events("pcb_via_size_changed"):
        ring = (e.after or {}).get("ring_mil")
        if isinstance(ring, (int, float)) and ring < MIN_VIA_RING_MIL:
            out.append(
                Finding("R012", BLOCK, "过孔环宽不足",
                        f"{e.summary}；环宽低于 {MIN_VIA_RING_MIL:g} mil 时打样做不出可靠焊环，改小过孔要重新算载流与工艺余量。",
                        ["pcb_via_size_changed"], [e.object_key])
            )
        else:
            out.append(
                Finding("R012", WARN, "过孔尺寸变更",
                        f"{e.summary}；孔壁与环宽变化会影响载流与阻抗，需回确认。",
                        ["pcb_via_size_changed"], [e.object_key])
            )
    for e in ctx.events("pcb_via_added"):
        ring = (e.after or {}).get("ring_mil")
        if isinstance(ring, (int, float)) and ring < MIN_VIA_RING_MIL:
            out.append(
                Finding("R012", BLOCK, "新增过孔环宽不足",
                        f"{e.summary}；环宽低于 {MIN_VIA_RING_MIL:g} mil，打样做不出可靠焊环。",
                        ["pcb_via_added"], [e.object_key])
            )
    return out


@rule("R013", "铺铜变更要复核回流")
def rule_pour(ctx: RuleContext) -> list[Finding]:
    out = []
    for e in ctx.events("pcb_pour_removed"):
        out.append(
            Finding("R013", WARN, "覆铜被删除",
                    f"{e.summary}；地平面少一块会改变回流路径与屏蔽效果，确认是重构还是误删。",
                    ["pcb_pour_removed"], [e.object_key])
        )
    for e in ctx.events("pcb_pour_net_changed", "pcb_pour_layer_changed"):
        out.append(
            Finding("R013", WARN, "覆铜归属变更",
                    f"{e.summary}；覆铜换了网络或层，等于地平面整体挪位。",
                    [e.kind], [e.object_key])
        )
    return out


# ---------------------------------------------------------------- 汇总


@dataclass
class GateReport:
    findings: list[Finding] = field(default_factory=list)
    diff: DiffResult | None = None
    schema: str = "boardgate-gate/0.1"

    @property
    def blocked(self) -> bool:
        return any(f.severity == BLOCK for f in self.findings)

    def counts(self) -> dict[str, int]:
        out = {BLOCK: 0, WARN: 0, INFO: 0}
        for f in self.findings:
            out[f.severity] = out.get(f.severity, 0) + 1
        return out

    def verdict(self) -> str:
        return "block" if self.blocked else ("warn" if self.counts()[WARN] else "pass")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "verdict": self.verdict(),
            "counts": self.counts(),
            "findings": [f.to_dict() for f in self.findings],
            "diff_summary": self.diff.to_dict()["summary"] if self.diff else None,
            "notes": self.diff.notes if self.diff else [],
        }

    def markdown(self, title: str = "设计门禁 · BoardGate") -> str:
        counts = self.counts()
        icon = "🔴" if self.blocked else ("🟡" if counts[WARN] else "🟢")
        lines = [f"## {icon} {title}：{counts[BLOCK]} 阻断 / {counts[WARN]} 警告 / {counts[INFO]} 提示", ""]
        for label, sev in (("阻断", BLOCK), ("警告", WARN), ("提示", INFO)):
            items = [f for f in self.findings if f.severity == sev]
            if not items:
                continue
            lines.append(f"**{label}**")
            for f in items:
                lines.append(f"- `{f.rule_id}` **{f.title}**：{f.detail}")
            lines.append("")
        if self.diff and self.diff.notes:
            lines.append("**未比对**")
            for n in self.diff.notes:
                lines.append(f"- {n}")
            lines.append("")
        lines.append(f"_判定由确定性规则产出，模型不参与；结论可复现。verdict = `{self.verdict()}`_")
        return "\n".join(lines)


def run_rules(old: Snapshot, new: Snapshot, diff: DiffResult, bom_diff: Any = None) -> GateReport:
    ctx = RuleContext(old=old, new=new, diff=diff, bom_diff=bom_diff)
    report = GateReport(diff=diff)
    for _id, _title, fn in RULES:
        report.findings.extend(fn(ctx))
    order = {BLOCK: 0, WARN: 1, INFO: 2}
    report.findings.sort(key=lambda f: (order[f.severity], f.rule_id))
    return report

