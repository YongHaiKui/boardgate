"""规则门禁回归：确定性的「该不该拦」。

真值对仍是 w3_sample → w3_changed。另用 deepcopy 改快照造三类边界：
去耦减少但未清空（应 warn）、位号重复（应 block）、网表陈旧（应 block）。
这些改动只动 IR 对象，不碰盘上夹具。
"""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from boardgate.diff import BLOCK, INFO, WARN, diff_snapshots  # noqa: E402
from boardgate.model import Component  # noqa: E402
from boardgate.parse import parse_project  # noqa: E402
from boardgate.parse.netlist import parse_protel_netlist, read_netlist  # noqa: E402
from boardgate.rules import component_kind, is_power_net, run_rules  # noqa: E402

FIX = REPO / "tests" / "fixtures"


def _snap(name: str, with_netlist: bool = True):
    snap = parse_project(FIX / name)
    if with_netlist:
        snap.merge_netlist(read_netlist(FIX / name / "netlist-truth.Protel2.txt"))
    return snap


class RealDeltaGateTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = _snap("w3_sample")
        cls.new = _snap("w3_changed")
        cls.report = run_rules(cls.old, cls.new, diff_snapshots(cls.old, cls.new))

    def test_verdict_blocks(self):
        self.assertEqual(self.report.verdict(), "block")
        self.assertTrue(self.report.blocked)

    def test_r001_removal(self):
        r001 = [f for f in self.report.findings if f.rule_id == "R001"]
        self.assertEqual(len(r001), 1)
        self.assertEqual(r001[0].severity, BLOCK)
        self.assertIn("C1", r001[0].detail)

    def test_r002_decoupling_cleared(self):
        r002 = [f for f in self.report.findings if f.rule_id == "R002"]
        self.assertEqual(len(r002), 1)
        self.assertIn("GND", r002[0].detail)
        self.assertEqual(r002[0].severity, BLOCK)

    def test_r003_value_change_is_warn(self):
        r003 = [f for f in self.report.findings if f.rule_id == "R003"]
        self.assertEqual(len(r003), 1)
        self.assertEqual(r003[0].severity, WARN)
        self.assertIn("4.7k", r003[0].detail)

    def test_markdown_shape(self):
        md = self.report.markdown()
        self.assertIn("设计门禁", md)
        self.assertIn("`R001`", md)
        self.assertIn("verdict = `block`", md)


class NoChangeGateTest(unittest.TestCase):
    def test_same_version_passes(self):
        snap = _snap("w3_sample")
        report = run_rules(snap, snap, diff_snapshots(snap, snap))
        self.assertEqual(report.findings, [])
        self.assertEqual(report.verdict(), "pass")
        self.assertIn("🟢", report.markdown())


class DegradeTest(unittest.TestCase):
    def test_netlist_missing_degrades_instead_of_failing(self):
        old = _snap("w3_sample", with_netlist=False)
        new = _snap("w3_changed", with_netlist=False)
        report = run_rules(old, new, diff_snapshots(old, new))
        r006 = [f for f in report.findings if f.rule_id == "R006"]
        self.assertEqual(len(r006), 1)
        self.assertEqual(r006[0].severity, INFO)
        # 连通性未知时不允许出网络级判定
        self.assertEqual([f for f in report.findings if f.rule_id == "R002"], [])


class SyntheticEdgeTest(unittest.TestCase):
    def test_partial_decoupling_loss_is_warn(self):
        # 旧版 GND 挂 C1 + C2 两个电容；新版 C1 被删、C2 还在 → 减少但未清空，应 warn 而不是 block
        cap2 = Component(
            id="cap2", sheet_uuid="s", ref="C2", value="100nF", device_name=None,
            device_uuid=None, footprint_name="0402", part_id="CapAcitance.1",
            multi_part_group=None, mirrored=False, rotation=0, x=0, y=0,
            symbol_name="CapAcitance",
        )
        old = _snap("w3_sample")
        new = _snap("w3_changed")
        for snap in (old, new):
            snap.components.append(copy.deepcopy(cap2))
            next(n for n in snap.nets if n["name"] == "GND")["pins"].append(
                {"ref": "C2", "pin": "1", "part": "CAP_0402", "io": "Input"}
            )
        report = run_rules(old, new, diff_snapshots(old, new))
        r002 = [f for f in report.findings if f.rule_id == "R002"]
        self.assertEqual(len(r002), 1)
        self.assertEqual(r002[0].severity, WARN)
        self.assertIn("2 → 1", r002[0].detail)

    def test_duplicate_designator_blocks(self):
        old = _snap("w3_sample")
        new = _snap("w3_changed")
        dup = copy.deepcopy(new)
        next(c for c in dup.electrical_components() if c.ref == "R3").ref = "R1"
        report = run_rules(old, dup, diff_snapshots(old, dup))
        r008 = [f for f in report.findings if f.rule_id == "R008"]
        self.assertEqual(len(r008), 1)
        self.assertEqual(r008[0].severity, BLOCK)

    def test_stale_netlist_blocks(self):
        old = _snap("w3_sample")
        new = _snap("w3_changed")
        stale = copy.deepcopy(new)
        stale.merge_netlist(parse_protel_netlist(
            "PROTEL NETLIST 2.0\n[\nDESIGNATOR\nU9\n*\n]\n(\nNET1\nU9-1 PART-1 Input\n)\n"
        ))
        report = run_rules(old, stale, diff_snapshots(old, stale))
        r006 = [f for f in report.findings if f.rule_id == "R006"]
        self.assertEqual(r006[0].severity, BLOCK)
        self.assertIn("U9", r006[0].detail)


class ClassificationTest(unittest.TestCase):
    def test_power_net_names(self):
        for name in ("3V3", "5V", "VCC", "VBAT", "+12V"):
            self.assertTrue(is_power_net(name), name)
        for name in ("GND", "A", "SENSE", "UART_TX"):
            self.assertFalse(is_power_net(name), name)

    def test_component_kind_from_symbol_and_value(self):
        base = dict(
            id="x", sheet_uuid="s", ref="X1", device_name=None, device_uuid=None,
            footprint_name=None, part_id=None, multi_part_group=None,
            mirrored=False, rotation=0, x=0, y=0,
        )
        self.assertEqual(component_kind(Component(value="100nF", symbol_name="CapAcitance", **base)), "cap")
        self.assertEqual(component_kind(Component(value="10k", symbol_name="电阻", **base)), "res")
        self.assertEqual(component_kind(Component(value="", symbol_name=None, **base)), "other")


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
