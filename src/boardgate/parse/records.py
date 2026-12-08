"""eprj3 文本记录层：一行一条 JSON 记录，文件内可串联多个文档。

盘上形状（实测 4.1.126）：

    {"type":"COMPONENT","ticket":29,"id":"48151abb942fb619"}||{"partId":"...","x":0,...}|

即 `<外壳 JSON>||<载荷 JSON>|`，行尾那个 `|` 是记录终止符，不属于 JSON。

同一文件里可以有多个文档，每个文档以 `{"type":"DOCHEAD"}||{"docType":...}` 开头。
实测一个 P1.esch2 里同时住了 SYMBOL / DEVICE / BLOB / SCH_PAGE 四种文档（符号随图页内嵌）。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Iterable

RECORD_SEP = "||"
RECORD_END = "|"


class RecordFormatError(ValueError):
    pass


@dataclass
class Record:
    type: str
    id: str | None
    header: dict[str, Any]
    payload: Any

    def value(self, key: str, default: Any = None) -> Any:
        if isinstance(self.payload, dict):
            return self.payload.get(key, default)
        return default


@dataclass
class Document:
    head: dict[str, Any]
    records: list[Record] = field(default_factory=list)

    @property
    def doc_type(self) -> str | None:
        return self.head.get("docType")

    @property
    def uuid(self) -> str | None:
        return self.head.get("uuid")

    def of_type(self, *types: str) -> list[Record]:
        return [r for r in self.records if r.type in types]


def parse_record(line: str) -> Record | None:
    """解析一行记录。空行返回 None，格式不对抛 RecordFormatError。"""
    raw = line.strip().lstrip("\ufeff")
    if not raw:
        return None
    if RECORD_SEP not in raw:
        raise RecordFormatError(f"缺少记录分隔符 '||'：{raw[:80]!r}")

    head_text, payload_text = raw.split(RECORD_SEP, 1)
    if payload_text.endswith(RECORD_END):
        payload_text = payload_text[: -len(RECORD_END)]

    try:
        header = json.loads(head_text)
    except json.JSONDecodeError as exc:  # pragma: no cover - 数据损坏时才走到这里
        raise RecordFormatError(f"外壳 JSON 解析失败：{exc} / {head_text[:80]!r}") from exc

    try:
        payload = json.loads(payload_text) if payload_text else None
    except json.JSONDecodeError as exc:
        raise RecordFormatError(f"载荷 JSON 解析失败：{exc} / {payload_text[:80]!r}") from exc

    rtype = header.get("type")
    if not isinstance(rtype, str) or not rtype:
        raise RecordFormatError(f"外壳缺少 type：{head_text[:80]!r}")

    return Record(type=rtype, id=header.get("id"), header=header, payload=payload)


def split_documents(lines: Iterable[str]) -> list[Document]:
    """按 DOCHEAD 把整个文件切成若干文档。第一条 DOCHEAD 之前出现的记录会挂到一个空头上。"""
    docs: list[Document] = []
    current = Document(head={})
    for line in lines:
        record = parse_record(line)
        if record is None:
            continue
        if record.type == "DOCHEAD":
            if current.records or current.head:
                docs.append(current)
            current = Document(head=record.payload or {})
            continue
        current.records.append(record)
    if current.records or current.head:
        docs.append(current)
    return docs


def read_documents(path) -> list[Document]:
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return split_documents(fh.read().splitlines())


def tolerant_json(text: Any) -> Any:
    """attrs 里那些「逐键 JSON 字符串」字段的解码器；解不出来就原样返回。"""
    if not isinstance(text, str):
        return text
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return text
