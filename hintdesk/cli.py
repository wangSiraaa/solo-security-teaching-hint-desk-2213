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
    p = argparse.ArgumentParser(prog="hintdesk")
    sub = p.add_subparsers(dest="cmd", required=True)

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
    v = sub.add_parser("verify")
    v.add_argument("library")
    v.add_argument("--choices", required=True)
    v.set_defaults(fn=cmd_verify)

    args = p.parse_args(argv)
    args.fn(args)


if __name__ == "__main__":
    main()
