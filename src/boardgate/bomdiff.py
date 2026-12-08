"""BOM 差分：把两版 BOM 的差异变成事件，喂给规则层。

判据按位号展开：位号是业务主键（W4 的 C17）。一行 BOM 是若干位号的集合，
集合的增删改会拆成三条独立事实，避免「一整行变了」这种无法评审的结论。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .parse.bom import BomTable, BomLine, designator_index

BOM_PART_ADDED = "bom_part_added"
BOM_PART_REMOVED = "bom_part_removed"
BOM_SPEC_CHANGED = "bom_spec_changed"
BOM_QTY_SHIFTED = "bom_group_size_changed"

SEVERITY = {
    BOM_PART_ADDED: "info",
    BOM_PART_REMOVED: "warn",
    BOM_SPEC_CHANGED: "warn",
    BOM_QTY_SHIFTED: "info",
}


@dataclass
class BomChange:
    kind: str
    key: str
    summary: str
    before: dict | None = None
    after: dict | None = None

    @property
    def severity(self) -> str:
        return SEVERITY.get(self.kind, "info")

    def to_dict(self) -> dict:
        return {
            "kind": self.kind,
            "severity": self.severity,
            "key": self.key,
            "summary": self.summary,
            "before": self.before,
            "after": self.after,
        }


def _spec_of(line: BomLine) -> dict:
    return {"comment": line.comment, "value": line.value, "footprint": line.footprint, "mpn": line.mpn}


def diff_bom(old: BomTable, new: BomTable) -> list[BomChange]:
    old_idx = designator_index(old)
    new_idx = designator_index(new)
    events: list[BomChange] = []

    for ref in sorted(set(old_idx) | set(new_idx)):
        a, b = old_idx.get(ref), new_idx.get(ref)
        if a and not b:
            events.append(BomChange(
                BOM_PART_REMOVED, ref,
                f"位号 {ref}（{a.comment} {a.value}）在新版 BOM 中消失",
                before=_spec_of(a),
            ))
        elif b and not a:
            events.append(BomChange(
                BOM_PART_ADDED, ref,
                f"位号 {ref}（{b.comment} {b.value}）为新版新增料",
                after=_spec_of(b),
            ))
        elif a.spec != b.spec:
            changed = [k for k in ("comment", "value", "footprint") if getattr(a, k) != getattr(b, k)]
            events.append(BomChange(
                BOM_SPEC_CHANGED, ref,
                f"位号 {ref} 规格变更：{'、'.join(f'{k} {getattr(a, k)!r} → {getattr(b, k)!r}' for k in changed)}",
                before=_spec_of(a), after=_spec_of(b),
            ))

    # 同一料号的位号组大小变化（例如 8 颗去耦变 7 颗，但没有位号被整体删掉）
    def groups(table: BomTable) -> dict[tuple[str, str, str], set[str]]:
        out: dict[tuple[str, str, str], set[str]] = {}
        for line in table.lines:
            if line.designators:
                out.setdefault(line.spec, set()).update(line.designators)
        return out

    g_old, g_new = groups(old), groups(new)
    for spec in sorted(set(g_old) & set(g_new)):
        before, after = g_old[spec], g_new[spec]
        if before != after and len(after) != len(before):
            events.append(BomChange(
                BOM_QTY_SHIFTED, f"{spec[0]}|{spec[1]}|{spec[2]}",
                f"料号 {spec[0]} {spec[1]} 的位号组由 {len(before)} 个变为 {len(after)} 个"
                f"（-{len(before - after) or 0} / +{len(after - before) or 0}）",
                before={"count": len(before)}, after={"count": len(after)},
            ))

    for e in events:
        e.before = e.before or None
        e.after = e.after or None
    return events


@dataclass
class BomDiffResult:
    events: list[BomChange] = field(default_factory=list)
    old_lines: int = 0
    new_lines: int = 0

    def kinds(self) -> list[str]:
        return sorted({e.kind for e in self.events})

    def summary(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for e in self.events:
            out[e.kind] = out.get(e.kind, 0) + 1
        return out

    def to_dict(self) -> dict:
        return {
            "schema": "boardgate-bom-diff/0.1",
            "old_lines": self.old_lines,
            "new_lines": self.new_lines,
            "summary": self.summary(),
            "events": [e.to_dict() for e in self.events],
        }


def compare_bom(old: BomTable, new: BomTable) -> BomDiffResult:
    return BomDiffResult(
        events=diff_bom(old, new),
        old_lines=len(old.lines),
        new_lines=len(new.lines),
    )
