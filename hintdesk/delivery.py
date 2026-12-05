"""Operational delivery policy and audit records for the touch class.

This module turns verified handoffs and press results into the museum's
same-shift delivery method:

1. a reader who already holds a non-reclaimable first page may receive a
   narrow continuation for the next segment;
2. a pre-booked wide sheet stays allocated to the reader who booked it;
3. a class entry voucher is issued only after the produced cell page is read
   back through the same table and matches the ticket's issued segment;
4. an unattended continuous reread needs one wide strip containing both
   segments in one line; if no such sheet is available today, the reservation
   is rescheduled after restock and is never recorded as attended;
5. paper consumption and attendance are append-only audit events.

The policy is deterministic and has no clock or network dependency; the run
script supplies the scenario clock and writes the evidence bundle.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from .handoff import Handoff, PublicSegment, verify_handoff
from .pressroom import PAPERS, PaperSpec, PressResult
from .util import digest

SHIFT_DATE = "2026-12-05"
LAST_CLASS_ID = "TOUCH-LAST-CLASS-20261205"
A_REREAD_ID = "REREAD-A-CONTINUOUS-20261205"

CONTINUATION_FORM = "continuation_pair"
UNIFIED_BOOK_FORM = "unified_reflow_book"
SINGLE_SEGMENT_FORM = "single_readable_segment"

CLASS_RECOGNIZED_FORMS = {
    CONTINUATION_FORM,
    UNIFIED_BOOK_FORM,
    SINGLE_SEGMENT_FORM,
}


class DeliveryPolicyError(ValueError):
    """An order cannot be admitted under the same-shift delivery rules."""


@dataclass(frozen=True)
class PaperSheet:
    sheet_id: str
    paper: PaperSpec
    status: str = "available"          # available | reserved | consumed | restocked
    reserved_for: str = ""
    consumed_by: str = ""
    consumed_at: str = ""
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "sheet_id": self.sheet_id,
            "paper": self.paper.to_dict(),
            "status": self.status,
            "reserved_for": self.reserved_for,
            "consumed_by": self.consumed_by,
            "consumed_at": self.consumed_at,
            "note": self.note,
        }


@dataclass
class PaperInventory:
    sheets: dict[str, PaperSheet] = field(default_factory=dict)

    def add(self, sheet: PaperSheet) -> None:
        if sheet.sheet_id in self.sheets:
            raise DeliveryPolicyError(f"duplicate sheet {sheet.sheet_id}")
        self.sheets[sheet.sheet_id] = sheet

    def reserve(self, sheet_id: str, order_id: str, *, at: str) -> PaperSheet:
        sheet = self.sheets[sheet_id]
        if sheet.status not in ("available", "reserved"):
            raise DeliveryPolicyError(f"{sheet_id} is {sheet.status}")
        self.sheets[sheet_id] = PaperSheet(
            **{**sheet.to_dict(), "paper": sheet.paper,
               "status": "reserved", "reserved_for": order_id})
        return self.sheets[sheet_id]

    def consume(self, sheet_id: str, order_id: str, *, at: str) -> PaperSheet:
        sheet = self.sheets[sheet_id]
        if sheet.status not in ("available", "reserved"):
            raise DeliveryPolicyError(f"{sheet_id} is {sheet.status}")
        if sheet.reserved_for and sheet.reserved_for != order_id:
            raise DeliveryPolicyError(
                f"{sheet_id} reserved for {sheet.reserved_for}, not {order_id}")
        self.sheets[sheet_id] = PaperSheet(
            **{**sheet.to_dict(), "paper": sheet.paper,
               "status": "consumed", "reserved_for": sheet.reserved_for or order_id,
               "consumed_by": order_id, "consumed_at": at})
        return self.sheets[sheet_id]

    def restock(self, sheet: PaperSheet) -> PaperSheet:
        if sheet.status != "restocked":
            sheet = PaperSheet(**{**sheet.to_dict(), "status": "restocked"})
        self.add(sheet)
        return sheet

    def available_for_width(self, required_columns: int) -> list[PaperSheet]:
        return [s for s in self.sheets.values()
                if s.status in ("available", "restocked")
                and s.paper.columns >= required_columns]

    def to_list(self) -> list[dict[str, Any]]:
        return [s.to_dict() for s in self.sheets.values()]


@dataclass(frozen=True)
class ClassVoucher:
    voucher_id: str
    class_id: str
    reader: str
    ticket: str
    order_id: str
    form: str
    page_ids: tuple[str, ...]
    readback_texts: tuple[str, ...]
    issued_at: str
    valid: bool
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "voucher_id": self.voucher_id,
            "class_id": self.class_id,
            "reader": self.reader,
            "ticket": self.ticket,
            "order_id": self.order_id,
            "form": self.form,
            "recognized_forms": sorted(CLASS_RECOGNIZED_FORMS),
            "page_ids": list(self.page_ids),
            "readback_texts": list(self.readback_texts),
            "issued_at": self.issued_at,
            "valid": self.valid,
            "reason": self.reason,
        }


def voucher_from_press(*, voucher_id: str, reader: str, class_id: str,
                       ticket: str, order_id: str, form: str,
                       press_results: Sequence[PressResult], issued_at: str,
                       extra_page_ids: Sequence[str] = (),
                       extra_readback_texts: Sequence[str] = ()) -> ClassVoucher:
    """Create a class voucher only from successful, reverse-read pages."""
    if form not in CLASS_RECOGNIZED_FORMS:
        raise DeliveryPolicyError(f"class does not recognize form {form!r}")
    page_ids = list(extra_page_ids)
    texts = list(extra_readback_texts)
    for result in press_results:
        if not result.ok or not result.readback_lines or not result.manifest.get(
                "readback_ok"):
            return ClassVoucher(
                voucher_id=voucher_id, class_id=class_id, reader=reader,
                ticket=ticket, order_id=order_id, form=form,
                page_ids=tuple(page_ids), readback_texts=tuple(texts),
                issued_at=issued_at, valid=False,
                reason="press page missing or failed same-table readback")
        page_ids.append(result.page_digest and result.manifest["page_id"]
                        or result.plan.job_id)
        texts.extend(result.readback_lines)
    if not texts:
        return ClassVoucher(
            voucher_id=voucher_id, class_id=class_id, reader=reader,
            ticket=ticket, order_id=order_id, form=form,
            page_ids=tuple(page_ids), readback_texts=(),
            issued_at=issued_at, valid=False, reason="no readable page")
    return ClassVoucher(
        voucher_id=voucher_id, class_id=class_id, reader=reader,
        ticket=ticket, order_id=order_id, form=form,
        page_ids=tuple(page_ids), readback_texts=tuple(texts),
        issued_at=issued_at, valid=True)


@dataclass
class RereadReservation:
    reservation_id: str
    reader: str
    ticket: str
    required_layout: str = "continuous_line"
    required_columns: int = 11   # 4 + separator + 6 for the lantern pair
    status: str = "booked"       # booked | fulfilled | rescheduled_after_restock
    scheduled_slot: str = "after-school-unattended"
    attended: bool = False
    reason: str = ""
    future_order_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "reservation_id": self.reservation_id,
            "reader": self.reader,
            "ticket": self.ticket,
            "required_layout": self.required_layout,
            "required_columns": self.required_columns,
            "status": self.status,
            "scheduled_slot": self.scheduled_slot,
            "attended": self.attended,
            "reason": self.reason,
            "future_order_id": self.future_order_id,
        }


def continuous_required_columns(segments: Sequence[PublicSegment],
                                 *, separator_cells: int = 1) -> int:
    """Columns for one same-row continuous arrangement."""
    if not segments:
        return 0
    return sum(len(s.text) for s in segments) + separator_cells * (len(segments) - 1)


def decide_a_reread(reservation: RereadReservation,
                   inventory: PaperInventory) -> RereadReservation:
    """Apply the wide-feed rule and the no-backdating rule."""
    available = inventory.available_for_width(reservation.required_columns)
    if available:
        reservation.status = "fulfillable_after_restock_or_wide_sheet"
        reservation.reason = "a wide sheet meets the continuous cell requirement"
        return reservation
    reservation.status = "rescheduled_after_restock"
    reservation.attended = False
    reservation.reason = (
        f"no available sheet has {reservation.required_columns} columns; "
        "the only pre-class wide sheet is allocated to B's first segment and "
        "the narrow continuation cannot hold both segments in one continuous row")
    return reservation


class DeliveryLedger:
    """Append-only JSONL/JSON audit ledger for one delivery bundle."""

    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def add(self, event_type: str, **payload: Any) -> dict[str, Any]:
        event = {"seq": len(self.events) + 1, "event": event_type, **payload}
        self.events.append(event)
        return event

    def write(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.events, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path) -> "DeliveryLedger":
        ledger = cls()
        ledger.events = json.loads(Path(path).read_text(encoding="utf-8"))
        return ledger


def verify_delivery_bundle(lib, handoff: Handoff, press_results: Sequence[PressResult],
                          voucher: ClassVoucher | None = None) -> dict[str, Any]:
    """Cross-check source replay, every produced readback and voucher linkage."""
    source = verify_handoff(lib, handoff)
    produced_texts: list[str] = []
    for result in press_results:
        if result.ok:
            produced_texts.extend(result.readback_lines)
    checks = {
        "source_verification_ok": source["ok"],
        "source_ticket": source["ticket"],
        "source_texts": source["segment_texts"],
        "produced_readback_texts": produced_texts,
        "all_press_readbacks_ok": all(
            (not r.ok) or r.manifest.get("readback_ok") for r in press_results),
        "voucher_valid": voucher.valid if voucher else None,
    }
    if voucher is not None:
        checks["voucher_matches_ticket"] = voucher.ticket == handoff.ticket
        checks["voucher_texts_subset_of_source"] = all(
            text in source["segment_texts"] or
            any(text in source_text for source_text in source["segment_texts"])
            for text in voucher.readback_texts)
    checks["ok"] = (
        checks["source_verification_ok"]
        and checks["all_press_readbacks_ok"]
        and (voucher is None or (voucher.valid and checks["voucher_matches_ticket"]))
    )
    return checks


def ledger_id(prefix: str, payload: Mapping[str, Any]) -> str:
    return f"{prefix}-{digest(payload)[:12]}"
