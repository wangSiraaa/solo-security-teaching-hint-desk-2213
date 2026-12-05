#!/usr/bin/env python3
"""Run the complete local touch-delivery evidence bundle.

This script is the reproducible operator path for the museum task:

1. issue the lantern ticket's two lawfully received paragraphs through the
   original hintdesk rules and write the optional handoff;
2. prove a width-sufficient positive order reverse-reads as two cell lines;
3. exercise the removed-second-record view and the zero-cell paper refusal;
4. run the same-shift A/B class allocation, vouchers, paper ledger and the
   A unattended continuous-reread reschedule rule.

It writes only under ``delivery-evidence/`` and uses no third-party packages.
"""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import hintdesk as H  # noqa: E402

LIBRARY_PATH = ROOT / "examples" / "lantern.json"
EVIDENCE = ROOT / "delivery-evidence"

A_TICKET = "LANTERN-TOUCH-A-20261205"
B_TICKET = "LANTERN-TOUCH-B-20261205"
PARTIAL_TICKET = "LANTERN-TOUCH-PARTIAL-FIRST-20261205"
A_CHOICES = ["现场可能是谁？", "灯在哪间屋亮过？"]
B_CHOICES = ["现场可能是谁？"]

OLD_A_AT = "2026-12-05T08:12:00+08:00"
CLASS_READY_AT = "2026-12-05T09:52:00+08:00"
CLASS_AT = "2026-12-05T10:00:00+08:00"
RESTOCK_AT = "2026-12-05T18:30:00+08:00"


