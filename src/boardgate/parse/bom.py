"""BOM 读取：嘉立创EDA「导出 BOM（csv）」的真实形状。

实测（`tests/fixtures/bom_eis_v1.csv`，由客户端 `sch_ManufactureData.getBomFile(name,'csv')` 导出）：
- 编码 UTF-16LE（开头 `FF FE`），分隔符制表符，行尾 CRLF；
- 表头 10 列：`No. Quantity Comment Designator Footprint Value Manufacturer Part Manufacturer Supplier Part Supplier`；
- 一行一个「料号分组」，`Designator` 是逗号分隔的位号列表，`Quantity` 与之一一对应；
- 没有单价列——嘉立创这个导出不带价格，所以本层只做**结构比对**，不做金额估算。

为什么不用 `csv` 模块直接猜：UTF-16 与 BOM 前缀在 Windows 上极易踩错，
所以这里显式读 BOM 前缀再定编码，分隔符按表头里 tab/逗号哪个多来定。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


class BomFormatError(Exception):
    pass


@dataclass
class BomLine:
    no: str
    quantity: int
    comment: str
    designators: list[str] = field(default_factory=list)
    footprint: str = ""
    value: str = ""
    mpn: str = ""
    manufacturer: str = ""
    supplier_part: str = ""
    supplier: str = ""

    @property
    def spec(self) -> tuple[str, str, str]:
        """规格三元组：Comment 决定符号/器件族，Value 是电气值，Footprint 是封装。"""
        return (self.comment, self.value, self.footprint)


@dataclass
class BomTable:
    lines: list[BomLine]
    columns: list[str]
    source: str = ""

    def to_dict(self) -> dict:
        return {
            "source": self.source,
            "columns": self.columns,
            "lines": len(self.lines),
            "designators": sum(len(l.designators) for l in self.lines),
            "items": [
                {
                    "no": l.no,
                    "quantity": l.quantity,
                    "comment": l.comment,
                    "designators": l.designators,
                    "footprint": l.footprint,
                    "value": l.value,
                    "mpn": l.mpn,
                }
                for l in self.lines
            ],
        }


def _decode(raw: bytes) -> str:
    if raw[:2] == b"\xff\xfe":
        return raw[2:].decode("utf-16-le")
    if raw[:2] == b"\xfe\xff":
        return raw[2:].decode("utf-16-be")
    if raw[:3] == b"\xef\xbb\xbf":
        return raw[3:].decode("utf-8")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("utf-16-le")


def parse_bom_text(text: str, source: str = "") -> BomTable:
    text = text.lstrip("\ufeff").replace("\r\n", "\n").replace("\r", "\n")
    rows = [r for r in text.split("\n") if r.strip()]
    if not rows:
        raise BomFormatError("BOM 为空")
    header_raw = rows[0]
    delim = "\t" if header_raw.count("\t") >= header_raw.count(",") else ","
    columns = [c.strip().strip('"') for c in header_raw.split(delim)]
    if "Designator" not in columns:
        raise BomFormatError(f"表头缺少 Designator 列：{columns}")

    def cell(row_cells: list[str], name: str) -> str:
        idx = columns.index(name) if name in columns else -1
        return row_cells[idx].strip().strip('"') if idx >= 0 and idx < len(row_cells) else ""

    lines: list[BomLine] = []
    for row in rows[1:]:
        cells = row.split(delim)
        refs = [r.strip() for r in cell(cells, "Designator").replace('"', "").split(",") if r.strip()]
        qty_raw = cell(cells, "Quantity")
        try:
            qty = int(float(qty_raw)) if qty_raw else len(refs)
        except ValueError:
            qty = len(refs)
        lines.append(
            BomLine(
                no=cell(cells, "No."),
                quantity=qty,
                comment=cell(cells, "Comment"),
                designators=refs,
                footprint=cell(cells, "Footprint"),
                value=cell(cells, "Value"),
                mpn=cell(cells, "Manufacturer Part"),
                manufacturer=cell(cells, "Manufacturer"),
                supplier_part=cell(cells, "Supplier Part"),
                supplier=cell(cells, "Supplier"),
            )
        )
    return BomTable(lines=lines, columns=columns, source=source)


def read_bom(path: str | Path) -> BomTable:
    p = Path(path)
    return parse_bom_text(_decode(p.read_bytes()), source=str(p))


def designator_index(table: BomTable) -> dict[str, BomLine]:
    """位号 → 所属 BOM 行。同一版里位号应唯一，重复说明 BOM 本身有问题。"""
    idx: dict[str, BomLine] = {}
    for line in table.lines:
        for ref in line.designators:
            idx[ref] = line
    return idx
