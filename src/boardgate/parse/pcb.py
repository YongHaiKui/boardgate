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
class PcbSnapshot:
    source: str = ""
    layers: list[PcbLayer] = field(default_factory=list)
    tracks: list[PcbTrack] = field(default_factory=list)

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
            "items": [t.to_dict() for t in self.tracks],
        }

    def tracks_by_net(self) -> dict[str, list[PcbTrack]]:
        out: dict[str, list[PcbTrack]] = {}
        for t in self.tracks:
            out.setdefault(t.net, []).append(t)
        return out

    def min_width(self) -> float | None:
        return min((t.width_mil for t in self.tracks), default=None)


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
    return snap


def merge_pcb(snapshots: list[PcbSnapshot]) -> PcbSnapshot:
    """一个工程可能有多块 PCB（board 各自一个 epcb2），合并成一张视图。"""
    merged = PcbSnapshot(source=";".join(s.source for s in snapshots if s.source))
    for s in snapshots:
        merged.layers.extend(s.layers)
        merged.tracks.extend(s.tracks)
    return merged
