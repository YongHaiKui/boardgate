"""差分引擎回归：用两版真实工程（w3_sample → w3_changed）做端到端断言。

两版之间只做了三件真实设计动作（都走客户端 API，不是手改文本）：
1. R2 值 10k → 4.7k
2. 删除去耦电容 C1（连带它的两段导线）
3. 新增 R3（10k/0603），接 3V3 与 GND

运行：python -m unittest discover -s tests -v
"""

from __future__ import annotations

import copy
import subprocess
import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from boardgate.diff import BLOCK, INFO, WARN, diff_snapshots  # noqa: E402
from boardgate.parse import parse_project  # noqa: E402
from boardgate.parse.netlist import parse_protel_netlist, read_netlist  # noqa: E402

BASE_DIR = REPO / "tests" / "fixtures" / "w3_sample"
CHANGED_DIR = REPO / "tests" / "fixtures" / "w3_changed"
BASE_NETLIST = BASE_DIR / "netlist-truth.Protel2.txt"
CHANGED_NETLIST = CHANGED_DIR / "netlist-truth.Protel2.txt"


def _snapshot(path: Path, netlist: Path | None = None):
    snap = parse_project(path)
    if netlist is not None:
        snap.merge_netlist(read_netlist(netlist))
    return snap


class SameVersionTest(unittest.TestCase):
    """同一版自比必须零事件——这是「不让 diff 产噪声」的底线。"""

    def test_identical_projects_produce_no_events(self):
        result = diff_snapshots(_snapshot(BASE_DIR, BASE_NETLIST), _snapshot(BASE_DIR, BASE_NETLIST))
        self.assertEqual(result.events, [])
        self.assertEqual(result.counts(), {BLOCK: 0, WARN: 0, INFO: 0})


class RealDeltaTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.old = _snapshot(BASE_DIR, BASE_NETLIST)
        cls.new = _snapshot(CHANGED_DIR, CHANGED_NETLIST)
        cls.result = diff_snapshots(cls.old, cls.new)

    def test_event_counts(self):
        kinds = self.result.kinds()
        self.assertEqual(kinds.get("component_removed"), 1)
        self.assertEqual(kinds.get("component_added"), 1)
        self.assertEqual(kinds.get("component_modified"), 1)
        self.assertEqual(kinds.get("net_pins_changed"), 3)
        self.assertEqual(self.result.counts()[BLOCK], 1)   # 删器件默认阻断

    def test_value_change_is_reported(self):
        mod = [e for e in self.result.events if e.kind == "component_modified"][0]
        self.assertEqual(mod.before, {"value": "10k"})
        self.assertEqual(mod.after, {"value": "4.7k"})
        self.assertIn("R2", mod.summary)

    def test_removed_component_is_block(self):
        removed = [e for e in self.result.events if e.kind == "component_removed"][0]
        self.assertEqual(removed.severity, BLOCK)
        self.assertIn("C1", removed.summary)

    def test_added_component_is_info(self):
        added = [e for e in self.result.events if e.kind == "component_added"][0]
        self.assertEqual(added.severity, INFO)
        self.assertIn("R3", added.summary)

    def test_net_pin_moves(self):
        by_net = {e.object_key: e for e in self.result.events if e.kind == "net_pins_changed"}
        self.assertEqual(set(by_net), {"A", "3V3", "GND"})
        self.assertIn("C1-1", by_net["A"].summary)
        self.assertIn("R3-1", by_net["3V3"].summary)
        self.assertIn("R3-2", by_net["GND"].summary)

    def test_drawing_symbol_never_enters_events(self):
        for e in self.result.events:
            self.assertNotIn("Drawing-Symbol", e.summary)

    def test_no_phony_footprint_change(self):
        # 改值会把库默认封装物化进属性表，不能因此报「封装变更」，只能记为未比对
        kinds = self.result.kinds()
        self.assertEqual(kinds.get("component_modified"), 1)
        self.assertTrue(any("封装" in n and "未比对" in n for n in self.result.notes))


class DirectionTest(unittest.TestCase):
    def test_reverse_direction_mirrors(self):
        old = _snapshot(CHANGED_DIR, CHANGED_NETLIST)
        new = _snapshot(BASE_DIR, BASE_NETLIST)
        result = diff_snapshots(old, new)
        kinds = result.kinds()
        self.assertEqual(kinds.get("component_removed"), 1)   # R3 被「删」
        self.assertEqual(kinds.get("component_added"), 1)     # C1 被「加」
        self.assertEqual(result.counts()[BLOCK], 1)


class NetlistMissingTest(unittest.TestCase):
    def test_connectivity_skipped_without_netlist(self):
        old = _snapshot(BASE_DIR)
        new = _snapshot(CHANGED_DIR)
        result = diff_snapshots(old, new)
        kinds = result.kinds()
        self.assertNotIn("net_pins_changed", kinds)
        self.assertEqual(kinds.get("connectivity_unavailable"), 1)
        self.assertTrue(result.notes)


class RenameAndReidentifyTest(unittest.TestCase):
    def test_net_rename_detected_when_pin_set_identical(self):
        old = _snapshot(BASE_DIR, BASE_NETLIST)
        new = copy.deepcopy(old)
        old_nl = read_netlist(BASE_NETLIST)
        renamed = old_nl.to_dict()
        for net in renamed["nets"]:
            if net["name"] == "A":
                net["name"] = "SENSE"
        text = _netlist_text(renamed)
        new.merge_netlist(parse_protel_netlist(text))
        result = diff_snapshots(old, new)
        names = [e for e in result.events if e.kind == "net_renamed"]
        self.assertEqual(len(names), 1)
        self.assertIn("A", names[0].summary)
        self.assertIn("SENSE", names[0].summary)
        self.assertNotIn("net_removed", result.kinds())
        self.assertNotIn("net_added", result.kinds())

    def test_reidentified_component_paired_by_ref(self):
        old = _snapshot(BASE_DIR, BASE_NETLIST)
        new = copy.deepcopy(old)
        target = next(c for c in new.components if c.ref == "R2")
        target.id = "deadbeefdeadbeef"
        result = diff_snapshots(old, new)
        kinds = result.kinds()
        self.assertEqual(kinds.get("component_reidentified"), 1)
        self.assertNotIn("component_removed", kinds)
        self.assertNotIn("component_added", kinds)


class CliExitTest(unittest.TestCase):
    def test_fail_on_block_returns_exit_1(self):
        code = (
            "import sys; sys.path.insert(0, r'%s');"
            "from boardgate.cli import main;"
            "sys.exit(main(['diff', r'%s', r'%s', '--fail-on', 'block', '--format', 'md']))"
            % (REPO / "src", BASE_DIR, CHANGED_DIR)
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 1, proc.stderr)

    def test_fail_on_none_returns_exit_0(self):
        code = (
            "import sys; sys.path.insert(0, r'%s');"
            "from boardgate.cli import main;"
            "sys.exit(main(['diff', r'%s', r'%s']))"
            % (REPO / "src", BASE_DIR, CHANGED_DIR)
        )
        proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)


def _netlist_text(netlist: dict) -> str:
    lines = ["PROTEL NETLIST 2.0"]
    for comp in netlist["components"]:
        lines.append("[")
        lines.append("DESIGNATOR")
        lines.append(comp["ref"])
        lines.append("*")
        lines.append("]")
    for net in netlist["nets"]:
        lines.append("(")
        lines.append(net["name"])
        for pin in net["pins"]:
            lines.append(f"{pin['ref']}-{pin['pin']} {pin.get('part') or 'PART'}-{pin['pin']} {pin.get('io') or 'Input'}")
        lines.append(")")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
