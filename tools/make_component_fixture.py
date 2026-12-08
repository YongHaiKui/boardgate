"""生成一个「带位号/值」的最小夹具，用于验证解析器的器件字段提取。

做法：复制 W1 真实工程（含标题栏符号），在 Schematic1/P1.esch2 的图页文档里补两条
ATTR 记录（key=Reference / key=Value），父级指向该图页唯一的 COMPONENT。

踩过的两个坑（已固化进脚本）：
1. 客户端写出的文件**最后一条记录没有行尾终止符 `|`**。直接往后追加会把这行和新行粘在
   一起，`format validate` 报 DATA_NOT_JSON。追加前必须先给上一行补 `|`。
2. `ATTR` 的 `zIndex` / `yAxisDirection` 是必填字段，漏了报 SCHEMA_REQUIRED。
另外文本模式写盘在 Windows 上会把 `\\n` 翻成 CRLF，必须 `newline="\\n"` 冻结成 LF。

生成后务必用客户端校验：
    lceda-pro format validate tests/fixtures/w2_component/sch/Schematic1/P1.esch2

运行：python tools/make_component_fixture.py
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "tests" / "fixtures" / "w1_sample"
DST = REPO / "tests" / "fixtures" / "w2_component"
PAGE_REL = Path("sch") / "Schematic1" / "P1.esch2"


def compact(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def build_attr(parent_id: str, key: str, value: str, attr_id: str) -> str:
    header = compact({"type": "ATTR", "ticket": 900, "id": attr_id})
    payload = compact(
        {
            "x": 0,
            "y": 0,
            "rotation": 0,
            "color": None,
            "fontFamily": None,
            "fontSize": 20,
            "fontWeight": None,
            "italic": None,
            "underline": None,
            "strikeout": None,
            "align": "LEFT_MIDDLE",
            "value": value,
            "keyVisible": True,
            "valueVisible": True,
            "key": key,
            "fillColor": None,
            "parentId": parent_id,
            "zIndex": 900,
            "yAxisDirection": "up",
        }
    )
    return f"{header}||{payload}|"


def main() -> int:
    if DST.exists():
        shutil.rmtree(DST)
    shutil.copytree(SRC, DST)

    page = DST / PAGE_REL
    lines = page.read_text(encoding="utf-8").splitlines()
    lines = [ln for ln in lines if ln.strip()]

    comp_id = None
    for line in lines:
        if '"type":"COMPONENT"' in line:
            comp_id = json.loads(line.split("||", 1)[0]).get("id")
    if not comp_id:
        raise SystemExit("夹具里没有 COMPONENT，无法注入属性")

    # 末尾记录补终止符，避免与新行粘连
    if not lines[-1].endswith("|"):
        lines[-1] = lines[-1] + "|"

    lines.append(build_attr(comp_id, "Reference", "U1", "botgattr1"))
    lines.append(build_attr(comp_id, "Value", "100nF", "botgattr2"))

    with open(page, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")

    print(json.dumps({"fixture": str(DST), "component": comp_id, "attrs_added": 2}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
