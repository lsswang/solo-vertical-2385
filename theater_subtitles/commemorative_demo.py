"""Run the chosen reserved-old-customer commemorative-strip route.

Usage:
    python -m theater_subtitles.commemorative_demo [output-dir]

The default output directory is /tmp/theater-commemorative-route.  It writes
real SVG strips and JSON manifests for samples and every printed copy.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from .commemorative_route import run_reserved_old_route


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    output_dir = Path(argv[0]) if argv else Path("/tmp/theater-commemorative-route")
    outcome = run_reserved_old_route(output_dir)
    summary = outcome.summary()

    print(f"== Reserved exact old-customer route; artifacts under {output_dir} ==")
    print("Box ledger:", json.dumps(summary["box"], ensure_ascii=False, indent=2))
    print("Old early reservation occupancy:", json.dumps(
        outcome.old_hold_occupancy, ensure_ascii=False
    ))
    print("New labeled reservation occupancy:", json.dumps(
        outcome.new_hold_occupancy, ensure_ascii=False
    ))
    for run in outcome.runs:
        print(
            f"  {run.run_id}: {run.copies} strips, {run.consumed_paper_mm}mm, "
            f"digests={len(run.artifact_digests)}, files_verified="
            f"{outcome.scenario.shop.verify_run_files(run)}"
        )
    for signoff in summary["signoffs"]:
        print(
            f"  sign-off {signoff['signoff_id']}: {signoff['product_name']} x"
            f"{signoff['copies']} by {signoff['signer']}"
        )
    print("Fixed old voucher refusing new authorization:")
    print(" ", outcome.blocked_old_variant_change)
    print("Old order still queryable:", outcome.scenario.shop.registry.order(
        "ORDER-OLD-OPENING-FIXED"
    ).order_id)
    print("Old voucher amendments:", [
        item.kind.value for item in outcome.scenario.shop.amendments_for_voucher(
            "VOUCHER-OLD-FIXED"
        )
    ])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
