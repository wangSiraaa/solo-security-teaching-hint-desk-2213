"""Optional, reader-public handoff from the hint desk to the braille room.

The normal ``round`` command already reports how many distinct answers each
pickup removed.  A duty officer may additionally ask for a *handoff package*:
the ordered public paragraphs the ticket actually lawfully received, together
with the signed receipt that lets the same local library and the original
rules replay and independently check the source.

The package is deliberately narrow:

* ``segments`` contains only verbatim ``Delivered.text`` values in issue
  order -- the words that may become a touch page;
* ``receipt`` is the existing tamper-evident public transcript (no truth, no
  page ids);
* ``accounting`` carries candidate counts per observed step, never the answer
  lists themselves.

The braille renderer consumes ``segments`` only.  Question banks, unclaimed
branches, hypotheses and answer sets stay in the desk/verifier side and are
never laid into a cell page.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping

from .engine import Engine, Step
from .receipts import Receipt
from .util import digest
from .verify import Verifier

HANDOFF_SCHEMA = "hintdesk.touch-handoff/v1"


class HandoffError(ValueError):
    """A handoff is malformed or does not replay under the original rules."""


@dataclass(frozen=True)
class PublicSegment:
    """One actually delivered public paragraph and its position on a ticket."""

    segment_id: str
    order: int
    text: str
    content: str
    wording: str
    status: str
    step_index: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "segment_id": self.segment_id,
            "order": self.order,
            "text": self.text,
            "content": self.content,
            "wording": self.wording,
            "status": self.status,
            "step_index": self.step_index,
        }

    @staticmethod
    def from_dict(d: Mapping[str, Any]) -> "PublicSegment":
        return PublicSegment(
            segment_id=str(d["segment_id"]),
            order=int(d["order"]),
            text=str(d["text"]),
            content=str(d["content"]),
            wording=str(d["wording"]),
            status=str(d["status"]),
            step_index=int(d["step_index"]),
        )


@dataclass(frozen=True)
class StepAccounting:
    """Candidate count change for one transcript step."""

    index: int
    wording: str
    kind: str
    status: str
    stage: int
    delivered: bool
    before_count: int
    after_count: int
    eliminated_count: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "wording": self.wording,
            "kind": self.kind,
            "status": self.status,
            "stage": self.stage,
            "delivered": self.delivered,
            "candidates_before": self.before_count,
            "candidates_after": self.after_count,
            "eliminated_count": self.eliminated_count,
        }

    @staticmethod
    def from_dict(d: Mapping[str, Any]) -> "StepAccounting":
        return StepAccounting(
            index=int(d["index"]),
            wording=str(d["wording"]),
            kind=str(d["kind"]),
            status=str(d["status"]),
            stage=int(d["stage"]),
            delivered=bool(d["delivered"]),
            before_count=int(d["candidates_before"]),
            after_count=int(d["candidates_after"]),
            eliminated_count=int(d["eliminated_count"]),
        )


@dataclass(frozen=True)
class Handoff:
    handoff_id: str
    schema: str
    ticket: str
    puzzle_id: str
    library_digest: str
    receipt: Receipt
    segments: tuple[PublicSegment, ...]
    accounting: tuple[StepAccounting, ...]
    verification: Mapping[str, Any]

    # -- serialization ------------------------------------------------------
    def to_dict(self) -> dict[str, Any]:
        return {
            "handoff_id": self.handoff_id,
            "schema": self.schema,
            "ticket": self.ticket,
            "puzzle_id": self.puzzle_id,
            "library_digest": self.library_digest,
            "receipt": self.receipt.to_json(),
            "segments": [s.to_dict() for s in self.segments],
            "accounting": [a.to_dict() for a in self.accounting],
            "verification": dict(self.verification),
        }

    def to_json(self, *, indent: int | None = 2) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=indent)

    def write_json(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.to_json() + "\n", encoding="utf-8")
        return path

    @staticmethod
    def from_dict(d: Mapping[str, Any]) -> "Handoff":
        try:
            receipt = Receipt.from_json(d["receipt"])
            segments = tuple(PublicSegment.from_dict(x) for x in d.get("segments", ()))
            accounting = tuple(StepAccounting.from_dict(x) for x in d.get("accounting", ()))
        except (KeyError, TypeError, ValueError) as exc:
            raise HandoffError(f"malformed handoff: {exc}") from exc
        return Handoff(
            handoff_id=str(d.get("handoff_id", "")),
            schema=str(d.get("schema", HANDOFF_SCHEMA)),
            ticket=str(d["ticket"]),
            puzzle_id=str(d.get("puzzle_id", receipt.puzzle_id)),
            library_digest=str(d.get("library_digest", receipt.library)),
            receipt=receipt,
            segments=segments,
            accounting=accounting,
            verification=dict(d.get("verification", {})),
        )

    @staticmethod
    def load(path: str | Path) -> "Handoff":
        return Handoff.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def content_id(self) -> str:
        """Deterministic id over every field except the id itself."""
        body = {k: v for k, v in self.to_dict().items() if k != "handoff_id"}
        return "HO-" + digest(body)[:16]

    @property
    def texts(self) -> list[str]:
        return [s.text for s in self.segments]


def segments_from_receipt(receipt: Receipt) -> tuple[PublicSegment, ...]:
    """Extract the ordered public paragraphs from a signed receipt."""
    out: list[PublicSegment] = []
    order = 0
    for step_index, step in enumerate(receipt.transcript):
        if not step.delivered_flag:
            continue
        for delivered in step.delivered:
            order += 1
            out.append(PublicSegment(
                segment_id=f"{receipt.ticket}#seg-{order:02d}",
                order=order,
                text=delivered.text,
                content=delivered.content,
                wording=step.wording,
                status=step.status,
                step_index=step_index,
            ))
    return tuple(out)


def build_handoff(lib: Library, receipt: Receipt, *,
                  material: Iterable[str] | None = None) -> Handoff:
    """Build a verified handoff for one ticket's final receipt.

    The receipt is replayed with the independent verifier before the package is
    emitted.  Candidate counts are recomputed with the same public engine and
    the same material ledger used by the issuing routes.
    """
    if receipt.library != lib.digest:
        raise HandoffError(
            f"receipt library {receipt.library!r} does not match {lib.digest!r}")
    if receipt.puzzle_id != lib.puzzle_id:
        raise HandoffError(
            f"receipt puzzle {receipt.puzzle_id!r} does not match {lib.puzzle_id!r}")

    verifier = Verifier(lib, material=material)
    replay = verifier.replay(receipt)
    if not replay.survivors:
        raise HandoffError("receipt reproduces under no library world")

    engine: Engine = verifier.engine
    accounting: list[StepAccounting] = []
    prefix: tuple[Step, ...] = ()
    for index, step in enumerate(receipt.transcript):
        before = set(engine.candidate_answers(prefix))
        prefix = prefix + (step,)
        after = set(engine.candidate_answers(prefix))
        eliminated = before - after
        accounting.append(StepAccounting(
            index=index,
            wording=step.wording,
            kind=step.kind,
            status=step.status,
            stage=step.stage,
            delivered=step.delivered_flag,
            before_count=len(before),
            after_count=len(after),
            eliminated_count=len(eliminated),
        ))

    segments = segments_from_receipt(receipt)
    handoff = Handoff(
        handoff_id="",
        schema=HANDOFF_SCHEMA,
        ticket=receipt.ticket,
        puzzle_id=receipt.puzzle_id,
        library_digest=receipt.library,
        receipt=receipt,
        segments=segments,
        accounting=tuple(accounting),
        verification={
            "replay_ok": True,
            "survivor_count": replay.count,
            "rule": "hintdesk.engine/delivery_map+v1",
            "material_withheld_count": len(engine.material()),
        },
    )
    object.__setattr__(handoff, "handoff_id", handoff.content_id())
    return handoff


def verify_handoff(lib: Library, handoff: Handoff | Mapping[str, Any], *,
                    material: Iterable[str] | None = None,
                    check_id: bool = True) -> dict[str, Any]:
    """Independently replay a handoff's source and check its public segments.

    Returns the full survivor summary for the audit/duty side.  The handoff
    file itself need not contain those answers.
    """
    if isinstance(handoff, Mapping):
        handoff = Handoff.from_dict(handoff)

    if check_id and handoff.handoff_id and handoff.handoff_id != handoff.content_id():
        raise HandoffError("handoff id/integrity check failed")
    if handoff.library_digest != lib.digest:
        raise HandoffError("handoff belongs to a different library")
    if handoff.puzzle_id != lib.puzzle_id:
        raise HandoffError("handoff belongs to a different puzzle")

    # Re-parsing invokes Receipt.from_json and checks the receipt signature.
    receipt = Receipt.from_json(handoff.receipt.to_json())
    verifier = Verifier(lib, material=material)
    report = verifier.replay(receipt)
    if not report.survivors:
        raise HandoffError("handoff receipt does not replay under any world")

    expected_segments = segments_from_receipt(receipt)
    actual_segments = tuple(handoff.segments)
    if actual_segments != expected_segments:
        raise HandoffError(
            "handoff segments do not match the signed receipt's delivered pages")

    expected_accounting: list[StepAccounting] = []
    engine = verifier.engine
    prefix: tuple[Step, ...] = ()
    for index, step in enumerate(receipt.transcript):
        before = set(engine.candidate_answers(prefix))
        prefix = prefix + (step,)
        after = set(engine.candidate_answers(prefix))
        expected_accounting.append(StepAccounting(
            index=index, wording=step.wording, kind=step.kind,
            status=step.status, stage=step.stage,
            delivered=step.delivered_flag,
            before_count=len(before), after_count=len(after),
            eliminated_count=len(before - after),
        ))
    if tuple(handoff.accounting) != tuple(expected_accounting):
        raise HandoffError("handoff candidate accounting does not recompute")

    return {
        "ok": True,
        "handoff_id": handoff.handoff_id,
        "ticket": receipt.ticket,
        "segment_count": len(actual_segments),
        "segment_texts": [s.text for s in actual_segments],
        "survivors": [list(a) for a in report.survivors],
        "survivor_count": report.count,
    }
