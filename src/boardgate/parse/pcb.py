"""PCB 文本解析：从 `.epcb2` 里取铜层与走线。

实测（4.1.126，W7 夹具 `tests/fixtures/w7_pcb/pcb/PCB1.epcb2`，由 `pcb_PrimitiveLine.create` 画出）：

    {"type":"LAYER","ticket":367,"id":"[\"LAYER\",1]"}||{"layerId":1,"layerType":"TOP","layerName":"Top Layer","use":true,...}|
    {"type":"LINE","ticket":567,"id":"db0746cb4fb7e15d"}||{"partitionId":"","groupId":0,"netName":"3V3","layerId":1,
        "startX":2000,"startY":3000,"endX":3200,"endY":3000,"width":6,"locked":false,"zIndex":-1}|

要点：
- `width` 的单位是 **mil**（API 的 `lineWidth` 原样落盘，例子里写「线宽 10mil」），坐标单位跟 `CANVAS.unit` 走（默认 mm）；
- 网络是 `LINE.payload.netName`，不是独立图元；空串表示未命名网络；
- 铜层由 `LAYER` 记录的 `layerType`（TOP / BOTTOM / INNER…）与 `use` 决定；
- `LINE` 的几何在记录本身，不需要像原理图那样去找 `LINE`/`lineGroup` 的二次回指。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .records import Document, Record

TOP = "TOP"
BOTTOM = "BOTTOM"


@dataclass
class PcbLayer:
    layer_id: int
    layer_type: str
    layer_name: str
    in_use: bool = True

    def to_dict(self) -> dict:
        return {
            "layer_id": self.layer_id,
            "layer_type": self.layer_type,
            "layer_name": self.layer_name,
            "in_use": self.in_use,
        }


@dataclass
class PcbTrack:
    id: str
    net: str
    layer_id: int
    width_mil: float
    start: tuple[float, float]
    end: tuple[float, float]

    @property
    def geometry_key(self) -> tuple:
        """同一条走线改线宽时几何不变，几何即身份；换位置就是另一条线。"""
        return (self.net, self.layer_id, self.start, self.end)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "net": self.net,
            "layer_id": self.layer_id,
            "width_mil": self.width_mil,
            "start": list(self.start),
            "end": list(self.end),
        }


@dataclass
class PcbPad:
    """独立焊盘图元（`PAD` 记录）。器件自带焊盘在 BLOB 里，暂不解。"""

    id: str
    net: str
    layer_id: int
    number: str
    x: float
    y: float
    angle: float
    shape_type: str
    width_mil: float
    height_mil: float
    hole_type: str
    hole_mil: float
    plated: bool
    pad_type: str

    @property
    def key(self) -> str:
        return f"{self.number}@{self.layer_id}"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "net": self.net,
            "layer_id": self.layer_id,
            "number": self.number,
            "x": self.x,
            "y": self.y,
            "angle": self.angle,
            "shape": {"type": self.shape_type, "width_mil": self.width_mil, "height_mil": self.height_mil},
            "hole": {"type": self.hole_type, "diameter_mil": self.hole_mil} if self.hole_type else None,
            "plated": self.plated,
            "pad_type": self.pad_type,
        }


@dataclass
class PcbVia:
    id: str
    net: str
    x: float
    y: float
    hole_mil: float
    diameter_mil: float
    via_type: str
    rule_name: str

    @property
    def ring_mil(self) -> float:
        """环宽（单边）= (外径 - 孔径) / 2，嘉立创常规工艺下限约 5mil。"""
        return round((self.diameter_mil - self.hole_mil) / 2, 4)

    @property
    def key(self) -> tuple:
        return (self.net, self.x, self.y)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "net": self.net,
            "x": self.x,
            "y": self.y,
            "hole_mil": self.hole_mil,
            "diameter_mil": self.diameter_mil,
            "ring_mil": self.ring_mil,
            "via_type": self.via_type,
            "rule_name": self.rule_name,
        }


@dataclass
class PcbPour:
    """覆铜边框（`POUR`），不是填充结果。填充结果在图元 `POURED` 里，随重算变化，不比。"""

    id: str
    net: str
    layer_id: int
    name: str
    order: int
    fill_method: str
    keep_island: bool
    path: list = field(default_factory=list)

    @property
    def key(self) -> str:
        return f"{self.name or '(无名)'}@{self.layer_id}"

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "net": self.net,
            "layer_id": self.layer_id,
            "name": self.name,
            "order": self.order,
            "fill_method": self.fill_method,
            "keep_island": self.keep_island,
            "path": self.path,
        }


@dataclass
class PcbSnapshot:
    source: str = ""
    layers: list[PcbLayer] = field(default_factory=list)
    tracks: list[PcbTrack] = field(default_factory=list)
    pads: list[PcbPad] = field(default_factory=list)
    vias: list[PcbVia] = field(default_factory=list)
    pours: list[PcbPour] = field(default_factory=list)

    def copper_layers(self) -> list[PcbLayer]:
        """铜层 = 顶层 / 底层 / 内层（SIGNAL、INNER）。丝印、阻焊、钢网、机械层都不算。"""
        return [l for l in self.layers if l.layer_type in (TOP, BOTTOM) or l.layer_type.startswith(("SIGNAL", "INNER"))]

    def in_use_copper(self) -> list[PcbLayer]:
        return [l for l in self.copper_layers() if l.in_use]

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "copper_layers": len(self.in_use_copper()),
            "strategy": {l.layer_id: l.layer_type for l in self.in_use_copper()},
            "tracks": len(self.tracks),
            "nets_with_tracks": sorted(self.tracks_by_net()),
            "min_width_mil": self.min_width(),
            "pads": len(self.pads),
            "vias": len(self.vias),
            "pours": len(self.pours),
            "min_via_ring_mil": self.min_via_ring(),
            "items": [t.to_dict() for t in self.tracks],
            "pad_items": [p.to_dict() for p in self.pads],
            "via_items": [v.to_dict() for v in self.vias],
            "pour_items": [p.to_dict() for p in self.pours],
        }

    def tracks_by_net(self) -> dict[str, list[PcbTrack]]:
        out: dict[str, list[PcbTrack]] = {}
        for t in self.tracks:
            out.setdefault(t.net, []).append(t)
        return out

    def min_width(self) -> float | None:
        return min((t.width_mil for t in self.tracks), default=None)

    def min_via_ring(self) -> float | None:
        return min((v.ring_mil for v in self.vias), default=None)

    def pads_by_net(self) -> dict[str, list[PcbPad]]:
        out: dict[str, list[PcbPad]] = {}
        for p in self.pads:
            out.setdefault(p.net, []).append(p)
        return out

    def pours_by_net(self) -> dict[str, list[PcbPour]]:
        out: dict[str, list[PcbPour]] = {}
        for p in self.pours:
            out.setdefault(p.net, []).append(p)
        return out


def _num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def parse_pcb_document(doc: Document, source: str = "") -> PcbSnapshot:
    snap = PcbSnapshot(source=source)
    for rec in doc.records:
        if rec.payload is None:
            continue
        if rec.type == "LAYER":
            p = rec.payload
            layer_id = p.get("layerId")
            if layer_id is None:
                continue
            snap.layers.append(
                PcbLayer(
                    layer_id=int(layer_id),
                    layer_type=str(p.get("layerType") or ""),
                    layer_name=str(p.get("layerName") or ""),
                    in_use=bool(p.get("use", True)),
                )
            )
        elif rec.type == "LINE":
            p = rec.payload
            snap.tracks.append(
                PcbTrack(
                    id=str(rec.id or ""),
                    net=str(p.get("netName") or ""),
                    layer_id=int(p.get("layerId") or 0),
                    width_mil=_num(p.get("width")),
                    start=(_num(p.get("startX")), _num(p.get("startY"))),
                    end=(_num(p.get("endX")), _num(p.get("endY"))),
                )
            )
        elif rec.type == "PAD":
            p = rec.payload
            pad = p.get("defaultPad") or {}
            hole = p.get("hole") or None
            # API 收 ['ROUND', 35]，落盘是 {"holeType","width","height","cornerRadius"}；两种都吃
            if isinstance(hole, dict):
                hole_type = str(hole.get("holeType") or "")
                hole_mil = _num(hole.get("width"))
            elif isinstance(hole, list) and hole:
                hole_type = str(hole[0])
                hole_mil = _num(hole[1]) if len(hole) > 1 else 0.0
            else:
                hole_type, hole_mil = "", 0.0
            snap.pads.append(
                PcbPad(
                    id=str(rec.id or ""),
                    net=str(p.get("netName") or ""),
                    layer_id=int(p.get("layerId") or 0),
                    number=str(p.get("num") or ""),
                    x=_num(p.get("centerX")),
                    y=_num(p.get("centerY")),
                    angle=_num(p.get("padAngle")),
                    shape_type=str(pad.get("padType") or ""),
                    width_mil=_num(pad.get("width")),
                    height_mil=_num(pad.get("height")),
                    hole_type=hole_type,
                    hole_mil=hole_mil,
                    plated=bool(p.get("plated", False)),
                    pad_type=str(p.get("padType") or ""),
                )
            )
        elif rec.type == "VIA":
            p = rec.payload
            snap.vias.append(
                PcbVia(
                    id=str(rec.id or ""),
                    net=str(p.get("netName") or ""),
                    x=_num(p.get("centerX")),
                    y=_num(p.get("centerY")),
                    hole_mil=_num(p.get("holeDiameter")),
                    diameter_mil=_num(p.get("viaDiameter")),
                    via_type=str(p.get("viaType") or ""),
                    rule_name=str(p.get("ruleName") or ""),
                )
            )
        elif rec.type == "POUR":
            p = rec.payload
            pour_type = p.get("pourType") or {}
            snap.pours.append(
                PcbPour(
                    id=str(rec.id or ""),
                    net=str(p.get("netName") or ""),
                    layer_id=int(p.get("layerId") or 0),
                    name=str(p.get("name") or ""),
                    order=int(p.get("order") or 0),
                    fill_method=str(pour_type.get("pourType") or ""),
                    keep_island=bool(p.get("keepIsland", False)),
                    path=list(p.get("path") or []),
                )
            )
    return snap


def merge_pcb(snapshots: list[PcbSnapshot]) -> PcbSnapshot:
    """一个工程可能有多块 PCB（board 各自一个 epcb2），合并成一张视图。"""
    merged = PcbSnapshot(source=";".join(s.source for s in snapshots if s.source))
    for s in snapshots:
        merged.layers.extend(s.layers)
        merged.tracks.extend(s.tracks)
        merged.pads.extend(s.pads)
        merged.vias.extend(s.vias)
        merged.pours.extend(s.pours)
    return merged
