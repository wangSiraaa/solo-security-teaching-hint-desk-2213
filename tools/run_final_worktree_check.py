#!/usr/bin/env python3
"""Final Git-worktree rerun: swap one lantern prompt and replay width conflict.

Run this script from the *delivery submission worktree* (the worktree attached
to the final touch-delivery commit).  It creates two linked ticket records:

* ``front``  -- the original lantern pair: 甲在场。 / 北屋亮过灯。;
* ``back``   -- the same first segment, with the second prompt swapped to the
                weapon question: 甲在场。 / 少了一支烛。.

For the swapped ticket it replays the zero-cell-paper width conflict, then
actually embosses and same-table reads the valid cell pages.  The manifest and
plain-text id link preserve the two ticket numbers across the before/after
prompt change.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

import hintdesk as H  # noqa: E402
import run_touch_delivery as runner  # noqa: E402


def git_text(*args: str) -> str:
    proc = subprocess.run(["git", "-C", str(ROOT), *args],
                          check=True, capture_output=True, text=True)
    return proc.stdout.strip()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--outdir",
                        default=str(ROOT / "delivery-evidence" / "05-final-worktree"))
    args = parser.parse_args()
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    lib = H.Library.from_file(ROOT / "examples" / "lantern.json")
    room = H.PressRoom(H.BrailleTable.load())

    front_ticket = "FINAL-FRONT-LANTERN-20261205"
    back_ticket = "FINAL-BACK-ALT-WEAPON-20261205"
    front_choices = ["现场可能是谁？", "灯在哪间屋亮过？"]
    back_choices = ["现场可能是谁？", "少了什么物件？"]
    swap = {
        "segment_order": 2,
        "from_wording": "灯在哪间屋亮过？",
        "from_text": "北屋亮过灯。",
        "to_wording": "少了什么物件？",
        "to_text": "少了一支烛。",
        "shared_segment_order_1": "甲在场。",
    }

    _sf, rf, hf, vf = runner.issue(lib, front_ticket, front_choices)
    _sb, rb, hb, vb = runner.issue(lib, back_ticket, back_choices)

    front_page = room.produce(
        hf.segments, H.PAPERS["wide-continuous-cell20"],
        outdir / "front-cell-pages", layout="segment_lines",
        job_id="FINAL-FRONT-PAGE-20261205", ticket=front_ticket,
        handoff_id=hf.handoff_id)

    zero_conflict = room.produce(
        hb.segments, H.PAPERS["too-narrow-one-cell"],
        outdir / "back-width-conflict-zero", layout="segment_lines",
        job_id="FINAL-BACK-ZERO-WIDTH-CONFLICT", ticket=back_ticket,
        handoff_id=hb.handoff_id)

    back_readable = room.produce(
        hb.segments, H.PAPERS["narrow-a-second-cell8"],
        outdir / "back-alt-readable-narrow", layout="segment_lines",
        job_id="FINAL-BACK-ALT-READABLE-20261205", ticket=back_ticket,
        handoff_id=hb.handoff_id)

    narrow_continuous = room.produce(
        hb.segments, H.PAPERS["narrow-a-second-cell8"],
        outdir / "back-narrow-continuous-conflict", layout="continuous_line",
        job_id="FINAL-BACK-NARROW-CONTINUOUS", ticket=back_ticket,
        handoff_id=hb.handoff_id)

    wide_continuous = room.produce(
        hb.segments, H.PAPERS["wide-continuous-cell20"],
        outdir / "back-wide-continuous-read", layout="continuous_line",
        job_id="FINAL-BACK-WIDE-CONTINUOUS-READ", ticket=back_ticket,
        handoff_id=hb.handoff_id)

    room.write_ledger(outdir / "final-worktree-press-ledger.json")

    commit = git_text("rev-parse", "HEAD")
    worktree_list = git_text("worktree", "list", "--porcelain")
    manifest = {
        "schema": "hintdesk.final-worktree-check/v1",
        "code_worktree": str(ROOT),
        "git_commit": commit,
        "git_worktree_list": worktree_list,
        "library_digest": lib.digest,
        "prompt_swap": swap,
        "front_ticket": {
            "ticket_id": front_ticket,
            "receipt_sign": rf.sign,
            "handoff_id": hf.handoff_id,
            "segments": hf.texts,
            "source_verification": {k: v for k, v in vf.items()
                                     if k != "survivors"},
            "page": runner.result_summary(front_page),
        },
        "back_ticket": {
            "ticket_id": back_ticket,
            "receipt_sign": rb.sign,
            "handoff_id": hb.handoff_id,
            "segments": hb.texts,
            "source_verification": {k: v for k, v in vb.items()
                                     if k != "survivors"},
            "zero_width_conflict": runner.result_summary(zero_conflict),
            "readable_narrow_pages": runner.result_summary(back_readable),
            "narrow_continuous_conflict": runner.result_summary(narrow_continuous),
            "wide_continuous_read": runner.result_summary(wide_continuous),
        },
        "ticket_link": {
            "relation": "same lantern library and same legally received first "
                        "segment; second prompt/text is swapped in the back ticket",
            "front_ticket_id": front_ticket,
            "back_ticket_id": back_ticket,
            "shared_first_text": "甲在场。",
            "front_second_text": "北屋亮过灯。",
            "back_second_text": "少了一支烛。",
        },
        "assertions": {
            "front_readback_exact": front_page.readback_lines == ["甲在场。", "北屋亮过灯。"],
            "back_source_exact": hb.texts == ["甲在场。", "少了一支烛。"],
            "zero_width_rejected": (not zero_conflict.ok and
                                    zero_conflict.plan.reason ==
                                    "paper_has_zero_cell_columns"),
            "back_narrow_readback_exact": back_readable.readback_lines ==
                ["甲在场。", "少了一支烛。"],
            "narrow_continuous_rejected": not narrow_continuous.ok,
            "wide_continuous_readback_exact": wide_continuous.readback_lines ==
                ["甲在场。 少了一支烛。"],
        },
    }
    manifest["all_assertions_ok"] = all(manifest["assertions"].values())
    runner.write_json(outdir / "final-worktree-manifest.json", manifest)

    ids_text = f"""FINAL WORKTREE TICKET LINK
code_worktree={ROOT}
git_commit={commit}

FRONT_TICKET_ID={front_ticket}
FRONT_HANDOFF_ID={hf.handoff_id}
FRONT_PAGE_ID={front_page.manifest['page_id']}
FRONT_READBACK={'|'.join(front_page.readback_lines)}

BACK_TICKET_ID={back_ticket}
BACK_HANDOFF_ID={hb.handoff_id}
BACK_READABLE_PAGE_ID={back_readable.manifest['page_id']}
BACK_READBACK={'|'.join(back_readable.readback_lines)}
BACK_ZERO_WIDTH_JOB={zero_conflict.plan.job_id} status={zero_conflict.plan.status} reason={zero_conflict.plan.reason}

LINK=front {front_ticket} <-> back {back_ticket}; swap order-2 prompt {swap['from_wording']} -> {swap['to_wording']}; shared order-1 甲在场。
ASSERTIONS_OK={manifest['all_assertions_ok']}
"""
    (outdir / "ticket-link-ids.txt").write_text(ids_text, encoding="utf-8")
    print(ids_text)
    return 0 if manifest["all_assertions_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
