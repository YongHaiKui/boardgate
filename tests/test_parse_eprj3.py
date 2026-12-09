"""解析层回归测试：用 W1 真实工程目录做夹具，不 mock 任何数据。

运行：python -m unittest discover -s tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "src"))

from boardgate.parse import parse_project, parse_record, split_documents  # noqa: E402
from boardgate.parse.records import RecordFormatError  # noqa: E402

FIXTURE = REPO / "tests" / "fixtures" / "w1_sample"
INDEX = FIXTURE / "boardgate_w1_1796733326132.eprj3"
PAGE = FIXTURE / "sch" / "Schematic1" / "P1.esch2"


class RecordLayerTest(unittest.TestCase):
    def test_parse_record_splits_shell_and_payload(self):
        line = (
            '{"type":"COMPONENT","ticket":29,"id":"48151abb942fb619"}||'
            '{"partId":"pid8a0e77bacb214e","x":0,"y":0,"rotation":0,"isMirror":false}|'
        )
        rec = parse_record(line)
        self.assertEqual(rec.type, "COMPONENT")
        self.assertEqual(rec.id, "48151abb942fb619")
        self.assertEqual(rec.value("partId"), "pid8a0e77bacb214e")
        self.assertFalse(rec.value("isMirror"))

    def test_trailing_terminator_is_not_part_of_json(self):
        rec = parse_record('{"type":"META","id":"META"}||{"title":"P1","zIndex":1}|')
        self.assertEqual(rec.value("title"), "P1")

    def test_blank_lines_are_skipped(self):
        self.assertIsNone(parse_record("   "))

    def test_missing_separator_raises(self):
        with self.assertRaises(RecordFormatError):
            parse_record('{"type":"META"}')

    def test_documents_are_split_by_dochead(self):
        docs = split_documents(PAGE.read_text(encoding="utf-8", errors="replace").splitlines())
        types = [d.doc_type for d in docs]
        self.assertEqual(types, ["SYMBOL", "DEVICE", "BLOB", "SCH_PAGE"])
        page = docs[-1]
        self.assertEqual(page.uuid, "622e882866c07620")
        self.assertEqual(len(page.of_type("COMPONENT")), 1)


class ProjectParseTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snap = parse_project(FIXTURE)

    def test_index_metadata(self):
        self.assertEqual(self.snap.project.name, "boardgate_w1_1796733326132")
        self.assertEqual(self.snap.project.format, "folder")
        self.assertEqual(len(self.snap.project.boards), 1)
        self.assertEqual(len(self.snap.project.pcbs), 1)

    def test_both_sheets_are_parsed(self):
        self.assertEqual(len(self.snap.sheets), 2)
        names = {s.schematic_name for s in self.snap.sheets}
        self.assertEqual(names, {"Schematic1", "Schematic2"})

    def test_sheet_uuid_is_primary_key_not_title(self):
        # W1 实测：两张图页同名 P1，但 uuid 不同 —— 解析器必须以 uuid 区分
        titles = {s.title for s in self.snap.sheets}
        self.assertEqual(titles, {"P1"})
        self.assertEqual(len({s.uuid for s in self.snap.sheets}), 2)

    def test_title_block_component_per_sheet(self):
        self.assertEqual(len(self.snap.components), 2)
        for comp in self.snap.components:
            self.assertEqual(comp.device_name, "Drawing-Symbol_A4")
            self.assertIsNotNone(comp.sheet_uuid)
            self.assertIsNone(comp.ref)  # 标题栏符号没有位号
        self.assertEqual(len(self.snap.components_by_ref()), 0)

    def test_no_warnings_on_clean_fixture(self):
        self.assertEqual(self.snap.warnings, [])

    def test_snapshot_serialises(self):
        text = self.snap.to_json()
        self.assertIn('"schema": "boardgate-ir/0.4"', text)
        self.assertIn("Drawing-Symbol_A4", text)


class ComponentFixtureTest(unittest.TestCase):
    """w2_component 夹具由 tools/make_component_fixture.py 生成，已过官方 format validate。"""

    FIX = REPO / "tests" / "fixtures" / "w2_component"

    def test_fixture_exists(self):
        self.assertTrue((self.FIX / "sch" / "Schematic1" / "P1.esch2").exists(),
                        "夹具缺失，先跑 python tools/make_component_fixture.py")

    def test_reference_and_value_are_extracted(self):
        snap = parse_project(self.FIX)
        refs = snap.components_by_ref()
        self.assertIn("U1", refs)
        comp = refs["U1"][0]
        self.assertEqual(comp.value, "100nF")
        self.assertEqual(comp.sheet_uuid, "622e882866c07620")

    def test_untouched_sheet_still_has_no_reference(self):
        snap = parse_project(self.FIX)
        by_sheet = {s.uuid: s for s in snap.sheets}
        self.assertEqual(len(by_sheet), 2)
        other = [c for c in snap.components if c.sheet_uuid != "622e882866c07620"]
        self.assertEqual(len(other), 1)
        self.assertIsNone(other[0].ref)


if __name__ == "__main__":
    unittest.main()