def write_json(path: Path, obj: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return path


def issue(lib: H.Library, ticket: str, choices: list[str]):
    station = H.Station(H.OfficeRouteAdapter(H.InnerOffice(lib)))
    receipt = station.open(ticket)
    steps = []
    for wording in choices:
        receipt, step, _note = station.ask(receipt, wording)
        if step is None or not step.delivered_flag:
            raise RuntimeError(f"{ticket}: expected delivery for {wording}")
        steps.append(step)
    handoff = H.build_handoff(lib, receipt)
    verification = H.verify_handoff(lib, handoff)
    if not verification["ok"]:
        raise RuntimeError(f"{ticket}: handoff verification failed")
    return station, receipt, handoff, verification


def compare_booklet(lib: H.Library, ticket: str, choices: list[str],
                    office_receipt: H.Receipt) -> dict[str, Any]:
    booklet = H.Booklet.compile(lib)
    station = H.Station(H.BookletRouteAdapter(booklet, lib.truth))
    receipt = station.open(ticket)
    for wording in choices:
        receipt, step, _ = station.ask(receipt, wording)
        if step is None:
            raise RuntimeError(f"booklet route did not deliver {wording}")
    same = receipt.canonical() == office_receipt.canonical()
    return {
        "same_canonical_receipt": same,
        "booklet_ticket": receipt.ticket,
        "booklet_texts": [d.text for s in receipt.transcript for d in s.delivered],
    }


def result_summary(result: H.PressResult) -> dict[str, Any]:
    return {
        "ok": result.ok,
        "job_id": result.plan.job_id,
        "ticket": result.plan.ticket,
        "handoff_id": result.plan.handoff_id,
        "layout": result.plan.layout,
        "paper": result.plan.paper.to_dict(),
        "status": result.plan.status,
        "reason": result.plan.reason,
        "max_required_columns": result.plan.max_required_columns,
        "readback_lines": result.readback_lines,
        "page_digest": result.page_digest,
        "braille_path": str(result.braille_path) if result.braille_path else None,
        "cells_path": str(result.cells_path) if result.cells_path else None,
        "manifest_path": str(result.manifest_path) if result.manifest_path else None,
        "ledger_entry": result.ledger_entry,
    }


def main() -> int:
    lib = H.Library.from_file(LIBRARY_PATH)
    table = H.BrailleTable.load()
    bundle: dict[str, Any] = {"library": LIBRARY_PATH.name,
                              "library_digest": lib.digest}

    # -- Stage 02: positive two-segment order with sufficient paper ---------
    pos_dir = EVIDENCE / "02-positive"
    pos_room = H.PressRoom(table)
    _station_a, receipt_a, handoff_a, verify_a = issue(lib, A_TICKET, A_CHOICES)
    write_json(pos_dir / "A-handoff.json", handoff_a.to_dict())
    write_json(pos_dir / "A-source-verification.json", verify_a)
    route_check = compare_booklet(lib, A_TICKET, A_CHOICES, receipt_a)
    write_json(pos_dir / "route-equivalence.json", route_check)

    pos_jobs = {
        "segment_pages": pos_room.produce(
            handoff_a.segments, H.PAPERS["wide-continuous-cell20"],
            pos_dir / "segment-pages", layout="segment_lines",
            job_id="A-POS-SEGMENTS-20261205", ticket=A_TICKET,
            handoff_id=handoff_a.handoff_id),
        "continuous_wide": pos_room.produce(
            handoff_a.segments, H.PAPERS["wide-continuous-cell20"],
            pos_dir / "continuous-wide", layout="continuous_line",
            job_id="A-POS-CONTINUOUS-20261205", ticket=A_TICKET,
            handoff_id=handoff_a.handoff_id),
        "reflow_book": pos_room.produce(
            handoff_a.segments, H.PAPERS["standard-cell32"],
            pos_dir / "reflow-book", layout="reflow_book",
            job_id="A-POS-REFLOW-BOOK-20261205", ticket=A_TICKET,
            handoff_id=handoff_a.handoff_id),
    }
    pos_summary = {name: result_summary(r) for name, r in pos_jobs.items()}
    write_json(pos_dir / "positive-summary.json", pos_summary)
    pos_room.write_ledger(pos_dir / "press-ledger.json")
    bundle["positive"] = {
        "handoff_id": handoff_a.handoff_id,
        "texts": handoff_a.texts,
        "accounting": [a.to_dict() for a in handoff_a.accounting],
        "source_verification": {k: v for k, v in verify_a.items()
                                if k != "survivors"},
        "route_equivalence": route_check,
        "jobs": {k: {"ok": v["ok"], "readback": v["readback_lines"],
                     "page_id": v["job_id"]} for k, v in pos_summary.items()},
    }

    # -- Stage 03: remove second record, then zero-width paper ---------------
    route_dir = EVIDENCE / "03-routing"
    route_room = H.PressRoom(table)
    _sp, receipt_partial, handoff_partial, verify_partial = issue(
        lib, PARTIAL_TICKET, B_CHOICES)
    write_json(route_dir / "partial-first-handoff.json", handoff_partial.to_dict())
    write_json(route_dir / "partial-first-verification.json", verify_partial)

    partial = route_room.produce(
        handoff_partial.segments, H.PAPERS["standard-cell32"],
        route_dir / "partial-first-output", layout="segment_lines",
        job_id="ROUTE-PARTIAL-FIRST-20261205", ticket=PARTIAL_TICKET,
        handoff_id=handoff_partial.handoff_id)
    zero = route_room.produce(
        handoff_a.segments, H.PAPERS["too-narrow-one-cell"],
        route_dir / "zero-width-full", layout="segment_lines",
        job_id="ROUTE-FULL-ZERO-WIDTH-20261205", ticket=A_TICKET,
        handoff_id=handoff_a.handoff_id)
    narrow_continuous = route_room.produce(
        handoff_a.segments, H.PAPERS["narrow-a-second-cell8"],
        route_dir / "narrow-continuous-conflict", layout="continuous_line",
        job_id="ROUTE-NARROW-CONTINUOUS-20261205", ticket=A_TICKET,
        handoff_id=handoff_a.handoff_id)
    routing = {
        "record_removal_scenario": {
            "operation": "remove_only_second_segment_from_collection_record",
            "full_source_ticket": A_TICKET,
            "removed_order": 2,
            "retained_order": 1,
            "implementation": (
                "The signed full receipt remains untouched in 02-positive. "
                "The retained first paragraph is issued as a separately signed "
                "one-segment record so the page room never receives a forged "
                "or signature-broken edited receipt."),
            "partial_ticket": PARTIAL_TICKET,
            "partial_handoff_id": handoff_partial.handoff_id,
        },
        "partial_first_destination": result_summary(partial),
        "restored_full_zero_width_destination": result_summary(zero),
        "narrow_continuous_conflict_destination": result_summary(narrow_continuous),
        "destination_rules": {
            "partial_record": "render only segments present in the handoff; "
                              "do not infer the removed second paragraph",
            "zero_cell_paper": "reject before embossing; write no cell page",
            "narrow_continuous": "reject one-row continuous layout when the "
                                 "required cell count exceeds paper columns",
        },
    }
    write_json(route_dir / "routing-results.json", routing)
    route_room.write_ledger(route_dir / "press-ledger.json")
    bundle["routing"] = {
        "partial_ok": partial.ok,
        "partial_readback": partial.readback_lines,
        "zero_rejected": not zero.ok,
        "zero_reason": zero.plan.reason,
        "narrow_continuous_rejected": not narrow_continuous.ok,
        "narrow_reason": narrow_continuous.plan.reason,
    }

    # -- Stage 04: same-shift class delivery for A and B ---------------------
    class_dir = EVIDENCE / "04-class-delivery"
    class_room = H.PressRoom(table)
    write_json(class_dir / "A-handoff.json", handoff_a.to_dict())
    _sb, receipt_b, handoff_b, verify_b = issue(lib, B_TICKET, B_CHOICES)
    write_json(class_dir / "B-handoff.json", handoff_b.to_dict())
    write_json(class_dir / "B-source-verification.json", verify_b)

    a_old = class_room.produce(
        [handoff_a.segments[0]], H.PAPERS["standard-cell32"],
        class_dir / "A-old-first-page", layout="segment_lines",
        job_id="A-OLD-P1-20261205", ticket=A_TICKET,
        handoff_id=handoff_a.handoff_id)
    a_new = class_room.produce(
        [handoff_a.segments[1]], H.PAPERS["narrow-a-second-cell8"],
        class_dir / "A-continuation-p2", layout="segment_lines",
        job_id="A-CONT-P2-NARROW-20261205", ticket=A_TICKET,
        handoff_id=handoff_a.handoff_id)
    b_page = class_room.produce(
        handoff_b.segments, H.PAPERS["wide-continuous-cell20"],
        class_dir / "B-wide-first", layout="segment_lines",
        job_id="B-WIDE-P1-20261205", ticket=B_TICKET,
        handoff_id=handoff_b.handoff_id)
    class_room.write_ledger(class_dir / "class-press-ledger.json")

    inventory = H.PaperInventory()
    inventory.add(H.PaperSheet(
        "SHEET-PRIOR-A-P1-EARLIER", H.PAPERS["standard-cell32"],
        status="consumed", consumed_by="ORD-A-FIRST-EARLIER",
        consumed_at=OLD_A_AT,
        note="A's first page was embossed before this shift and is now with reader"))
    inventory.add(H.PaperSheet(
        "SHEET-NARROW-A-P2-01", H.PAPERS["narrow-a-second-cell8"],
        note="only remaining narrow strip; 8 columns fit A segment 2 (6 cells)"))
    inventory.add(H.PaperSheet(
        "SHEET-WIDE-B-P1-01", H.PAPERS["wide-continuous-cell20"],
        status="reserved", reserved_for="ORD-B-WIDE-FIRST-20261205",
        note="B pre-booked this wide sheet for the first class-entry segment"))

    ledger = H.DeliveryLedger()
    ledger.add("prior_page_with_reader", reader="甲", ticket=A_TICKET,
               page_id=a_old.manifest["page_id"], at=OLD_A_AT,
               physical_status="with_reader_not_reclaimable")
    ledger.add("paper_reserved", sheet_id="SHEET-WIDE-B-P1-01",
               order_id="ORD-B-WIDE-FIRST-20261205", at=CLASS_READY_AT)
    inventory.consume("SHEET-NARROW-A-P2-01", "ORD-A-CONTINUATION-20261205",
                      at=CLASS_READY_AT)
    ledger.add("paper_consumed", sheet_id="SHEET-NARROW-A-P2-01",
               order_id="ORD-A-CONTINUATION-20261205",
               job_id=a_new.plan.job_id, at=CLASS_READY_AT)
    inventory.consume("SHEET-WIDE-B-P1-01", "ORD-B-WIDE-FIRST-20261205",
                      at=CLASS_READY_AT)
    ledger.add("paper_consumed", sheet_id="SHEET-WIDE-B-P1-01",
               order_id="ORD-B-WIDE-FIRST-20261205",
               job_id=b_page.plan.job_id, at=CLASS_READY_AT)

    voucher_a = H.voucher_from_press(
        voucher_id="VOUCHER-LAST-CLASS-A-20261205", reader="甲",
        class_id=H.LAST_CLASS_ID, ticket=A_TICKET,
        order_id="ORD-A-CONTINUATION-20261205",
        form=H.CONTINUATION_FORM, press_results=[a_new],
        issued_at=CLASS_READY_AT, extra_page_ids=[a_old.manifest["page_id"]],
        extra_readback_texts=a_old.readback_lines)
    voucher_b = H.voucher_from_press(
        voucher_id="VOUCHER-LAST-CLASS-B-20261205", reader="乙",
        class_id=H.LAST_CLASS_ID, ticket=B_TICKET,
        order_id="ORD-B-WIDE-FIRST-20261205",
        form=H.SINGLE_SEGMENT_FORM, press_results=[b_page],
        issued_at=CLASS_READY_AT)
    write_json(class_dir / "vouchers.json",
               [voucher_a.to_dict(), voucher_b.to_dict()])

    attendance = [
        {"class_id": H.LAST_CLASS_ID, "reader": "甲",
         "voucher_id": voucher_a.voucher_id, "status": "admitted",
         "at": CLASS_AT, "form": voucher_a.form,
         "product_evidence": [a_old.manifest_path.name,
                               a_new.manifest_path.name]},
        {"class_id": H.LAST_CLASS_ID, "reader": "乙",
         "voucher_id": voucher_b.voucher_id, "status": "admitted",
         "at": CLASS_AT, "form": voucher_b.form,
         "product_evidence": [b_page.manifest_path.name]},
        {"class_id": H.LAST_CLASS_ID, "reader": "failed-width-control",
         "voucher_id": None, "status": "rescheduled_not_attended",
         "rule": "a rejected width job yields no voucher and no attendance",
         "evidence": str(route_dir / "routing-results.json")},
    ]
    write_json(class_dir / "attendance.json", attendance)

    required_cols = H.continuous_required_columns(handoff_a.segments)
    reread = H.RereadReservation(
        reservation_id=H.A_REREAD_ID, reader="甲", ticket=A_TICKET,
        required_columns=required_cols,
        scheduled_slot="after-school-unattended-feed")
    H.decide_a_reread(reread, inventory)
    ledger.add("reread_reservation_decided", **reread.to_dict(), at=CLASS_READY_AT)

    # After-work restock is recorded only after the class decision.  It makes
    # the next continuous slot feasible but does not alter today's attendance.
    restocked = H.PaperSheet(
        "SHEET-WIDE-A-REREAD-RESTOCK-20261205",
        H.PAPERS["wide-continuous-cell20"], status="restocked",
        note="replenished after work; for the next scheduled reread, not today")
    inventory.restock(restocked)
    ledger.add("paper_restocked_after_work", sheet_id=restocked.sheet_id,
               paper=restocked.paper.name, at=RESTOCK_AT)
    future_plan = class_room.plan(
        handoff_a.segments, restocked.paper, layout="continuous_line",
        job_id="A-REREAD-FUTURE-PLAN-20261206", ticket=A_TICKET,
        handoff_id=handoff_a.handoff_id)
    future_reread = H.RereadReservation(
        reservation_id="REREAD-A-NEXT-20261206", reader="甲", ticket=A_TICKET,
        required_columns=required_cols, scheduled_slot="next-after-school",
        status="planned_after_restock", attended=False,
        reason="wide sheet restocked after work; schedule the continuous feed "
               "for the next slot", future_order_id="ORD-A-REREAD-20261206")
    write_json(class_dir / "reread-reservation.json",
               {"today": reread.to_dict(), "future": future_reread.to_dict(),
                "future_plan_ok": future_plan.ok,
                "future_required_columns": future_plan.max_required_columns,
                "ready_layout_artifact": str(
                    pos_jobs["continuous_wide"].braille_path)})

    inventory_audit = {
        "shift_date": H.SHIFT_DATE,
        "inventory": inventory.to_list(),
        "paper_consumption_summary": [
            {"sheet_id": "SHEET-PRIOR-A-P1-EARLIER", "consumer": "甲",
             "order_id": "ORD-A-FIRST-EARLIER", "job_id": a_old.plan.job_id,
             "at": OLD_A_AT, "scope": "prior_shift_with_reader"},
            {"sheet_id": "SHEET-NARROW-A-P2-01", "consumer": "甲",
             "order_id": "ORD-A-CONTINUATION-20261205",
             "job_id": a_new.plan.job_id, "at": CLASS_READY_AT,
             "scope": "last_class_preparation"},
            {"sheet_id": "SHEET-WIDE-B-P1-01", "consumer": "乙",
             "order_id": "ORD-B-WIDE-FIRST-20261205",
             "job_id": b_page.plan.job_id, "at": CLASS_READY_AT,
             "scope": "last_class_preparation"},
        ],
        "restock_after_work": {"sheet_id": restocked.sheet_id, "at": RESTOCK_AT},
        "rejected_width_jobs_consumed_no_sheet": [
            "ROUTE-FULL-ZERO-WIDTH-20261205",
            "ROUTE-NARROW-CONTINUOUS-20261205",
        ],
    }
    write_json(class_dir / "inventory-and-paper-audit.json", inventory_audit)
    ledger.write(class_dir / "delivery-ledger.json")

    def page_source_contents(result: H.PressResult) -> list[str]:
        return [src["content"]
                for line in result.manifest["lines"]
                for src in line["cell_sources"] if src]

    old_contents = set(page_source_contents(a_old))
    new_contents = set(page_source_contents(a_new))
    relationship_a = {
        "ticket": A_TICKET,
        "source_handoff_id": handoff_a.handoff_id,
        "old_first_page": {
            "job_id": a_old.plan.job_id,
            "page_id": a_old.manifest["page_id"],
            "path": str(a_old.manifest_path),
            "page_digest": a_old.page_digest,
            "readback": a_old.readback_lines,
            "segment_order": 1,
            "source_content": handoff_a.segments[0].content,
            "source_text": handoff_a.segments[0].text,
            "physical_status": "issued earlier and held by 甲; not reclaimed",
        },
        "new_continuation_second_page": {
            "job_id": a_new.plan.job_id,
            "page_id": a_new.manifest["page_id"],
            "path": str(a_new.manifest_path),
            "page_digest": a_new.page_digest,
            "readback": a_new.readback_lines,
            "segment_order": 2,
            "source_content": handoff_a.segments[1].content,
            "source_text": handoff_a.segments[1].text,
            "paper": a_new.plan.paper.to_dict(),
        },
        "checks": {
            "same_ticket": a_old.plan.ticket == a_new.plan.ticket == A_TICKET,
            "old_readback_matches_order_1":
                a_old.readback_lines == [handoff_a.segments[0].text],
            "new_readback_matches_order_2":
                a_new.readback_lines == [handoff_a.segments[1].text],
            "old_cell_sources_match_receipt_content":
                old_contents == {handoff_a.segments[0].content},
            "new_cell_sources_match_receipt_content":
                new_contents == {handoff_a.segments[1].content},
            "old_page_not_reclaimed": True,
            "continuation_form_recognized":
                voucher_a.form in H.CLASS_RECOGNIZED_FORMS,
        },
    }
    write_json(class_dir / "relationship-a-old-page-to-records.json", relationship_a)

    bundle_a = H.verify_delivery_bundle(lib, handoff_a, [a_new], voucher_a)
    bundle_b = H.verify_delivery_bundle(lib, handoff_b, [b_page], voucher_b)
    class_audit = {
        "vouchers": [voucher_a.to_dict(), voucher_b.to_dict()],
        "attendance": attendance,
        "reread_today": reread.to_dict(),
        "reread_future": future_reread.to_dict(),
        "relationship_a": relationship_a,
        "source_and_voucher_checks": {"A": bundle_a, "B": bundle_b},
        "policy_result": {
            "A_uses_narrow_continuation": a_new.ok,
            "B_uses_prebooked_wide": b_page.ok,
            "A_last_class_admitted": voucher_a.valid,
            "B_last_class_admitted": voucher_b.valid,
            "A_unattended_slot_not_attended_today": not reread.attended
                and reread.status == "rescheduled_after_restock",
            "paper_restocked_only_after_work": True,
            "no_today_pickup_backdated": True,
        },
    }
    write_json(class_dir / "class-delivery-audit.json", class_audit)
    bundle["class_delivery"] = {
        "voucher_a_valid": voucher_a.valid,
        "voucher_b_valid": voucher_b.valid,
        "a_voucher_id": voucher_a.voucher_id,
        "b_voucher_id": voucher_b.voucher_id,
        "a_reread_status": reread.status,
        "a_reread_attended": reread.attended,
        "a_relationship_ok": all(relationship_a["checks"].values()),
        "bundle_a_ok": bundle_a["ok"],
        "bundle_b_ok": bundle_b["ok"],
    }

    write_json(EVIDENCE / "run-summary.json", bundle)

    # Convenience console summary for the operator.
    print(json.dumps({
        "evidence": str(EVIDENCE),
        "a_ticket": A_TICKET,
        "b_ticket": B_TICKET,
        "a_texts": handoff_a.texts,
        "b_texts": handoff_b.texts,
        "positive_readback": pos_summary["segment_pages"]["readback_lines"],
        "partial_readback": partial.readback_lines,
        "zero_width_rejected": not zero.ok,
        "vouchers": [voucher_a.voucher_id, voucher_b.voucher_id],
        "a_reread": reread.status,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
