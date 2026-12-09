"""差分引擎：两份 IR 快照 → 语义化变更事件。

设计原则（写进 README 的那条，这里落实）：
1. 只比确定性事实：位号、值、封装、器件引用、网络名与引脚归属。坐标/颜色/换行不进事件。
2. 稳定键优先复用 IR 里的定义：器件 = 图页 uuid + 图元 id；网络 = 网络名。
   图元 id 在某些编辑路径下会变（删除后重建、另存），因此额外做一层「按位号重新配对」，
   把「同一位号换了 id」识别为 `component_reidentified`，而不是一条删除 + 一条新增。
3. 连通性（网络与引脚归属）只有两边都带网表时才能比；缺一边就发一条 `connectivity_unavailable`
   并跳过网络类事件 —— 宁可少判，不可误判。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field, asdict
import re
from typing import Any, Iterable

from .model import Component, Snapshot

DIFF_SCHEMA = "boardgate-diff/0.1"

# 事件严重度：block = 应阻断合并；warn = 需人工确认；info = 只做记录
BLOCK = "block"
WARN = "warn"
INFO = "info"

SEVERITY_ORDER = {BLOCK: 0, WARN: 1, INFO: 2}

# 规则/门禁层会关注的「电气身份字段」；attrs 全量变化不算修改（图框、模板字段天天变）
IDENTITY_FIELDS = ("ref", "value", "device_uuid", "footprint_name", "part_id")
# 允许「一边缺省」的字段：客户端改值时会顺带把整张业务属性表写实（库默认封装/3D 模型被物化），
# 这类字段一边是 None 时无法判断是不是真变更，只能记为未比对
OPTIONAL_FIELDS = ("device_uuid", "footprint_name")

FIELD_LABELS = {
    "ref": "位号",
    "value": "值",
    "device_uuid": "器件引用",
    "footprint_name": "封装",
    "part_id": "符号部件",
}


@dataclass
class ChangeEvent:
    kind: str
    severity: str
    object_key: str
    summary: str
    before: Any = None
    after: Any = None
    evidence: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        return {k: v for k, v in d.items() if v is not None or k in ("kind", "severity", "object_key", "summary")}


@dataclass
class DiffResult:
    events: list[ChangeEvent] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    old_source: dict[str, Any] = field(default_factory=dict)
    new_source: dict[str, Any] = field(default_factory=dict)
    schema: str = DIFF_SCHEMA

    def by_severity(self, severity: str) -> list[ChangeEvent]:
        return [e for e in self.events if e.severity == severity]

    def counts(self) -> dict[str, int]:
        out = {BLOCK: 0, WARN: 0, INFO: 0}
        for e in self.events:
            out[e.severity] = out.get(e.severity, 0) + 1
        return out

    def kinds(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for e in self.events:
            out[e.kind] = out.get(e.kind, 0) + 1
        return out

    def sorted_events(self) -> list[ChangeEvent]:
        return sorted(self.events, key=lambda e: (SEVERITY_ORDER.get(e.severity, 9), e.kind, e.object_key))

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": self.schema,
            "old": self.old_source,
            "new": self.new_source,
            "summary": {"counts": self.counts(), "kinds": self.kinds()},
            "notes": self.notes,
            "events": [e.to_dict() for e in self.sorted_events()],
            "changes": len(self.events),
        }

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    def markdown(self) -> str:
        counts = self.counts()
        head = f"设计变更：{counts[BLOCK]} 阻断 / {counts[WARN]} 警告 / {counts[INFO]} 记录"
        lines = [head]
        for label, sev in (("阻断", BLOCK), ("警告", WARN), ("记录", INFO)):
            items = self.by_severity(sev)
            if not items:
                continue
            lines.append(f"\n**{label}**")
            for e in items:
                lines.append(f"- {e.summary}")
        if self.notes:
            lines.append("\n**未比对**")
            for n in self.notes:
                lines.append(f"- {n}")
        return "\n".join(lines)


def _pin_set(net: dict[str, Any]) -> frozenset[str]:
    return frozenset(f"{p['ref']}-{p['pin']}" for p in net.get("pins", []) if p.get("ref") and p.get("pin"))


PART_SUFFIX_RE = re.compile(r"\.[0-9]+$")


def _base_ref(designator: str | None) -> str | None:
    """多部件位号 R1.1 → R1，用于跨版本配对。"""
    if not designator:
        return None
    return PART_SUFFIX_RE.sub("", designator)


def _pin_keys_of_ref(net: dict[str, Any], ref: str) -> set[str]:
    return {f"{p['ref']}-{p['pin']}" for p in net.get("pins", []) if p.get("ref") == ref}


def _net_owner_of_pin(nets: Iterable[dict[str, Any]], pin_key: str) -> str | None:
    for net in nets:
        if pin_key in _pin_set(net):
            return net.get("name")
    return None


def diff_snapshots(old: Snapshot, new: Snapshot) -> DiffResult:
    result = DiffResult(
        old_source=dict(old.source, project=old.project.name),
        new_source=dict(new.source, project=new.project.name),
    )

    _diff_sheets(old, new, result)
    _diff_components(old, new, result)
    _diff_nets(old, new, result)
    _diff_pcb(old, new, result)
    return result


def _diff_pcb(old: Snapshot, new: Snapshot, result: DiffResult) -> None:
    """PCB 侧：铜层数与走线。走线以几何为身份（同一位置改线宽 = 同一条线）。"""
    old_pcb, new_pcb = old.pcb, new.pcb
    if old_pcb is None and new_pcb is None:
        return
    if old_pcb is None or new_pcb is None:
        result.notes.append("有一侧没有 PCB 文件，PCB 类判定跳过")
        return

    old_layers = len(old_pcb.in_use_copper())
    new_layers = len(new_pcb.in_use_copper())
    if old_layers != new_layers:
        result.events.append(
            ChangeEvent("pcb_copper_layers_changed", WARN, "layers",
                        f"铜层数 {old_layers} → {new_layers}（打样价格与叠层都要重报）",
                        before=old_layers, after=new_layers)
        )

    old_map = {t.geometry_key: t for t in old_pcb.tracks}
    new_map = {t.geometry_key: t for t in new_pcb.tracks}
    for key in sorted(set(new_map) - set(old_map), key=str):
        t = new_map[key]
        result.events.append(
            ChangeEvent("pcb_track_added", INFO, t.id,
                        f"新增走线 {t.net or '(无名)'} L{t.layer_id} 宽度 {t.width_mil:g} mil",
                        after={"net": t.net, "layer": t.layer_id, "width": t.width_mil})
        )
    for key in sorted(set(old_map) - set(new_map), key=str):
        t = old_map[key]
        result.events.append(
            ChangeEvent("pcb_track_removed", WARN, t.id,
                        f"删除走线 {t.net or '(无名)'} L{t.layer_id} 宽度 {t.width_mil:g} mil",
                        before={"net": t.net, "layer": t.layer_id, "width": t.width_mil})
        )
    for key in sorted(set(old_map) & set(new_map), key=str):
        a, b = old_map[key], new_map[key]
        if a.width_mil != b.width_mil:
            result.events.append(
                ChangeEvent("pcb_track_width_changed", WARN, b.id,
                            f"走线 {b.net or '(无名)'} L{b.layer_id} 宽度 {a.width_mil:g} → {b.width_mil:g} mil",
                            before=a.width_mil, after=b.width_mil)
            )

    _diff_pads(old_pcb, new_pcb, result)
    _diff_vias(old_pcb, new_pcb, result)
    _diff_pours(old_pcb, new_pcb, result)


def _index(items, key_fn):
    """同键重复时（例如同一编号的焊盘出现在不同层被合并）按坐标追加后缀，保证键唯一。"""
    out: dict[str, Any] = {}
    for it in items:
        k = key_fn(it)
        if k in out:
            k = f"{k}#{getattr(it, 'x', '')},{getattr(it, 'y', '')}"
        out[k] = it
    return out


def _diff_pads(old_pcb, new_pcb, result: DiffResult) -> None:
    old_map = _index(old_pcb.pads, lambda p: p.key)
    new_map = _index(new_pcb.pads, lambda p: p.key)
    for key in sorted(set(new_map) - set(old_map)):
        p = new_map[key]
        result.events.append(
            ChangeEvent("pcb_pad_added", INFO, p.id,
                        f"新增焊盘 {p.number} L{p.layer_id} 网络 {p.net or '(无)'}",
                        after={"number": p.number, "layer": p.layer_id, "net": p.net})
        )
    for key in sorted(set(old_map) - set(new_map)):
        p = old_map[key]
        result.events.append(
            ChangeEvent("pcb_pad_removed", WARN, p.id,
                        f"删除焊盘 {p.number} L{p.layer_id}（原网络 {p.net or '(无)'}）",
                        before={"number": p.number, "layer": p.layer_id, "net": p.net})
        )
    for key in sorted(set(old_map) & set(new_map)):
        a, b = old_map[key], new_map[key]
        if a.net != b.net:
            result.events.append(
                ChangeEvent("pcb_pad_net_changed", WARN, b.id,
                            f"焊盘 {b.number} L{b.layer_id} 网络 {a.net or '(无)'} → {b.net or '(无)'}",
                            before=a.net, after=b.net)
            )


def _diff_vias(old_pcb, new_pcb, result: DiffResult) -> None:
    old_map = _index(old_pcb.vias, lambda v: str((v.net, v.x, v.y)))
    new_map = _index(new_pcb.vias, lambda v: str((v.net, v.x, v.y)))
    for key in sorted(set(new_map) - set(old_map)):
        v = new_map[key]
        result.events.append(
            ChangeEvent("pcb_via_added", INFO, v.id,
                        f"新增过孔 {v.net or '(无)'} 孔径 {v.hole_mil:g} / 外径 {v.diameter_mil:g} mil（环宽 {v.ring_mil:g} mil）",
                        after={"net": v.net, "hole_mil": v.hole_mil, "diameter_mil": v.diameter_mil,
                               "ring_mil": v.ring_mil})
        )
    for key in sorted(set(old_map) - set(new_map)):
        v = old_map[key]
        result.events.append(
            ChangeEvent("pcb_via_removed", WARN, v.id,
                        f"删除过孔 {v.net or '(无)'} 孔径 {v.hole_mil:g} / 外径 {v.diameter_mil:g} mil",
                        before={"net": v.net, "hole_mil": v.hole_mil, "diameter_mil": v.diameter_mil})
        )
    for key in sorted(set(old_map) & set(new_map)):
        a, b = old_map[key], new_map[key]
        if (a.hole_mil, a.diameter_mil) != (b.hole_mil, b.diameter_mil):
            result.events.append(
                ChangeEvent("pcb_via_size_changed", WARN, b.id,
                            f"过孔 {b.net or '(无)'} 孔径 {a.hole_mil:g}→{b.hole_mil:g} / 外径 "
                            f"{a.diameter_mil:g}→{b.diameter_mil:g} mil（环宽 {a.ring_mil:g} → {b.ring_mil:g} mil）",
                            before={"hole_mil": a.hole_mil, "diameter_mil": a.diameter_mil, "ring_mil": a.ring_mil},
                            after={"hole_mil": b.hole_mil, "diameter_mil": b.diameter_mil, "ring_mil": b.ring_mil})
            )


def _diff_pours(old_pcb, new_pcb, result: DiffResult) -> None:
    old_map = _index(old_pcb.pours, lambda p: p.key)
    new_map = _index(new_pcb.pours, lambda p: p.key)
    for key in sorted(set(new_map) - set(old_map)):
        p = new_map[key]
        result.events.append(
            ChangeEvent("pcb_pour_added", INFO, p.id,
                        f"新增覆铜 {p.name or '(无名)'} L{p.layer_id} 网络 {p.net or '(无)'}",
                        after={"name": p.name, "layer": p.layer_id, "net": p.net})
        )
    for key in sorted(set(old_map) - set(new_map)):
        p = old_map[key]
        result.events.append(
            ChangeEvent("pcb_pour_removed", WARN, p.id,
                        f"删除覆铜 {p.name or '(无名)'} L{p.layer_id}（原网络 {p.net or '(无)'}）",
                        before={"name": p.name, "layer": p.layer_id, "net": p.net})
        )
    for key in sorted(set(old_map) & set(new_map)):
        a, b = old_map[key], new_map[key]
        if a.net != b.net:
            result.events.append(
                ChangeEvent("pcb_pour_net_changed", WARN, b.id,
                            f"覆铜 {b.name or '(无名)'} 网络 {a.net or '(无)'} → {b.net or '(无)'}",
                            before=a.net, after=b.net)
            )
        if a.layer_id != b.layer_id:
            result.events.append(
                ChangeEvent("pcb_pour_layer_changed", WARN, b.id,
                            f"覆铜 {b.name or '(无名)'} 层 L{a.layer_id} → L{b.layer_id}",
                            before=a.layer_id, after=b.layer_id)
            )
        if a.fill_method != b.fill_method:
            result.events.append(
                ChangeEvent("pcb_pour_fill_changed", INFO, b.id,
                            f"覆铜 {b.name or '(无名)'} 填充方式 {a.fill_method or '(空)'} → {b.fill_method or '(空)'}",
                            before=a.fill_method, after=b.fill_method)
            )


def _diff_sheets(old: Snapshot, new: Snapshot, result: DiffResult) -> None:
    old_sheets = {s.uuid: s for s in old.sheets}
    new_sheets = {s.uuid: s for s in new.sheets}
    for uuid in sorted(set(new_sheets) - set(old_sheets)):
        s = new_sheets[uuid]
        result.events.append(
            ChangeEvent("sheet_added", INFO, uuid, f"新增图页 {s.schematic_name or '?'}/{s.title}", after=s.title)
        )
    for uuid in sorted(set(old_sheets) - set(new_sheets)):
        s = old_sheets[uuid]
        result.events.append(
            ChangeEvent("sheet_removed", WARN, uuid, f"删除图页 {s.schematic_name or '?'}/{s.title}（{s.component_count} 器件）",
                        before=s.title)
        )


def _comparable(c: Component) -> bool:
    return not c.drawing


def _diff_components(old: Snapshot, new: Snapshot, result: DiffResult) -> None:
    old_c = {c.key: c for c in old.components if _comparable(c)}
    new_c = {c.key: c for c in new.components if _comparable(c)}

    matched_keys = set(old_c) & set(new_c)
    for key in sorted(matched_keys):
        a, b = old_c[key], new_c[key]
        changed: dict[str, tuple[Any, Any]] = {}
        unknown: list[str] = []
        for f in IDENTITY_FIELDS:
            va, vb = getattr(a, f), getattr(b, f)
            if va == vb:
                continue
            if f in OPTIONAL_FIELDS and (va is None or vb is None):
                unknown.append(f)
                continue
            changed[f] = (va, vb)
        if a.ref != b.ref and a.ref and b.ref:
            result.events.append(
                ChangeEvent(
                    "component_renamed", WARN, key,
                    f"位号 {a.ref} → {b.ref}",
                    before=a.ref, after=b.ref,
                    evidence={"value": b.value, "footprint": b.footprint_name},
                )
            )
            changed.pop("ref", None)
        if changed:
            desc = "，".join(_field_desc(f, va, vb) for f, (va, vb) in changed.items())
            identity = b.ref or b.id
            result.events.append(
                ChangeEvent(
                    "component_modified", WARN, key,
                    f"{identity} 修改：{desc}",
                    before={f: va for f, (va, _) in changed.items()},
                    after={f: vb for f, (_, vb) in changed.items()},
                    evidence={"footprint": b.footprint_name, "sheet_uuid": b.sheet_uuid},
                )
            )
        if unknown:
            result.notes.append(
                f"{b.ref or b.id} 的{'/'.join(FIELD_LABELS.get(f, f) for f in unknown)}有一侧缺失，未比对"
                "（客户端改值会把整张业务属性表写实，属正常现象）"
            )

    only_old = sorted(set(old_c) - matched_keys)
    only_new = sorted(set(new_c) - matched_keys)

    # 同一位号换了图元 id（删除后重建 / 另存）→ 视为同一器件重新识别，而不是删+增
    old_by_ref = {c.ref: c for c in (old_c[k] for k in only_old) if c.ref}
    new_by_ref = {c.ref: c for c in (new_c[k] for k in only_new) if c.ref}
    reidentified: list[tuple[str, str]] = []
    for ref in sorted(set(old_by_ref) & set(new_by_ref)):
        a, b = old_by_ref[ref], new_by_ref[ref]
        reidentified.append((a.key, b.key))
        result.events.append(
            ChangeEvent(
                "component_reidentified", INFO, ref,
                f"{ref} 图元 id 变化（{a.id} → {b.id}），按位号视为同一器件",
                before=a.id, after=b.id,
                evidence={"value": b.value, "footprint": b.footprint_name},
            )
        )
    only_old = [k for k in only_old if k not in {a for a, _ in reidentified}]
    only_new = [k for k in only_new if k not in {b for _, b in reidentified}]

    for key in only_old:
        c = old_c[key]
        result.events.append(
            ChangeEvent(
                "component_removed", BLOCK, key,
                f"删除器件 {c.ref or c.id}（{c.value or '?'}，{c.footprint_name or '封装未标注'}）",
                before={"ref": c.ref, "value": c.value, "footprint": c.footprint_name},
                evidence={"sheet_uuid": c.sheet_uuid, "symbol": c.symbol_name},
            )
        )
    for key in only_new:
        c = new_c[key]
        result.events.append(
            ChangeEvent(
                "component_added", INFO, key,
                f"新增器件 {c.ref or c.id}（{c.value or '?'}，{c.footprint_name or '封装未标注'}）",
                after={"ref": c.ref, "value": c.value, "footprint": c.footprint_name},
                evidence={"sheet_uuid": c.sheet_uuid, "symbol": c.symbol_name},
            )
        )


def _field_desc(field_name: str, before: Any, after: Any) -> str:
    label = FIELD_LABELS.get(field_name, field_name)
    return f"{label} {before!s} → {after!s}"


def _diff_nets(old: Snapshot, new: Snapshot, result: DiffResult) -> None:
    if not old.nets or not new.nets:
        missing = "旧版" if not old.nets else "新版"
        result.notes.append(f"{missing}缺网表，网络与引脚归属未比对（网络类规则应降级为 skipped）")
        result.events.append(
            ChangeEvent(
                "connectivity_unavailable", INFO, "nets",
                f"{missing}无网表，连通性未比对",
                evidence={"old_nets": len(old.nets), "new_nets": len(new.nets)},
            )
        )
        return

    old_nets = {n["name"]: n for n in old.nets}
    new_nets = {n["name"]: n for n in new.nets}

    removed = sorted(set(old_nets) - set(new_nets))
    added = sorted(set(new_nets) - set(old_nets))

    # 同名但引脚集合变了
    for name in sorted(set(old_nets) & set(new_nets)):
        a, b = _pin_set(old_nets[name]), _pin_set(new_nets[name])
        if a == b:
            continue
        detail = _pin_change_desc(a, b)
        result.events.append(
            ChangeEvent(
                "net_pins_changed", WARN, name,
                f"网络 {name} 引脚变化：{detail}",
                before=sorted(a), after=sorted(b),
            )
        )

    # 改名识别：唯一一个消失网络与唯一一个新增网络引脚集合完全相同
    renamed: set[tuple[str, str]] = set()
    for gone in removed:
        for came in added:
            if _pin_set(old_nets[gone]) == _pin_set(new_nets[came]) and _pin_set(old_nets[gone]):
                renamed.add((gone, came))
                result.events.append(
                    ChangeEvent(
                        "net_renamed", WARN, gone,
                        f"网络 {gone} → {came}（引脚集合不变：{', '.join(sorted(_pin_set(new_nets[came])))}）",
                        before=gone, after=came,
                        evidence={"pins": sorted(_pin_set(new_nets[came]))},
                    )
                )
                break
        else:
            continue
        break
    removed = [n for n in removed if n not in {a for a, _ in renamed}]
    added = [n for n in added if n not in {b for _, b in renamed}]

    for name in removed:
        pins = sorted(_pin_set(old_nets[name]))
        result.events.append(
            ChangeEvent(
                "net_removed", BLOCK, name,
                f"删除网络 {name}（原有引脚 {', '.join(pins) or '无'}）",
                before={"pins": pins},
            )
        )
    for name in added:
        pins = sorted(_pin_set(new_nets[name]))
        result.events.append(
            ChangeEvent(
                "net_added", INFO, name,
                f"新增网络 {name}（引脚 {', '.join(pins) or '无'}）",
                after={"pins": pins},
            )
        )

    # 悬空引脚：之前在某网络里，之后不在任何网络里
    old_pins = {p for n in old.nets for p in _pin_set(n)}
    new_pins = {p for n in new.nets for p in _pin_set(n)}
    for pin in sorted(old_pins - new_pins):
        if pin.split("-")[0] and pin.split("-")[0] in {c.ref for c in new.electrical_components() if c.ref}:
            result.events.append(
                ChangeEvent(
                    "pin_disconnected", WARN, pin,
                    f"引脚 {pin} 不再属于任何网络（器件还在）",
                    before=_net_owner_of_pin(old.nets, pin), after=None,
                )
            )


def _pin_change_desc(before: frozenset[str], after: frozenset[str]) -> str:
    parts = []
    gone = sorted(before - after)
    came = sorted(after - before)
    if gone:
        parts.append("离开 " + ", ".join(gone))
    if came:
        parts.append("加入 " + ", ".join(came))
    return "；".join(parts) or "无变化"
