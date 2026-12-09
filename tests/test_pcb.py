"""PCB 层回归：真实 `.epcb2` 解析 + 两版差分 + 线宽规则。

两版夹具都由客户端 `pcb_PrimitiveLine.create/modify` 真实画出（不是手写的 epcb2）：
- `w7_pcb`：3V3 6mil / GND 10mil / A 20mil，全在顶层（L1），铜层 2 层；
- `w7_pcb_changed`：3V3 → 4mil（低于 6mil 工艺下限）、GND → 8mil、底层新增一条 GND 12mil。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from boardgate.audit import audit_snapshot  # noqa: E402
from boardgate.diff import BLOCK, WARN, diff_snapshots  # noqa: E402
from boardgate.parse import parse_project  # noqa: E402
from boardgate.parse.netlist import read_netlist  # noqa: E402
from boardgate.rules import run_rules  # noqa: E402

FIX = REPO / "tests" / "fixtures"


def _snap(name: str, netlist: bool = True):
    snap = parse_project(FIX / name)
    if netlist:
        snap.merge_netlist(read_netlist(FIX / name / "netlist-truth.Protel2.txt"))
    return snap


class PcbParseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = _snap("w7_pcb")

    def test_layers(self):
        self.assertEqual(len(self.snap.pcb.in_use_copper()), 2)
        self.assertEqual([l.layer_type for l in self.snap.pcb.in_use_copper()], ["TOP", "BOTTOM"])

    def test_tracks(self):
        tracks = {t.net: t for t in self.snap.pcb.tracks}
        self.assertEqual(len(tracks), 3)
        self.assertEqual(tracks["3V3"].width_mil, 6.0)
        self.assertEqual(tracks["GND"].width_mil, 10.0)
        self.assertEqual(tracks["A"].width_mil, 20.0)
        self.assertEqual(tracks["3V3"].layer_id, 1)

    def test_min_width_and_index(self):
        self.assertEqual(self.snap.pcb.min_width(), 6.0)
        self.assertEqual(sorted(self.snap.pcb.to_dict()["nets_with_tracks"]), ["3V3", "A", "GND"])

    def test_empty_pcb_tolerated(self):
        snap = parse_project(FIX / "w1_sample")
        self.assertIsNotNone(snap.pcb)          # 文件在，只是没有铜层/走线
        self.assertEqual(snap.pcb.tracks, [])


class PcbDiffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = _snap("w7_pcb")
        cls.new = _snap("w7_pcb_changed")
        cls.diff = diff_snapshots(cls.old, cls.new)

    def test_width_events(self):
        widths = [e for e in self.diff.events if e.kind == "pcb_track_width_changed"]
        self.assertEqual(len(widths), 2)
        self.assertTrue(all(e.severity == WARN for e in widths))

    def test_track_added(self):
        added = [e for e in self.diff.events if e.kind == "pcb_track_added"]
        self.assertEqual(len(added), 1)
        self.assertIn("GND", added[0].summary)

    def test_no_layer_event(self):
        self.assertEqual([e for e in self.diff.events if e.kind == "pcb_copper_layers_changed"], [])

    def test_identity(self):
        self.assertEqual(diff_snapshots(self.old, self.old).kinds().get("pcb_track_width_changed"), None)


class PcbRuleTest(unittest.TestCase):
    def test_r010_blocks_below_process_limit(self):
        old, new = _snap("w7_pcb"), _snap("w7_pcb_changed")
        report = run_rules(old, new, diff_snapshots(old, new))
        r010 = [f for f in report.findings if f.rule_id == "R010"]
        self.assertEqual(len(r010), 2)
        severities = sorted(f.severity for f in r010)
        self.assertEqual(severities, ["block", "warn"])     # 4mil 阻断，8mil 只警告
        self.assertEqual(report.verdict(), "block")

    def test_r011_layer_change(self):
        old = _snap("w7_pcb")
        new = _snap("w7_pcb")
        # 造一层：铜层数 2 → 4（只改内存视图，不动盘上夹具）
        from boardgate.parse.pcb import PcbLayer
        new.pcb.layers = list(new.pcb.layers) + [
            PcbLayer(15, "SIGNAL", "Inner1", True),
            PcbLayer(16, "SIGNAL", "Inner2", True),
        ]
        report = run_rules(old, new, diff_snapshots(old, new))
        r011 = [f for f in report.findings if f.rule_id == "R011"]
        self.assertEqual(len(r011), 1)
        self.assertEqual(r011[0].severity, WARN)


class PcbAuditTest(unittest.TestCase):
    def test_a006_flags_thin_tracks(self):
        report = audit_snapshot(_snap("w7_pcb_changed"))
        a006 = [f for f in report.findings if f.rule_id == "A006"]
        self.assertEqual(len(a006), 1)
        self.assertIn("4mil", a006[0].detail)

    def test_a006_silent_on_good_board(self):
        report = audit_snapshot(_snap("w7_pcb"))
        self.assertEqual([f for f in report.findings if f.rule_id == "A006"], [])

    def test_a007_unrouted_net(self):
        snap = _snap("w7_pcb")
        # 把 A 网络的走线拿掉 → 应报「网络未布线」
        snap.pcb.tracks = [t for t in snap.pcb.tracks if t.net != "A"]
        report = audit_snapshot(snap)
        a007 = [f for f in report.findings if f.rule_id == "A007"]
        self.assertEqual(len(a007), 1)
        self.assertIn("A", a007[0].detail)

    def test_a007_silent_without_tracks(self):
        report = audit_snapshot(_snap("w3_sample"))
        self.assertEqual([f for f in report.findings if f.rule_id == "A007"], [])


class PcbFeatureParseTest(unittest.TestCase):
    """W8：焊盘 / 过孔 / 覆铜进 IR。"""

    @classmethod
    def setUpClass(cls):
        cls.snap = _snap("w8_pcb")

    def test_pads(self):
        pads = {p.number: p for p in self.snap.pcb.pads}
        self.assertEqual(sorted(pads), ["1", "2"])
        self.assertEqual(pads["1"].layer_id, 1)          # 顶层贴片
        self.assertEqual(pads["1"].net, "3V3")
        self.assertEqual(pads["1"].width_mil, 60.0)
        self.assertEqual(pads["2"].layer_id, 12)         # 多层通孔
        self.assertEqual(pads["2"].hole_type, "ROUND")   # 落盘是 dict，不是 API 的数组
        self.assertEqual(pads["2"].hole_mil, 35.0)
        self.assertTrue(pads["2"].plated)

    def test_vias(self):
        self.assertEqual(len(self.snap.pcb.vias), 1)
        via = self.snap.pcb.vias[0]
        self.assertEqual((via.net, via.hole_mil, via.diameter_mil), ("GND", 20.0, 40.0))
        self.assertEqual(via.ring_mil, 10.0)
        self.assertEqual(self.snap.pcb.min_via_ring(), 10.0)

    def test_pours(self):
        self.assertEqual(len(self.snap.pcb.pours), 1)
        pour = self.snap.pcb.pours[0]
        self.assertEqual((pour.net, pour.layer_id, pour.name), ("GND", 1, "GND_TOP"))
        self.assertEqual(pour.fill_method, "SOLID")
        self.assertEqual(pour.path, [["R", 3800, 2800, 1600, 1200, 0, 0]])

    def test_ir_counts(self):
        d = self.snap.pcb.to_dict()
        self.assertEqual((d["pads"], d["vias"], d["pours"]), (2, 1, 1))
        self.assertEqual(d["min_via_ring_mil"], 10.0)


class PcbFeatureDiffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.diff = diff_snapshots(_snap("w8_pcb"), _snap("w8_pcb_changed"))

    def test_pad_net_changed(self):
        ev = [e for e in self.diff.events if e.kind == "pcb_pad_net_changed"]
        self.assertEqual(len(ev), 1)
        self.assertEqual((ev[0].before, ev[0].after), ("3V3", "GND"))

    def test_via_size_changed(self):
        ev = [e for e in self.diff.events if e.kind == "pcb_via_size_changed"]
        self.assertEqual(len(ev), 1)
        self.assertEqual(ev[0].after["ring_mil"], 4.0)

    def test_via_added_and_no_removed(self):
        self.assertEqual(len([e for e in self.diff.events if e.kind == "pcb_via_added"]), 1)
        self.assertEqual(len([e for e in self.diff.events if e.kind == "pcb_via_removed"]), 0)

    def test_pour_removed(self):
        ev = [e for e in self.diff.events if e.kind == "pcb_pour_removed"]
        self.assertEqual(len(ev), 1)

    def test_no_pad_added_or_removed(self):
        kinds = self.diff.kinds()
        self.assertIsNone(kinds.get("pcb_pad_added"))
        self.assertIsNone(kinds.get("pcb_pad_removed"))


class PcbFeatureRuleTest(unittest.TestCase):
    def test_r012_blocks_thin_ring(self):
        old, new = _snap("w8_pcb"), _snap("w8_pcb_changed")
        report = run_rules(old, new, diff_snapshots(old, new))
        r012 = [f for f in report.findings if f.rule_id == "R012"]
        self.assertEqual(len(r012), 1)
        self.assertEqual(r012[0].severity, "block")

    def test_r012_ok_on_healthy_via_add(self):
        old = _snap("w8_pcb_changed")
        new = _snap("w8_pcb_changed")
        # 造一个环宽 10mil 的新增过孔
        from boardgate.parse.pcb import PcbVia
        new.pcb.vias = list(new.pcb.vias) + [
            PcbVia("x1", "3V3", 9000, 9000, 20, 40, "NORMAL", "")
        ]
        report = run_rules(old, new, diff_snapshots(old, new))
        self.assertEqual([f for f in report.findings if f.rule_id == "R012"], [])

    def test_r013_warns_on_pour_removed(self):
        old, new = _snap("w8_pcb"), _snap("w8_pcb_changed")
        report = run_rules(old, new, diff_snapshots(old, new))
        r013 = [f for f in report.findings if f.rule_id == "R013"]
        self.assertEqual(len(r013), 1)
        self.assertEqual(r013[0].severity, "warn")


class PcbFeatureAuditTest(unittest.TestCase):
    def test_a008(self):
        report = audit_snapshot(_snap("w8_pcb_changed"))
        a008 = [f for f in report.findings if f.rule_id == "A008"]
        self.assertEqual(len(a008), 1)
        self.assertIn("4mil", a008[0].detail)

    def test_a008_silent_on_healthy(self):
        report = audit_snapshot(_snap("w8_pcb"))
        self.assertEqual([f for f in report.findings if f.rule_id == "A008"], [])

    def test_a009_pour_net_unknown(self):
        snap = _snap("w8_pcb")
        snap.pcb.pours[0].net = "VIN_UNKNOWN"
        report = audit_snapshot(snap)
        self.assertEqual(len([f for f in report.findings if f.rule_id == "A009"]), 1)

    def test_a009_skipped_without_netlist(self):
        snap = _snap("w8_pcb", netlist=False)
        self.assertEqual([f for f in audit_snapshot(snap).findings if f.rule_id == "A009"], [])

    def test_a010_floating_pad(self):
        snap = _snap("w8_pcb")
        snap.pcb.pads[0].net = ""
        report = audit_snapshot(snap)
        self.assertEqual(len([f for f in report.findings if f.rule_id == "A010"]), 1)



if __name__ == "__main__":  # pragma: no cover
    unittest.main()

