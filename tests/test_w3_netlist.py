"""W3 夹具回归：客户端 Source API 造出来的真实工程 + 引擎网表真值。

覆盖三件事：
1. 客户端生成的 .esch2 里，「导线几何在 LINE 记录、网络名在 WIRE 的 NET 属性」这种新形状能解出来；
2. Protel2 网表解析正确（器件块键值交替、网络块引脚行）；
3. 文本侧 IR 与引擎网表交叉校验通过，nets 被填满。

运行：python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from boardgate.parse import parse_project  # noqa: E402
from boardgate.parse.netlist import (  # noqa: E402
    NetlistFormatError,
    parse_protel_netlist,
    read_netlist,
)

FIXTURE = REPO / "tests" / "fixtures" / "w3_sample"
NETLIST = FIXTURE / "netlist-truth.Protel2.txt"

# 夹具设计意图（手工连的拓扑，与网表导出结果必须一致）
EXPECTED_NETS = {
    "A": {"R1-2", "R2-1", "C1-1"},
    "3V3": {"R1-1"},
    "GND": {"R2-2", "C1-2"},
}


class ProtelNetlistTest(unittest.TestCase):
    def setUp(self):
        self.nl = read_netlist(NETLIST)

    def test_header(self):
        self.assertEqual(self.nl.header, "PROTEL NETLIST 2.0")

    def test_components(self):
        self.assertEqual(self.nl.refs(), {"R1", "R2", "C1"})
        by_ref = {c.ref: c for c in self.nl.components}
        self.assertEqual(by_ref["R1"].fields["FOOTPRINT"], "R0603")
        self.assertEqual(by_ref["R1"].fields["Value"], "10k")
        self.assertEqual(by_ref["C1"].fields["FOOTPRINT"], "C0402")
        self.assertEqual(by_ref["C1"].fields["Value"], "100nF")

    def test_blank_value_line_is_kept_as_empty_string(self):
        # DESCRIPTION 下一行是空行；按奇偶位置解析时必须吃住，不能错位
        by_ref = {c.ref: c for c in self.nl.components}
        self.assertEqual(by_ref["R1"].fields.get("DESCRIPTION", ""), "")
        self.assertEqual(by_ref["R1"].fields["Device"], "Res_0603")

    def test_nets(self):
        self.assertEqual({n.name for n in self.nl.nets}, set(EXPECTED_NETS))
        actual = {n.name: {f"{p.ref}-{p.pin}" for p in n.pins} for n in self.nl.nets}
        self.assertEqual(actual, EXPECTED_NETS)

    def test_broken_text_raises(self):
        with self.assertRaises(NetlistFormatError):
            parse_protel_netlist("这不是网表\n随便几行\n")


class W3FixtureParityTest(unittest.TestCase):
    """文本路径与引擎路径必须给出同一份连通性结论。"""

    def setUp(self):
        self.snapshot = parse_project(FIXTURE)

    def test_drawing_symbol_excluded_from_electrical_components(self):
        self.assertEqual(len(self.snapshot.components), 4)          # 含 1 个图框
        electrical = self.snapshot.electrical_components()
        self.assertEqual(len(electrical), 3)
        self.assertEqual({c.ref for c in electrical}, {"R1", "R2", "C1"})
        drawing = [c for c in self.snapshot.components if c.drawing]
        self.assertEqual(len(drawing), 1)
        self.assertEqual(drawing[0].device_name, "Drawing-Symbol_A4")

    def test_component_values_and_symbols(self):
        by_ref = {c.ref: c for c in self.snapshot.electrical_components()}
        self.assertEqual(by_ref["R1"].value, "10k")
        self.assertEqual(by_ref["R2"].value, "10k")
        self.assertEqual(by_ref["C1"].value, "100nF")
        self.assertEqual(by_ref["R1"].symbol_name, "电阻")
        self.assertEqual(by_ref["C1"].symbol_name, "CapAcitance")

    def test_wire_geometry_comes_from_line_records(self):
        self.assertEqual(len(self.snapshot.wires), 5)
        for wire in self.snapshot.wires:
            self.assertEqual(len(wire.points), 2, f"{wire.id} 应该由一条 LINE 组成")
        a_net_wires = [w for w in self.snapshot.wires if w.net == "A"]
        self.assertEqual(len(a_net_wires), 2)
        spans = {(w.points[0]["x"], w.points[0]["y"], w.points[-1]["x"], w.points[-1]["y"]) for w in a_net_wires}
        self.assertEqual(spans, {(120.0, 100.0, 280.0, 100.0), (180.0, 40.0, 180.0, 100.0)})

    def test_net_names_on_wires(self):
        self.assertEqual({w.net for w in self.snapshot.wires}, {"3V3", "A", "GND"})

    def test_netlist_merge_fills_nets_and_cross_checks(self):
        nl = read_netlist(NETLIST)
        self.snapshot.merge_netlist(nl)
        self.assertEqual(len(self.snapshot.nets), 3)
        self.assertEqual(set(self.snapshot.nets_by_name()), set(EXPECTED_NETS))
        self.assertEqual(self.snapshot.netlist_only_refs, [])
        self.assertEqual(self.snapshot.warnings, [])

    def test_merge_reports_refs_missing_from_schematic(self):
        nl = parse_protel_netlist(
            "PROTEL NETLIST 2.0\n"
            "[\nDESIGNATOR\nR1\n*\n]\n"
            "[\nDESIGNATOR\nU9\n*\n]\n"
            "(\nNET1\nR1-1 PART-1 Input\nU9-3 PART-3 Input\n)\n"
        )
        self.snapshot.merge_netlist(nl)
        self.assertEqual(self.snapshot.netlist_only_refs, ["U9"])
        self.assertTrue(any("U9" in w for w in self.snapshot.warnings))


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
