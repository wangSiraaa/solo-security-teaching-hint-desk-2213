"""Tests for the optional public handoff output and original rule replay."""

import json
import os
import tempfile
import unittest
from pathlib import Path

import hintdesk as H
from conftest import EXAMPLES


def load_lantern():
    return H.Library.from_file(os.path.join(EXAMPLES, "lantern.json"))


def drive_ticket(lib, ticket, choices):
    station = H.Station(H.OfficeRouteAdapter(H.InnerOffice(lib)))
    receipt = station.open(ticket)
    for wording in choices:
        receipt, step, _ = station.ask(receipt, wording)
        assert step is not None and step.delivered_flag
    handoff = H.build_handoff(lib, receipt)
    report = H.verify_handoff(lib, handoff)
    assert report["ok"]
    return station, receipt, handoff, report


class HandoffTests(unittest.TestCase):
    def test_round_handoff_reports_counts_and_order(self):
        lib = load_lantern()
        _station, receipt, handoff, report = drive_ticket(
            lib, "TEST-HANDOFF-A", ["现场可能是谁？", "灯在哪间屋亮过？"])
        self.assertEqual(handoff.ticket, receipt.ticket)
        self.assertEqual(handoff.texts, ["甲在场。", "北屋亮过灯。"])
        self.assertEqual([s.order for s in handoff.segments], [1, 2])
        counts = [(a.before_count, a.after_count,
                   a.eliminated_count) for a in handoff.accounting
                  if a.delivered]
        self.assertEqual(counts, [(120, 24, 96), (24, 6, 18)])
        self.assertEqual(report["survivor_count"], 6)
        # The handoff package is public-source data, not an answer leak.
        blob = json.dumps(handoff.to_dict(), ensure_ascii=False)
        for secret in ("candle", "p_candle", '"truth"', "answer"):
            self.assertNotIn(secret, blob)

    def test_handoff_json_roundtrip_and_tamper_detection(self):
        lib = load_lantern()
        _s, _r, handoff, _report = drive_ticket(
            lib, "TEST-HANDOFF-FILE", ["现场可能是谁？"])
        with tempfile.TemporaryDirectory() as td:
            path = handoff.write_json(Path(td) / "h.json")
            loaded = H.Handoff.load(path)
            self.assertTrue(H.verify_handoff(lib, loaded)["ok"])
            data = json.loads(path.read_text(encoding="utf-8"))
            data["segments"][0]["text"] = "被篡改的段落。"
            bad = Path(td) / "bad.json"
            bad.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            with self.assertRaises(H.HandoffError):
                H.verify_handoff(lib, H.Handoff.load(bad))

    def test_cli_round_can_write_optional_handoff(self):
        import contextlib
        import io
        from hintdesk.cli import main
        with tempfile.TemporaryDirectory() as td:
            handoff_path = Path(td) / "handoff.json"
            with contextlib.redirect_stdout(io.StringIO()):
                rc = main(["round", os.path.join(EXAMPLES, "lantern.json"),
                           "--route", "office", "--ticket", "CLI-HANDOFF",
                           "--handoff", str(handoff_path)])
            self.assertIsNone(rc)
            payload = json.loads(handoff_path.read_text(encoding="utf-8"))
            self.assertEqual([s["text"] for s in payload["segments"]],
                             ["甲在场。", "北屋亮过灯。"])
            self.assertEqual(
                [a["eliminated_count"] for a in payload["accounting"]
                 if a["delivered"]], [96, 18])


if __name__ == "__main__":
    unittest.main()
