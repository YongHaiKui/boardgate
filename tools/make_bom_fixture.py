"""从真实导出的 BOM 派生一版「下一版 BOM」夹具。

用途：给 BOM 差分与 R009 提供可复现的两版真值。
改动是刻意的三处工程动作，都和 W4 的设计演进对得上：
  1. 删掉 C2（22u，电源旁路）；
  2. R3/R17/R18 组 1k → 2.2k；
  3. 新增 C24（1u）。

运行：python tools/make_bom_fixture.py
"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SRC = REPO / "tests" / "fixtures" / "bom_eis_v1.csv"
DST = REPO / "tests" / "fixtures" / "bom_eis_v2.csv"


def load(path: Path) -> list[str]:
    raw = path.read_bytes()
    text = raw[2:].decode("utf-16-le") if raw[:2] == b"\xff\xfe" else raw.decode("utf-8")
    return [r for r in text.replace("\r\n", "\n").split("\n") if r.strip()]


def main() -> None:
    rows = load(SRC)
    out = [rows[0]]
    for row in rows[1:]:
        cells = row.split("\t")
        # 1) 删掉 C2 那一行
        if len(cells) > 3 and "C2" in cells[3].split(","):
            continue
        # 2) R3 组 1k → 2.2k
        if cells[5].strip() == "1k":
            cells[5] = "2.2k"
        out.append("\t".join(cells))
    # 3) 新增 C24
    out.append("\t".join(["30", "1", "Device_C", "C24", "C_0805", "1u", "", "", "", ""]))

    DST.write_bytes(b"\xff\xfe" + "\r\n".join(out).encode("utf-16-le"))
    print(f"wrote {DST} ({DST.stat().st_size} B, {len(out) - 1} rows)")


if __name__ == "__main__":
    main()
