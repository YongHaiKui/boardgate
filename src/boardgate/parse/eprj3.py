""".eprj3 工程目录 → IR 快照（纯离线，不依赖客户端）。

工程目录形状（实测）：

    <name>.eprj3          # 工程索引 JSON（format:"folder"，profile 里列出 boards/schematics/sheets/pcbs）
    eprj3-intro.md        # 官方随附的格式说明
    sch/<原理图名>/<页名>.esch2
    pcb/<PCB名>.epcb2
    panel/<面板名>.epan2

同一份 .esch2 里可能内嵌多个文档（SYMBOL / DEVICE / BLOB / SCH_PAGE），必须按 DOCHEAD 切开后
只取 `docType == "SCH_PAGE"` 且 uuid 等于索引里那个图页 uuid 的文档。
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any

from ..model import (
    DEVICE_KEYS,
    DRAWING_PREFIXES,
    REF_KEYS,
    VALUE_KEYS,
    Component,
    NetLabel,
    Project,
    Sheet,
    Snapshot,
    Wire,
    _first,
)
from .pcb import PcbSnapshot, merge_pcb, parse_pcb_document
from .records import Document, read_documents, tolerant_json

PAGE_DOC_TYPE = "SCH_PAGE"


def _is_drawing(device_name: str | None, part_id: str | None, symbol_name: str | None) -> bool:
    for text in (device_name, part_id, symbol_name):
        if isinstance(text, str) and text.startswith(DRAWING_PREFIXES):
            return True
    return False


class ProjectFormatError(ValueError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def find_index(root: Path) -> Path:
    """定位工程索引文件（根目录下的 *.eprj3 文件）。"""
    if root.is_file() and root.suffix == ".eprj3":
        return root
    candidates = sorted(p for p in root.glob("*.eprj3") if p.is_file())
    if not candidates:
        raise ProjectFormatError(f"找不到工程索引（*.eprj3）：{root}")
    if len(candidates) > 1:
        # 同名工程目录的索引优先
        for c in candidates:
            if c.stem == root.name:
                return c
    return candidates[0]


def _sheet_file(root: Path, schematic_name: str | None, title: str) -> Path:
    if schematic_name:
        return root / "sch" / schematic_name / f"{title}.esch2"
    return root / "sch" / f"{title}.esch2"


def _component_from_record(record, sheet_uuid: str, attrs: dict[str, str]) -> Component:
    payload = record.payload if isinstance(record.payload, dict) else {}
    device = tolerant_json(payload.get("attrs", {}).get("DeviceName"))
    footprint = tolerant_json(payload.get("attrs", {}).get("FootprintName"))
    device_name = device.get("name") if isinstance(device, dict) else None
    device_uuid = device.get("uuid") if isinstance(device, dict) else None
    footprint_name = footprint.get("name") if isinstance(footprint, dict) else None
    # API 生成的工程里 FootprintName 为 null，但业务属性里存着供料封装（0603 / 0402），拿它兜底
    footprint_name = footprint_name or _first(attrs, ("Supplier Footprint",))

    # 客户端 Source API 生成的工程里 DeviceName/FootprintName 常为 null，真正的库引用在 ATTR：
    # 'Symbol' / 'Device' / 'Footprint' 存的是 uuid，器件名只能从 DeviceName 或 partId 得到
    device_uuid = device_uuid or _first(attrs, ("Device",))
    symbol_uuid = _first(attrs, ("Symbol",))
    part_id = payload.get("partId")
    symbol_name = part_id.split(".", 1)[0] if isinstance(part_id, str) and "." in part_id else None

    drawing = _is_drawing(device_name, part_id, symbol_name)

    return Component(
        id=str(record.id),
        sheet_uuid=sheet_uuid,
        ref=_first(attrs, REF_KEYS),
        value=_first(attrs, VALUE_KEYS),
        device_name=device_name or _first(attrs, DEVICE_KEYS),
        device_uuid=device_uuid,
        footprint_name=footprint_name,
        part_id=part_id,
        multi_part_group=attrs.get("Multi-Part Group"),
        mirrored=bool(payload.get("isMirror")),
        rotation=payload.get("rotation"),
        x=payload.get("x"),
        y=payload.get("y"),
        symbol_name=symbol_name,
        drawing=drawing,
        attrs=dict(attrs, **({"Symbol": symbol_uuid} if symbol_uuid else {})),
    )


def _attrs_of(doc: Document, parent_id: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for rec in doc.records:
        if rec.type != "ATTR":
            continue
        payload = rec.payload if isinstance(rec.payload, dict) else {}
        if payload.get("parentId") != parent_id:
            continue
        key = payload.get("key")
        value = payload.get("value")
        if isinstance(key, str):
            out[key] = "" if value is None else str(value)
    return out


def _attrs_index(doc: Document) -> dict[str, dict[str, str]]:
    """一次扫过所有 ATTR，按 parentId 归拢；比逐个图元回调 _attrs_of 少一遍 O(n)。"""
    out: dict[str, dict[str, str]] = {}
    for rec in doc.records:
        if rec.type != "ATTR":
            continue
        payload = rec.payload if isinstance(rec.payload, dict) else {}
        parent = payload.get("parentId")
        key = payload.get("key")
        if not isinstance(parent, str) or not isinstance(key, str):
            continue
        value = payload.get("value")
        out.setdefault(parent, {})[key] = "" if value is None else str(value)
    return out


def _line_groups(doc: Document) -> dict[str, list[tuple[float, float, float, float]]]:
    """客户端生成的 WIRE 记录里没有几何，几何在独立的 LINE 记录里，靠 lineGroup 指回 WIRE id。"""
    groups: dict[str, list[tuple[float, float, float, float]]] = {}
    for rec in doc.records:
        if rec.type != "LINE":
            continue
        payload = rec.payload if isinstance(rec.payload, dict) else {}
        owner = payload.get("lineGroup") or rec.id
        try:
            seg = (
                float(payload.get("startX")),
                float(payload.get("startY")),
                float(payload.get("endX")),
                float(payload.get("endY")),
            )
        except (TypeError, ValueError):
            continue
        if not isinstance(owner, str):
            continue
        groups.setdefault(owner, []).append(seg)
    return groups


def _same(a: dict[str, float], b: dict[str, float]) -> bool:
    return abs(a["x"] - b["x"]) < 1e-6 and abs(a["y"] - b["y"]) < 1e-6


def _chain(segments: list[tuple[float, float, float, float]]) -> list[dict[str, float]]:
    """把 LINE 线段按端点相接的顺序串成一条折线；接不上的段原样追加，避免丢点。"""
    if not segments:
        return []
    points = [{"x": segments[0][0], "y": segments[0][1]}, {"x": segments[0][2], "y": segments[0][3]}]
    rest = list(segments[1:])
    progressed = True
    while rest and progressed:
        progressed = False
        for seg in list(rest):
            a = {"x": seg[0], "y": seg[1]}
            b = {"x": seg[2], "y": seg[3]}
            if _same(points[-1], a):
                points.append(b)
            elif _same(points[-1], b):
                points.append(a)
            else:
                continue
            rest.remove(seg)
            progressed = True
            break
    for seg in rest:
        points.append({"x": seg[0], "y": seg[1]})
        points.append({"x": seg[2], "y": seg[3]})
    return points


def _points_of(payload: dict[str, Any]) -> list[dict[str, float]]:
    raw = payload.get("points") or payload.get("polyline") or []
    points: list[dict[str, float]] = []
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, dict) and "x" in item and "y" in item:
                points.append({"x": float(item["x"]), "y": float(item["y"])})
            elif isinstance(item, (list, tuple)) and len(item) >= 2:
                points.append({"x": float(item[0]), "y": float(item[1])})
    return points


def parse_project(project_path: str | os.PathLike[str]) -> Snapshot:
    root = Path(project_path)
    if not root.exists():
        raise ProjectFormatError(f"工程路径不存在：{root}")

    index_path = find_index(root)
    with open(index_path, "r", encoding="utf-8") as fh:
        index = json.load(fh)

    base = index_path.parent
    profile = index.get("profile") or {}
    boards = list((profile.get("boards") or {}).values())
    schematics = profile.get("schematics") or {}
    sheets = profile.get("sheets") or {}
    pcbs = list((profile.get("pcbs") or {}).values())

    snapshot = Snapshot(
        project=Project(
            name=index.get("name") or index_path.stem,
            file=str(index_path.name),
            format=index.get("format"),
            boards=boards,
            pcbs=pcbs,
        ),
        source={
            "root": str(base),
            "index": index_path.name,
            "index_sha256": _sha256(index_path),
            "format": index.get("format"),
        },
    )

    for sheet_uuid, sheet_meta in sorted(sheets.items(), key=lambda kv: (kv[1].get("zIndex") or 0, kv[0])):
        schematic_uuid = sheet_meta.get("schematic_uuid") or ""
        schematic_name = (schematics.get(schematic_uuid) or {}).get("name")
        title = sheet_meta.get("title") or sheet_uuid
        path = _sheet_file(base, schematic_name, title)

        sheet = Sheet(
            uuid=sheet_uuid,
            title=title,
            schematic_uuid=schematic_uuid,
            schematic_name=schematic_name,
            board_uuid=(schematics.get(schematic_uuid) or {}).get("board") or None,
            file=str(path.relative_to(base)) if path.exists() else None,
        )

        if not path.exists():
            snapshot.warnings.append(f"图页文件缺失：{path}")
            snapshot.sheets.append(sheet)
            continue

        docs = read_documents(path)
        sheet.doc_types = [d.doc_type or "?" for d in docs]

        page_doc = next((d for d in docs if d.doc_type == PAGE_DOC_TYPE and d.uuid == sheet_uuid), None)
        if page_doc is None:
            page_docs = [d for d in docs if d.doc_type == PAGE_DOC_TYPE]
            page_doc = page_docs[0] if page_docs else None
            if page_doc is not None:
                snapshot.warnings.append(
                    f"图页 uuid 不匹配：索引 {sheet_uuid} / 文件内 {page_doc.uuid}（{sheet.file}）"
                )
        if page_doc is None:
            snapshot.warnings.append(f"未找到 SCH_PAGE 文档：{sheet.file}")
            snapshot.sheets.append(sheet)
            continue

        attrs_by_parent = _attrs_index(page_doc)
        lines_by_wire = _line_groups(page_doc)

        for rec in page_doc.records:
            # 删除是软删除：记录仍在，payload 被写成 null（连带的 LINE/ATTR 也可能留着空壳）。
            # 不跳过会把「删掉的器件/导线」当成空器件、空导线算进 IR。
            if rec.payload is None:
                continue
            if rec.type == "COMPONENT":
                attrs = attrs_by_parent.get(str(rec.id), {})
                snapshot.components.append(_component_from_record(rec, sheet_uuid, attrs))
            elif rec.type == "NETLABEL":
                payload = rec.payload if isinstance(rec.payload, dict) else {}
                text = payload.get("text") or payload.get("name") or payload.get("value") or ""
                snapshot.netlabels.append(
                    NetLabel(
                        id=str(rec.id),
                        sheet_uuid=sheet_uuid,
                        text=str(text),
                        x=payload.get("x"),
                        y=payload.get("y"),
                    )
                )
            elif rec.type == "WIRE":
                payload = rec.payload if isinstance(rec.payload, dict) else {}
                points = _points_of(payload) or _chain(lines_by_wire.get(str(rec.id), []))
                net = _first(attrs_by_parent.get(str(rec.id), {}), ("NET",))
                snapshot.wires.append(
                    Wire(id=str(rec.id), sheet_uuid=sheet_uuid, points=points, net=net)
                )

        # NET 属性既挂在导线上的网络名，也是客户端 addNetLabel 落盘后的形态；
        # 连线（WIRE）上的 NET 已进了 Wire.net，这里只补「独立网络标签」位置信息
        for parent_id, attrs in attrs_by_parent.items():
            net_name = attrs.get("NET")
            if not net_name:
                continue
            wire_ids = {w.id for w in snapshot.wires if w.sheet_uuid == sheet_uuid}
            if parent_id in wire_ids:
                continue
            snapshot.netlabels.append(
                NetLabel(id=f"NET:{parent_id}", sheet_uuid=sheet_uuid, text=net_name)
            )

        sheet.component_count = sum(1 for c in snapshot.components if c.sheet_uuid == sheet_uuid)
        sheet.netlabel_count = sum(1 for n in snapshot.netlabels if n.sheet_uuid == sheet_uuid)
        sheet.wire_count = sum(1 for w in snapshot.wires if w.sheet_uuid == sheet_uuid)
        snapshot.sheets.append(sheet)

    snapshot.pcb = _parse_pcb_files(base, pcbs, snapshot)
    return snapshot


def _parse_pcb_files(base: Path, pcbs: list[dict], snapshot: Snapshot) -> "PcbSnapshot | None":
    """解析工程下所有 `.epcb2`。profile 里列了就按 title 取文件，没列就扫 pcb 目录兜底。"""
    files: list[Path] = []
    for meta in pcbs:
        title = meta.get("title") or meta.get("uuid")
        if not title:
            continue
        candidate = base / "pcb" / f"{title}.epcb2"
        if candidate.exists():
            files.append(candidate)
        else:
            snapshot.warnings.append(f"PCB 文件缺失：pcb/{title}.epcb2")
    if not files:
        files = sorted((base / "pcb").glob("*.epcb2")) if (base / "pcb").is_dir() else []
    if not files:
        return None

    parsed = []
    for path in files:
        docs = read_documents(path)
        pcb_doc = next((d for d in docs if (d.doc_type or "").upper() == "PCB"), None)
        if pcb_doc is None:
            snapshot.warnings.append(f"未找到 PCB 文档：{path.name}")
            continue
        parsed.append(parse_pcb_document(pcb_doc, source=str(path.relative_to(base))))
    return merge_pcb(parsed) if parsed else None
