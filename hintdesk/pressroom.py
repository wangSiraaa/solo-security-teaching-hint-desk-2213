"""The braille page-making room: width planning, embossing and read-back.

The press room is a deliberately narrow boundary.  It receives ordered
:class:`~hintdesk.handoff.PublicSegment` objects -- never the library, question
bank, receipt hypotheses or answer sets -- and renders only their verbatim
paragraph text through the one agreed cell table.

Every successful bundle contains:

* ``<page>.braille.txt`` -- the actual cell page, one Unicode braille line per
  planned line and nothing else;
* ``<page>.cells.txt`` -- a dot-matrix audit with the same-table reverse read;
* ``<page>.page.json`` -- machine-readable positions linking each cell back to
  its ticket segment/order/step.

The saved ``.braille.txt`` is read back through the same table before the press
ledger records the job as embossed.  A paper that cannot contain even one
non-empty cell is routed to ``rejected_width`` and writes no cell page.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .braille import BrailleCell, BrailleTable, CellLine, render_audit_sheet
from .handoff import PublicSegment
from .util import digest


class PressError(RuntimeError):
    """The page room cannot complete an embossing job."""


class PressReadbackError(PressError):
    """A produced cell page did not reverse-read to its source lines."""


@dataclass(frozen=True)
class PaperSpec:
    """A roll/sheet and the number of one-character cell columns it admits."""

    name: str
    columns: int
    width_mm: float
    cell_pitch_mm: float = 5.0
    margin_mm: float = 5.0

    @property
    def usable_width_mm(self) -> float:
        return max(0.0, self.width_mm - 2 * self.margin_mm)

    @classmethod
    def with_columns(cls, name: str, columns: int, *,
                      cell_pitch_mm: float = 5.0,
                      margin_mm: float = 5.0) -> "PaperSpec":
        width = 2 * margin_mm + columns * cell_pitch_mm
        return cls(name=name, columns=columns, width_mm=width,
                   cell_pitch_mm=cell_pitch_mm, margin_mm=margin_mm)

    @classmethod
    def physical(cls, name: str, width_mm: float, *,
                  cell_pitch_mm: float = 5.0,
                  margin_mm: float = 5.0) -> "PaperSpec":
        usable = width_mm - 2 * margin_mm
        columns = max(0, int(usable // cell_pitch_mm))
        return cls(name=name, columns=columns, width_mm=width_mm,
                   cell_pitch_mm=cell_pitch_mm, margin_mm=margin_mm)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "columns": self.columns,
            "width_mm": self.width_mm,
            "cell_pitch_mm": self.cell_pitch_mm,
            "margin_mm": self.margin_mm,
            "usable_width_mm": self.usable_width_mm,
        }


# Operational papers used by the museum scenario and the reproducible checks.
PAPERS: dict[str, PaperSpec] = {
    "standard-cell32": PaperSpec.with_columns("standard-cell32", 32),
    "wide-continuous-cell20": PaperSpec.with_columns("wide-continuous-cell20", 20),
    "narrow-a-second-cell8": PaperSpec.with_columns("narrow-a-second-cell8", 8),
    # A strip narrower than one 5 mm cell pitch; floor(negative/zero) is 0.
    "too-narrow-one-cell": PaperSpec(name="too-narrow-one-cell", columns=0,
                                     width_mm=3.0, margin_mm=0.0),
}


@dataclass(frozen=True)
class PlannedLine:
    line_id: str
    role: str
    segment_orders: tuple[int, ...]
    text: str
    cells: tuple[BrailleCell, ...]
    sources: tuple[Mapping[str, Any] | None, ...]
    required_columns: int

    @property
    def braille_unicode(self) -> str:
        return "".join(cell.unicode for cell in self.cells)

    @property
    def decoded(self) -> str:
        return "".join(cell.char for cell in self.cells)

    def to_manifest(self) -> dict[str, Any]:
        line = CellLine(text=self.text, cells=self.cells, sources=self.sources)
        out = line.to_manifest()
        out.update({
            "line_id": self.line_id,
            "role": self.role,
            "segment_orders": list(self.segment_orders),
            "required_columns": self.required_columns,
            "sources": list(self.sources),
        })
        return out


@dataclass(frozen=True)
class ProductionPlan:
    job_id: str
    ticket: str
    handoff_id: str | None
    layout: str
    paper: PaperSpec
    lines: tuple[PlannedLine, ...]
    ok: bool
    status: str
    reason: str = ""

    @property
    def max_required_columns(self) -> int:
        return max((line.required_columns for line in self.lines), default=0)

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "ticket": self.ticket,
            "handoff_id": self.handoff_id,
            "layout": self.layout,
            "paper": self.paper.to_dict(),
            "status": self.status,
            "ok": self.ok,
            "reason": self.reason,
            "max_required_columns": self.max_required_columns,
            "lines": [line.to_manifest() for line in self.lines],
        }


@dataclass
class PressResult:
    ok: bool
    plan: ProductionPlan
    ledger_entry: dict[str, Any]
    output_dir: Path | None = None
    braille_path: Path | None = None
    cells_path: Path | None = None
    manifest_path: Path | None = None
    manifest: dict[str, Any] = field(default_factory=dict)
    readback_lines: list[str] = field(default_factory=list)
    page_digest: str = ""


def _source_for(segment: PublicSegment, char_index: int) -> dict[str, Any]:
    return {
        "segment_id": segment.segment_id,
        "segment_order": segment.order,
        "step_index": segment.step_index,
        "content": segment.content,
        "char_index_in_segment": char_index,
    }


def _chunk_text(text: str, width: int) -> Iterable[str]:
    if width <= 0:
        yield text
        return
    for i in range(0, len(text), width):
        yield text[i:i + width]


class PressRoom:
    """Plan and (simulate deterministic) embossing of cell pages."""

    def __init__(self, table: BrailleTable | None = None):
        self.table = table or BrailleTable.load()
        self.ledger: list[dict[str, Any]] = []

    # -- planning -----------------------------------------------------------
    def plan(self, segments: Sequence[PublicSegment], paper: PaperSpec, *,
             layout: str = "segment_lines", job_id: str | None = None,
             ticket: str | None = None,
             handoff_id: str | None = None) -> ProductionPlan:
        segments = tuple(segments)
        if not segments:
            raise PressError("cannot make a page from an empty segment record")
        ticket = ticket or segments[0].segment_id.split("#", 1)[0]
        job_id = job_id or "PRESS-" + digest(
            {"ticket": ticket, "orders": [s.order for s in segments],
             "texts": [s.text for s in segments], "paper": paper.name,
             "layout": layout})[:16]

        lines: list[PlannedLine] = []
        if layout == "segment_lines":
            for seg in segments:
                sources = tuple(_source_for(seg, i) for i in range(len(seg.text)))
                rendered = self.table.encode(seg.text, sources=sources)
                lines.append(PlannedLine(
                    line_id=f"{job_id}-L{len(lines) + 1:02d}",
                    role="segment", segment_orders=(seg.order,),
                    text=seg.text, cells=rendered.cells, sources=sources,
                    required_columns=len(rendered.cells)))
        elif layout == "continuous_line":
            text_parts: list[str] = []
            sources: list[Mapping[str, Any] | None] = []
            orders: list[int] = []
            for pos, seg in enumerate(segments):
                if pos:
                    text_parts.append(" ")
                    sources.append(None)  # blank separator cell
                orders.append(seg.order)
                for i, _ch in enumerate(seg.text):
                    text_parts.append(seg.text[i])
                    sources.append(_source_for(seg, i))
            text = "".join(text_parts)
            rendered = self.table.encode(text, sources=tuple(sources))
            lines.append(PlannedLine(
                line_id=f"{job_id}-L01", role="continuous",
                segment_orders=tuple(orders), text=text,
                cells=rendered.cells, sources=tuple(sources),
                required_columns=len(rendered.cells)))
        elif layout == "reflow_book":
            for seg in segments:
                for chunk_index, chunk in enumerate(_chunk_text(seg.text, paper.columns)):
                    offset = chunk_index * paper.columns
                    sources = tuple(
                        _source_for(seg, offset + i) for i in range(len(chunk)))
                    rendered = self.table.encode(chunk, sources=sources)
                    lines.append(PlannedLine(
                        line_id=f"{job_id}-L{len(lines) + 1:02d}",
                        role="reflow", segment_orders=(seg.order,),
                        text=chunk, cells=rendered.cells, sources=sources,
                        required_columns=len(rendered.cells)))
        else:
            raise PressError(f"unknown layout {layout!r}")

        overflow = [line for line in lines
                    if line.required_columns > paper.columns]
        if paper.columns < 1 or overflow:
            if paper.columns < 1:
                reason = "paper_has_zero_cell_columns"
            else:
                longest = max(line.required_columns for line in overflow)
                reason = f"line_needs_{longest}_cells_paper_has_{paper.columns}"
            return ProductionPlan(
                job_id=job_id, ticket=ticket, handoff_id=handoff_id,
                layout=layout, paper=paper, lines=tuple(lines), ok=False,
                status="rejected_width", reason=reason)

        return ProductionPlan(
            job_id=job_id, ticket=ticket, handoff_id=handoff_id,
            layout=layout, paper=paper, lines=tuple(lines), ok=True,
            status="ready", reason="")

    # -- embossing ----------------------------------------------------------
    def produce(self, segments: Sequence[PublicSegment], paper: PaperSpec,
                outdir: str | Path, *, layout: str = "segment_lines",
                job_id: str | None = None, ticket: str | None = None,
                handoff_id: str | None = None) -> PressResult:
        plan = self.plan(segments, paper, layout=layout, job_id=job_id,
                        ticket=ticket, handoff_id=handoff_id)
        base_entry: dict[str, Any] = {
            "job_id": plan.job_id,
            "ticket": plan.ticket,
            "handoff_id": plan.handoff_id,
            "layout": layout,
            "paper": paper.to_dict(),
            "requested_segment_orders": [s.order for s in segments],
            "requested_texts": [s.text for s in segments],
            "emboss_passes": 1,
        }
        if not plan.ok:
            entry = {**base_entry, "status": "rejected_width",
                     "destination": "press-room:rejected-width",
                     "reason": plan.reason,
                     "max_required_columns": plan.max_required_columns,
                     "outputs": []}
            self.ledger.append(entry)
            return PressResult(ok=False, plan=plan, ledger_entry=entry)

        out = Path(outdir)
        out.mkdir(parents=True, exist_ok=True)
        page_id = plan.job_id
        manifest: dict[str, Any] = {
            "schema": "hintdesk.braille-page/v1",
            "page_id": page_id,
            "job_id": plan.job_id,
            "ticket": plan.ticket,
            "handoff_id": plan.handoff_id,
            "layout": layout,
            "paper": paper.to_dict(),
            "emboss_station": "deterministic-local-embosser",
            "lines": [line.to_manifest() for line in plan.lines],
        }

        braille_path = out / f"{page_id}.braille.txt"
        braille_path.write_text(
            "\n".join(line.braille_unicode for line in plan.lines) + "\n",
            encoding="utf-8")

        # Read the artifact itself back with the same table, not just memory.
        readback = self.table.read_braille_file(braille_path)
        expected = [line.text for line in plan.lines]
        if readback != expected:
            raise PressReadbackError(
                f"{page_id}: readback {readback!r} != source {expected!r}")
        manifest["readback_lines"] = readback
        manifest["readback_ok"] = True

        cells_path = out / f"{page_id}.cells.txt"
        cells_path.write_text(render_audit_sheet(manifest), encoding="utf-8")
        manifest_path = out / f"{page_id}.page.json"
        manifest_path.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")

        page_digest = hashlib.sha256(braille_path.read_bytes()).hexdigest()[:32]
        entry = {
            **base_entry,
            "status": "embossed",
            "destination": str(out),
            "reason": "",
            "outputs": [
                {"kind": "braille_cells", "path": str(braille_path),
                 "sha256_12": page_digest},
                {"kind": "cell_audit", "path": str(cells_path)},
                {"kind": "page_manifest", "path": str(manifest_path)},
            ],
            "page_id": page_id,
            "page_digest": page_digest,
            "readback_lines": readback,
            "readback_ok": True,
            "paper_consumption": {"sheets": 1, "emboss_passes": 1,
                                  "paper_name": paper.name},
        }
        self.ledger.append(entry)
        return PressResult(
            ok=True, plan=plan, ledger_entry=entry, output_dir=out,
            braille_path=braille_path, cells_path=cells_path,
            manifest_path=manifest_path, manifest=manifest,
            readback_lines=readback, page_digest=page_digest)

    def write_ledger(self, path: str | Path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(self.ledger, ensure_ascii=False, indent=2) + "\n",
                        encoding="utf-8")
        return path
