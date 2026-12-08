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
from .records import Document, read_documents, tolerant_json

PAGE_DOC_TYPE = "SCH_PAGE"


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

    return Component(
        id=str(record.id),
        sheet_uuid=sheet_uuid,
        ref=_first(attrs, REF_KEYS),
        value=_first(attrs, VALUE_KEYS),
        device_name=device_name or _first(attrs, DEVICE_KEYS),
        device_uuid=device_uuid,
        footprint_name=footprint_name,
        part_id=payload.get("partId"),
        multi_part_group=attrs.get("Multi-Part Group"),
        mirrored=bool(payload.get("isMirror")),
        rotation=payload.get("rotation"),
        x=payload.get("x"),
        y=payload.get("y"),
        attrs=attrs,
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

        for rec in page_doc.records:
            if rec.type == "COMPONENT":
                attrs = _attrs_of(page_doc, str(rec.id))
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
                snapshot.wires.append(Wire(id=str(rec.id), sheet_uuid=sheet_uuid, points=_points_of(payload)))

        sheet.component_count = sum(1 for c in snapshot.components if c.sheet_uuid == sheet_uuid)
        sheet.netlabel_count = sum(1 for n in snapshot.netlabels if n.sheet_uuid == sheet_uuid)
        sheet.wire_count = sum(1 for w in snapshot.wires if w.sheet_uuid == sheet_uuid)
        snapshot.sheets.append(sheet)

    return snapshot
