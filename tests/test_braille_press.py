"""Same-table braille cell translation, layout width and read-back tests."""

import json
import os
import tempfile
import unittest
from pathlib import Path

import hintdesk as H
from conftest import EXAMPLES
from test_handoff_output import drive_ticket, load_lantern


class BrailleTableAndPressTests(unittest.TestCase):
    def setUp(self):
        self.lib = load_lantern()
        self.table = H.BrailleTable.load()
        self.room = H.PressRoom(self.table)

    def test_every_lantern_page_character_roundtrips_in_table(self):
        data = json.loads(Path(EXAMPLES, "lantern.json").read_text(encoding="utf-8"))
        for page in data["pages"].values():
            line = self.table.encode(page["text"])
            self.assertEqual(line.decoded, page["text"])
            self.assertEqual(self.table.decode_line(line.braille_unicode),
                             page["text"])

    def test_positive_two_segments_produce_readable_cell_pages(self):
        _s, _r, handoff, _v = drive_ticket(
            self.lib, "TEST-PRESS-OK",
            ["现场可能是谁？", "灯在哪间屋亮过？"])
        with tempfile.TemporaryDirectory() as td:
            result = self.room.produce(
                handoff.segments, H.PAPERS["wide-continuous-cell20"], td,
                layout="segment_lines", job_id="TEST-PRESS-TWO",
                ticket=handoff.ticket, handoff_id=handoff.handoff_id)
            self.assertTrue(result.ok, result.plan.reason)
            self.assertEqual(result.readback_lines,
                             ["甲在场。", "北屋亮过灯。"])
            reread = self.table.read_braille_file(result.braille_path)
            self.assertEqual(reread, result.readback_lines)
            manifest = json.loads(result.manifest_path.read_text(encoding="utf-8"))
            self.assertTrue(manifest["readback_ok"])
            sourced_orders = [
                cell["segment_order"] for line in manifest["lines"]
                for cell in line["cell_sources"] if cell]
            self.assertEqual(sourced_orders, [1] * 4 + [2] * 6)
            # The embossed artifact itself contains only cell glyphs.
            braille = result.braille_path.read_text(encoding="utf-8")
            self.assertNotIn("甲", braille)
            self.assertNotIn("北", braille)

    def test_continuous_layout_requires_wide_sheet(self):
        _s, _r, handoff, _v = drive_ticket(
            self.lib, "TEST-PRESS-CONT",
            ["现场可能是谁？", "灯在哪间屋亮过？"])
        wide = self.room.plan(
            handoff.segments, H.PAPERS["wide-continuous-cell20"],
            layout="continuous_line", job_id="WIDE-CONT")
        narrow = self.room.plan(
            handoff.segments, H.PAPERS["narrow-a-second-cell8"],
            layout="continuous_line", job_id="NARROW-CONT")
        self.assertTrue(wide.ok)
        self.assertEqual(wide.lines[0].required_columns, 11)
        self.assertFalse(narrow.ok)
        self.assertEqual(narrow.status, "rejected_width")
        self.assertIn("needs_11", narrow.reason)

    def test_zero_cell_paper_is_routed_to_rejected_without_page(self):
        _s, _r, handoff, _v = drive_ticket(
            self.lib, "TEST-PRESS-ZERO", ["现场可能是谁？"])
        with tempfile.TemporaryDirectory() as td:
            result = self.room.produce(
                handoff.segments, H.PAPERS["too-narrow-one-cell"], td,
                layout="segment_lines", job_id="ZERO")
            self.assertFalse(result.ok)
            self.assertEqual(result.ledger_entry["destination"],
                             "press-room:rejected-width")
            self.assertEqual(list(Path(td).glob("*")), [])

    def test_unknown_character_fails_loudly(self):
        with self.assertRaises(H.BrailleTableError):
            self.table.encode("外星文字")


if __name__ == "__main__":
    unittest.main()
