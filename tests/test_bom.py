"""BOM 层回归：真实导出文件 + 合成两版差异。

真实文件 `tests/fixtures/bom_eis_v1.csv` 由客户端 `sch_ManufactureData.getBomFile(name,'csv')`
导出（UTF-16LE / tab 分隔 / 29 行料号 / 10 列），是 EIS Board 工程的 BOM。
差分用例由这段真实文本派生，不手搓格式。
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from boardgate.bomdiff import (  # noqa: E402
    BOM_PART_ADDED, BOM_PART_REMOVED, BOM_SPEC_CHANGED, compare_bom, diff_bom,
)
from boardgate.parse.bom import BomFormatError, designator_index, parse_bom_text, read_bom  # noqa: E402
from boardgate.parse.eprj3 import parse_project  # noqa: E402
from boardgate.diff import diff_snapshots  # noqa: E402
from boardgate.rules import run_rules  # noqa: E402
from boardgate.parse.netlist import read_netlist  # noqa: E402

FIX = REPO / "tests" / "fixtures"
BOM_CSV = FIX / "bom_eis_v1.csv"

HEADER = "No.\tQuantity\tComment\tDesignator\tFootprint\tValue\tManufacturer Part\tManufacturer\tSupplier Part\tSupplier"


def _row(no, qty, comment, refs, fp, value, mpn=""):
    return f"{no}\t{qty}\t{comment}\t{','.join(refs)}\t{fp}\t{value}\t{mpn}\t\t\t"


class RealBomParseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table = read_bom(BOM_CSV)
        cls.idx = designator_index(cls.table)

    def test_shape(self):
        self.assertEqual(len(self.table.lines), 29)
        self.assertEqual(sum(len(l.designators) for l in self.table.lines),
                         sum(l.quantity for l in self.table.lines))
        self.assertEqual(self.table.columns[3], "Designator")

    def test_first_line(self):
        first = self.table.lines[0]
        self.assertEqual(first.comment, "Device_C")
        self.assertEqual(first.value, "1p")
        self.assertEqual(first.quantity, 8)
        self.assertIn("C15", first.designators)

    def test_designator_lookup(self):
        self.assertEqual(self.idx["R2"].value, "10k")
        self.assertEqual(self.idx["U8"].comment, "AD5933_AD5933")

    def test_utf8_tab_variant(self):
        text = ("No.\tQuantity\tComment\tDesignator\tFootprint\tValue\n"
                "1\t2\tDevice_R\tR1,R2\tR_0805\t10k\n")
        table = parse_bom_text(text)
        self.assertEqual(len(table.lines), 1)
        self.assertEqual(table.lines[0].designators, ["R1", "R2"])

    def test_missing_designator_column_rejected(self):
        with self.assertRaises(BomFormatError):
            parse_bom_text("No.\tQuantity\tComment\n1\t2\tDevice_R\n")


class BomDiffTest(unittest.TestCase):
    def setUp(self):
        self.base = read_bom(BOM_CSV)
        # 用真实文本改三处：删 C2 整行、把 R3 组值改掉、新增一颗 C24
        raw = BOM_CSV.read_text(encoding="utf-16-le").lstrip("\ufeff")
        rows = raw.replace("\r\n", "\n").split("\n")
        keep = [r for r in rows if r and "C2\t" not in r.replace("22u", "@@")]
        self.text_dropped = "\n".join([r for r in rows if not r.startswith("2\t")])
        self.text_spec = "\n".join(
            [r.replace("\t1k\t", "\t2.2k\t") if r.startswith("15\t") else r for r in rows]
        )
        self.text_added = self.text_dropped + "\n" + _row(30, 1, "Device_C", ["C24"], "C_0805", "1u")

    def test_removed_line(self):
        new = parse_bom_text(self.text_dropped)
        events = diff_bom(self.base, new)
        kinds = {e.kind for e in events}
        self.assertIn(BOM_PART_REMOVED, kinds)
        self.assertTrue(any(e.key == "C2" for e in events))

    def test_spec_change_detected(self):
        new = parse_bom_text(self.text_spec)
        events = diff_bom(self.base, new)
        spec = [e for e in events if e.kind == BOM_SPEC_CHANGED]
        self.assertEqual(len(spec), 3)   # R3, R17, R18 三个位号各自报
        self.assertIn("1k", spec[0].summary)

    def test_added_line_and_counts(self):
        new = parse_bom_text(self.text_added)
        result = compare_bom(self.base, new)
        self.assertIn(BOM_PART_ADDED, result.kinds())
        self.assertEqual(result.summary().get(BOM_PART_ADDED), 1)

    def test_identity_is_empty(self):
        self.assertEqual(diff_bom(self.base, self.base), [])


class BomRuleWiringTest(unittest.TestCase):
    def test_r009_surfaces_bom_changes(self):
        old = parse_project(FIX / "w3_sample")
        new = parse_project(FIX / "w3_changed")
        old.merge_netlist(read_netlist(FIX / "w3_sample" / "netlist-truth.Protel2.txt"))
        new.merge_netlist(read_netlist(FIX / "w3_changed" / "netlist-truth.Protel2.txt"))

        base = read_bom(BOM_CSV)
        dropped = parse_bom_text("\n".join(
            r for r in BOM_CSV.read_text(encoding="utf-16-le").lstrip("\ufeff").replace("\r\n", "\n").split("\n")
            if not r.startswith("2\t")
        ))
        report = run_rules(old, new, diff_snapshots(old, new), bom_diff=compare_bom(base, dropped))
        r009 = [f for f in report.findings if f.rule_id == "R009"]
        self.assertTrue(r009)
        self.assertTrue(all(f.severity in ("warn", "info") for f in r009))

    def test_no_bom_no_rule(self):
        old = parse_project(FIX / "w3_sample")
        new = parse_project(FIX / "w3_changed")
        report = run_rules(old, new, diff_snapshots(old, new))
        self.assertEqual([f for f in report.findings if f.rule_id == "R009"], [])


if __name__ == "__main__":  # pragma: no cover
    unittest.main()
