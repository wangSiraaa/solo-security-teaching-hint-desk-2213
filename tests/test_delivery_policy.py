"""Same-shift delivery allocation, class vouchers and reread rules."""

import tempfile
import unittest
from pathlib import Path

import hintdesk as H
from test_handoff_output import drive_ticket, load_lantern


class DeliveryPolicyTests(unittest.TestCase):
    def test_class_allocation_vouchers_and_reread_reschedule(self):
        lib = load_lantern()
        _sa, _ra, a, _va = drive_ticket(
            lib, "DELIVERY-A", ["现场可能是谁？", "灯在哪间屋亮过？"])
        _sb, _rb, b, _vb = drive_ticket(
            lib, "DELIVERY-B", ["现场可能是谁？"])

        inventory = H.PaperInventory()
        inventory.add(H.PaperSheet(
            "SHEET-NARROW-A-P2", H.PAPERS["narrow-a-second-cell8"],
            note="only narrow strip sized for A segment 2"))
        inventory.add(H.PaperSheet(
            "SHEET-WIDE-B-P1", H.PAPERS["wide-continuous-cell20"],
            status="reserved", reserved_for="ORD-B-FIRST"))

        room = H.PressRoom()
        with tempfile.TemporaryDirectory() as td:
            a_old = room.produce(
                [a.segments[0]], H.PAPERS["standard-cell32"],
                Path(td) / "a-old", job_id="A-OLD-P1", ticket=a.ticket)
            a_new = room.produce(
                [a.segments[1]], H.PAPERS["narrow-a-second-cell8"],
                Path(td) / "a-new", job_id="A-CONT-P2", ticket=a.ticket)
            b_page = room.produce(
                [b.segments[0]], H.PAPERS["wide-continuous-cell20"],
                Path(td) / "b-wide", job_id="B-WIDE-P1", ticket=b.ticket)
            self.assertTrue(a_old.ok and a_new.ok and b_page.ok)

            inventory.consume("SHEET-NARROW-A-P2", "ORD-A-CONTINUATION",
                              at="2026-12-05T09:45:00+08:00")
            inventory.consume("SHEET-WIDE-B-P1", "ORD-B-FIRST",
                              at="2026-12-05T09:46:00+08:00")

            voucher_a = H.voucher_from_press(
                voucher_id="VOUCHER-A", reader="甲", class_id=H.LAST_CLASS_ID,
                ticket=a.ticket, order_id="ORD-A-CONTINUATION",
                form=H.CONTINUATION_FORM, press_results=[a_new],
                issued_at="2026-12-05T09:50:00+08:00",
                extra_page_ids=["A-OLD-P1"],
                extra_readback_texts=["甲在场。"])
            voucher_b = H.voucher_from_press(
                voucher_id="VOUCHER-B", reader="乙", class_id=H.LAST_CLASS_ID,
                ticket=b.ticket, order_id="ORD-B-FIRST",
                form=H.SINGLE_SEGMENT_FORM, press_results=[b_page],
                issued_at="2026-12-05T09:51:00+08:00")
            self.assertTrue(voucher_a.valid, voucher_a.reason)
            self.assertTrue(voucher_b.valid, voucher_b.reason)
            self.assertEqual(voucher_a.readback_texts,
                             ("甲在场。", "北屋亮过灯。"))
            self.assertEqual(voucher_b.readback_texts, ("甲在场。",))

            reread = H.RereadReservation(
                reservation_id=H.A_REREAD_ID, reader="甲", ticket=a.ticket,
                required_columns=H.delivery.continuous_required_columns(a.segments))
            self.assertEqual(reread.required_columns, 11)
            H.decide_a_reread(reread, inventory)
            self.assertEqual(reread.status, "rescheduled_after_restock")
            self.assertFalse(reread.attended)

            # After work a new wide sheet is restocked; it is a future slot,
            # never a backdated today pickup/attendance.
            inventory.restock(H.PaperSheet(
                "SHEET-WIDE-A-REREAD-RESTOCK",
                H.PAPERS["wide-continuous-cell20"], status="restocked",
                note="restocked after work"))
            future = H.RereadReservation(
                reservation_id="REREAD-A-FUTURE", reader="甲", ticket=a.ticket)
            H.decide_a_reread(future, inventory)
            self.assertIn("fulfillable", future.status)
            self.assertFalse(future.attended)

            bundle_a = H.verify_delivery_bundle(lib, a, [a_new], voucher_a)
            bundle_b = H.verify_delivery_bundle(lib, b, [b_page], voucher_b)
            self.assertTrue(bundle_a["ok"], bundle_a)
            self.assertTrue(bundle_b["ok"], bundle_b)

    def test_failed_width_result_cannot_make_class_voucher(self):
        lib = load_lantern()
        _s, _r, h, _v = drive_ticket(lib, "DELIVERY-FAIL", ["现场可能是谁？"])
        room = H.PressRoom()
        with tempfile.TemporaryDirectory() as td:
            result = room.produce(
                h.segments, H.PAPERS["too-narrow-one-cell"], td,
                job_id="FAIL-WIDTH")
            voucher = H.voucher_from_press(
                voucher_id="VOUCHER-FAIL", reader="甲",
                class_id=H.LAST_CLASS_ID, ticket=h.ticket, order_id="ORD-FAIL",
                form=H.SINGLE_SEGMENT_FORM, press_results=[result],
                issued_at="2026-12-05T09:50:00+08:00")
            self.assertFalse(voucher.valid)
            self.assertIn("readback", voucher.reason)


if __name__ == "__main__":
    unittest.main()
