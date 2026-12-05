"""Deterministic six-dot cell translation and line rendering.

The touch room uses one museum-local table: every source character maps to
exactly one six-dot braille cell.  The same table is used in both directions,
so a cell page can be read line by line back to the exact issued paragraphs.

This is deliberately not a claim about national phonetic Chinese Braille: the
repository does not ship that table.  ``braille_table.json`` is the explicit
cell code agreed by this fictional museum and is part of the production
contract.  Unknown characters raise instead of being silently replaced.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Mapping

BRAILLE_UNICODE_BASE = 0x2800
DOT_NAMES = {1: "dot-1", 2: "dot-2", 3: "dot-3",
             4: "dot-4", 5: "dot-5", 6: "dot-6"}


class BrailleTableError(ValueError):
    """A character or cell is outside the agreed translation table."""


@dataclass(frozen=True)
class BrailleCell:
    char: str
    dots: tuple[int, ...] = ()

    @property
    def mask(self) -> int:
        return sum(1 << (dot - 1) for dot in self.dots)

    @property
    def unicode(self) -> str:
        return chr(BRAILLE_UNICODE_BASE + self.mask)

    def to_dict(self) -> dict:
        return {"char": self.char, "dots": list(self.dots),
                "mask": self.mask, "unicode": self.unicode}


@dataclass(frozen=True)
class CellLine:
    """One rendered source line and its cell sequence."""

    text: str
    cells: tuple[BrailleCell, ...]
    sources: tuple[Mapping[str, object] | None, ...] = ()

    @property
    def braille_unicode(self) -> str:
        return "".join(cell.unicode for cell in self.cells)

    @property
    def decoded(self) -> str:
        return "".join(cell.char for cell in self.cells)

    def dot_matrix(self, *, raised: str = "●", flat: str = "·") -> str:
        """Return the 3-row by 2-column dot pattern for the whole line."""
        rows: list[list[str]] = [[] for _ in range(3)]
        for cell in self.cells:
            present = set(cell.dots)
            for row in range(3):
                left = raised if (row + 1) in present else flat
                right = raised if (row + 4) in present else flat
                rows[row].append(f"{left}{right}")
        return "\n".join("  ".join(row) for row in rows)

    def to_manifest(self) -> dict:
        return {
            "source_text": self.text,
            "decoded_text": self.decoded,
            "roundtrip_ok": self.decoded == self.text,
            "braille_unicode": self.braille_unicode,
            "cells": [cell.to_dict() for cell in self.cells],
            "cell_sources": list(self.sources),
            "dot_matrix": self.dot_matrix(),
        }


class BrailleTable:
    """Load the explicit character -> dots table and provide inverse reading."""

    def __init__(self, characters: Mapping[str, Mapping[str, object]], *,
                 schema: str = "", name: str = ""):
        self.schema = schema
        self.name = name
        self._encode: dict[str, tuple[int, ...]] = {}
        self._decode: dict[int, str] = {}
        for char, spec in characters.items():
            dots = tuple(int(d) for d in spec["dots"])  # type: ignore[index]
            if any(d not in range(1, 7) for d in dots):
                raise BrailleTableError(f"invalid dot number for {char!r}: {dots}")
            if len(set(dots)) != len(dots):
                raise BrailleTableError(f"duplicate dots for {char!r}: {dots}")
            mask = sum(1 << (d - 1) for d in dots)
            if mask in self._decode and self._decode[mask] != char:
                raise BrailleTableError(
                    f"dot pattern {dots} is assigned to both "
                    f"{self._decode[mask]!r} and {char!r}")
            self._encode[char] = dots
            self._decode[mask] = char
        # The empty cell is the agreed blank/separator cell.
        self._decode.setdefault(0, " ")
        self._encode.setdefault(" ", ())

    @staticmethod
    def default_path() -> Path:
        return Path(__file__).with_name("braille_table.json")

    @classmethod
    def load(cls, path: str | Path | None = None) -> "BrailleTable":
        path = Path(path) if path is not None else cls.default_path()
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(data["characters"], schema=data.get("schema", ""),
                   name=data.get("name", ""))

    @property
    def characters(self) -> tuple[str, ...]:
        return tuple(sorted(self._encode))

    def encode_char(self, char: str) -> BrailleCell:
        try:
            dots = self._encode[char]
        except KeyError as exc:
            raise BrailleTableError(
                f"no braille cell in {self.name or 'table'} for {char!r}") from exc
        return BrailleCell(char=char, dots=dots)

    def encode(self, text: str, *, sources: Iterable[Mapping[str, object] | None] =
               ()) -> CellLine:
        cells = tuple(self.encode_char(ch) for ch in text)
        source_tuple = tuple(sources)
        if source_tuple and len(source_tuple) != len(cells):
            raise ValueError("cell sources must have one entry per character")
        return CellLine(text=text, cells=cells, sources=source_tuple)

    def decode_cell(self, cell: BrailleCell | int | str) -> str:
        if isinstance(cell, BrailleCell):
            mask = cell.mask
        elif isinstance(cell, int):
            mask = cell
        else:
            if len(cell) != 1 or not (BRAILLE_UNICODE_BASE <= ord(cell) <=
                                      BRAILLE_UNICODE_BASE + 0xFF):
                raise BrailleTableError(f"not a braille unicode cell: {cell!r}")
            mask = ord(cell) - BRAILLE_UNICODE_BASE
        try:
            return self._decode[mask]
        except KeyError as exc:
            raise BrailleTableError(f"dot mask {mask} has no inverse table entry") from exc

    def decode_line(self, line: str) -> str:
        return "".join(self.decode_cell(ch) for ch in line.rstrip("\n\r"))

    def read_braille_file(self, path: str | Path) -> list[str]:
        """Read a saved ``*.braille.txt`` artifact back through this table."""
        path = Path(path)
        lines = path.read_text(encoding="utf-8").splitlines()
        return [self.decode_line(line) for line in lines]


def render_audit_sheet(page_manifest: Mapping[str, object]) -> str:
    """Render a human-readable cell audit from a page manifest."""
    out: list[str] = []
    out.append(f"page_id: {page_manifest.get('page_id', '')}")
    out.append(f"ticket: {page_manifest.get('ticket', '')}")
    out.append(f"paper: {page_manifest.get('paper', {}).get('name', '')} "
               f"columns={page_manifest.get('paper', {}).get('columns', '')}")
    out.append(f"layout: {page_manifest.get('layout', '')}")
    for i, line in enumerate(page_manifest.get("lines", ()), 1):
        out.append("")
        out.append(f"line {i} source: {line.get('source_text', '')}")
        out.append(f"line {i} cells : {line.get('braille_unicode', '')}")
        out.append(f"line {i} dots  :")
        out.append(line.get("dot_matrix", ""))
        out.append(f"line {i} read  : {line.get('decoded_text', '')}")
        out.append(f"line {i} roundtrip: {line.get('roundtrip_ok', False)}")
    out.append("")
    out.append("line-by-line reverse read:")
    for i, text in enumerate(page_manifest.get("readback_lines", ()), 1):
        out.append(f"  {i}: {text}")
    return "\n".join(out) + "\n"
