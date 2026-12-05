"""hintdesk — candidate-honest hint issuance and touch-page delivery.

Public surface
--------------
Library            immutable puzzle content (fields, statements, pages, questions)
Engine             the shared issuance rules (used by both routes and the auditor)
Booklet            route A — precompiled branches for an external hint-giver
InnerOffice        route B — holds usable material, answers from a receipt live
Station            serves a reader, builds/continues receipts
Verifier           independent replay of a receipt under each hypothesised truth
Curator            intake that vets a new library and reports fulfilment
Handoff            optional ordered public-paragraph output for the touch room
BrailleTable       same-table six-dot cell encoding and line-by-line read-back
PressRoom          width planning, deterministic embossing and read-back ledger
TouchDelivery      same-shift allocation, vouchers, reread and paper audit
"""

from .content import ContentError, Field, Library, Page, Question, Statement
from .engine import (
    CHANGED, FINAL, LIVE, PICKUP, REFUSED, SPENT, WITHDRAWN,
    Decision, Delivered, Engine, Step, content_of,
)
from .receipts import Receipt, ReceiptError
from .booklet import Booklet, CannotFulfil
from .desk import InnerOffice
from .station import BookletRouteAdapter, OfficeRouteAdapter, Station
from .verify import ReplayReport, Verifier
from .handoff import (
    HANDOFF_SCHEMA, Handoff, HandoffError, PublicSegment, StepAccounting,
    build_handoff, segments_from_receipt, verify_handoff,
)
from .braille import BrailleCell, BrailleTable, BrailleTableError, CellLine
from .pressroom import (
    PAPERS, PaperSpec, PressResult, PressRoom, ProductionPlan, PlannedLine,
)
from .delivery import (
    CLASS_RECOGNIZED_FORMS, A_REREAD_ID, LAST_CLASS_ID, SHIFT_DATE, ClassVoucher,
    CONTINUATION_FORM, UNIFIED_BOOK_FORM, SINGLE_SEGMENT_FORM,
    DeliveryLedger, PaperInventory, PaperSheet, RereadReservation,
    decide_a_reread, voucher_from_press, verify_delivery_bundle,
    continuous_required_columns,
)
from .curator import (
    Curator, FulfilmentReport, PickupCheck, RoundOutcome,
)

__all__ = [
    "ContentError", "Field", "Library", "Page", "Question", "Statement",
    "CHANGED", "FINAL", "LIVE", "PICKUP", "REFUSED", "SPENT", "WITHDRAWN",
    "Decision", "Delivered", "Engine", "Step", "content_of",
    "Receipt", "ReceiptError", "Booklet", "CannotFulfil", "InnerOffice",
    "BookletRouteAdapter", "OfficeRouteAdapter", "Station",
    "ReplayReport", "Verifier",
    "HANDOFF_SCHEMA", "Handoff", "HandoffError", "PublicSegment",
    "StepAccounting", "build_handoff", "segments_from_receipt",
    "verify_handoff",
    "BrailleCell", "BrailleTable", "BrailleTableError", "CellLine",
    "PAPERS", "PaperSpec", "PressResult", "PressRoom", "ProductionPlan",
    "PlannedLine",
    "CLASS_RECOGNIZED_FORMS", "A_REREAD_ID", "LAST_CLASS_ID", "SHIFT_DATE",
    "ClassVoucher",
    "CONTINUATION_FORM", "UNIFIED_BOOK_FORM", "SINGLE_SEGMENT_FORM",
    "DeliveryLedger", "PaperInventory", "PaperSheet", "RereadReservation",
    "decide_a_reread", "voucher_from_press", "verify_delivery_bundle",
    "continuous_required_columns",
    "Curator", "FulfilmentReport", "PickupCheck", "RoundOutcome",
]
