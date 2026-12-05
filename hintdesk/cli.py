"""Command-line entry points for the curator and a demo reader.

    python -m hintdesk.cli admit   examples/lantern.json
    python -m hintdesk.cli menu    examples/lantern.json
    python -m hintdesk.cli round   examples/lantern.json --route booklet
    python -m hintdesk.cli verify  examples/lantern.json --choices "QX,QY"

Everything is offline and deterministic.
"""

from __future__ import annotations

import argparse
import json
import sys

from .content import Library
from .curator import Curator
from .engine import Engine
from .handoff import Handoff, build_handoff, verify_handoff
from .pressroom import PAPERS, PressRoom
from .receipts import Receipt
from .verify import Verifier


def _load(path):
    return Library.from_file(path)


def cmd_admit(args):
    cur = Curator(_load(args.library))
    print(json.dumps(cur.admit().summary(), ensure_ascii=False, indent=2))


def cmd_menu(args):
    lib = _load(args.library)
    eng = Engine(lib)
    print(json.dumps(eng.menu(()), ensure_ascii=False, indent=2))


def cmd_round(args):
    lib = _load(args.library)
    cur = Curator(lib)
    out = cur.run_round(args.route, ticket=args.ticket)
    compact = {
        "route": out.route, "ticket": out.ticket, "ok": out.ok,
        "reason": out.reason, "detail": out.detail,
        "pickups": [
            {"wording": p.wording, "status": p.status, "useful": p.useful,
             "safe": p.safe, "eliminated": len(p.eliminated),
             "eliminated_count": len(p.eliminated),
             "candidates_before": len(p.eliminated) + len(p.survivors),
             "candidates_after": len(p.survivors),
             "survivors": len(p.survivors)}
            for p in out.pickups
        ],
    }
    if out.ok and args.handoff:
        handoff = build_handoff(lib, out.receipts[-1])
        path = handoff.write_json(args.handoff)
        compact["handoff"] = {
            "path": str(path),
            "handoff_id": handoff.handoff_id,
            "schema": handoff.schema,
            "segment_count": len(handoff.segments),
            "segments": handoff.texts,
            "accounting": [a.to_dict() for a in handoff.accounting],
        }
    print(json.dumps(compact, ensure_ascii=False, indent=2))
    if not out.ok:
        sys.exit(1)


def cmd_handoff_verify(args):
    lib = _load(args.library)
    try:
        handoff = Handoff.load(args.handoff)
        report = verify_handoff(lib, handoff)
    except (OSError, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)},
                         ensure_ascii=False, indent=2))
        sys.exit(1)
    print(json.dumps(report, ensure_ascii=False, indent=2))


def cmd_press(args):
    lib = _load(args.library)
    try:
        handoff = Handoff.load(args.handoff)
        source = verify_handoff(lib, handoff)
        paper = PAPERS[args.paper]
        room = PressRoom()
        result = room.produce(
            handoff.segments, paper, args.outdir, layout=args.layout,
            job_id=args.job_id, ticket=handoff.ticket,
            handoff_id=handoff.handoff_id)
        if args.ledger:
            room.write_ledger(args.ledger)
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)},
                         ensure_ascii=False, indent=2))
        sys.exit(1)
    summary = {
        "ok": result.ok,
        "job_id": result.plan.job_id,
        "ticket": result.plan.ticket,
        "paper": result.plan.paper.to_dict(),
        "layout": result.plan.layout,
        "status": result.plan.status,
        "reason": result.plan.reason,
        "source_texts": source["segment_texts"],
        "readback_lines": result.readback_lines,
        "braille_path": str(result.braille_path) if result.braille_path else None,
        "cells_path": str(result.cells_path) if result.cells_path else None,
        "manifest_path": str(result.manifest_path) if result.manifest_path else None,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not result.ok:
        sys.exit(2)


def cmd_verify(args):
    lib = _load(args.library)
    eng = Engine(lib)
    r = Receipt.build(ticket="demo", library=lib.digest,
                      puzzle_id=lib.puzzle_id, transcript=())
    for w in args.choices.split(","):
        w = w.strip()
        if not w:
            continue
        step = eng.decide(lib.truth, r.transcript, w)
        r = r.extend(step)
        print(f"asked {w!r} -> {step.status} {step.reason}")
    rep = Verifier(lib).replay(r)
    print(json.dumps(rep.summary(), ensure_ascii=False, indent=2))


def main(argv=None):
    parser = argparse.ArgumentParser(prog="hintdesk")
    sub = parser.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("admit"); a.add_argument("library"); a.set_defaults(fn=cmd_admit)
    m = sub.add_parser("menu"); m.add_argument("library"); m.set_defaults(fn=cmd_menu)
    r = sub.add_parser("round")
    r.add_argument("library")
    r.add_argument("--route", choices=["booklet", "office"], default="booklet")
    r.add_argument("--ticket", help="stable ticket id for the operational round")
    r.add_argument("--handoff", help="write the optional public handoff JSON here")
    r.set_defaults(fn=cmd_round)
    hv = sub.add_parser("handoff-verify",
                        help="replay a handoff receipt with the original rules")
    hv.add_argument("library")
    hv.add_argument("handoff")
    hv.set_defaults(fn=cmd_handoff_verify)
    press = sub.add_parser("press", help="render a verified handoff into braille cells")
    press.add_argument("library")
    press.add_argument("handoff")
    press.add_argument("outdir")
    press.add_argument("--paper", choices=sorted(PAPERS),
                       default="wide-continuous-cell20")
    press.add_argument("--layout",
                       choices=["segment_lines", "continuous_line", "reflow_book"],
                       default="segment_lines")
    press.add_argument("--job-id")
    press.add_argument("--ledger", help="write the press-room ledger JSON here")
    press.set_defaults(fn=cmd_press)
    v = sub.add_parser("verify")
    v.add_argument("library")
    v.add_argument("--choices", required=True)
    v.set_defaults(fn=cmd_verify)

    args = parser.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
