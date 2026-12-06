"""Real, inspectable SVG paper-strip artifacts.

The renderer has no external image dependency.  Each selected original frame
becomes a deterministic coloured cell labelled with its reel/frame and target
position; the SVG carries the version, packet, authorization and sequence
signature in its footer.  Every artifact is frozen with the SHA-256 of the
exact SVG bytes that are written to disk.
"""

from __future__ import annotations

import hashlib
import html
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .print_domain import ContractPolicy, PaperFormat, StripPlan


def _frame_color(frame_hash: str) -> str:
    hue = int(frame_hash[:8], 16) % 360
    return f"hsl({hue}, 52%, 64%)"


def _text(x: float, y: float, content: str, *, size: float, anchor: str = "middle",
          weight: str = "normal", fill: str = "#241f16") -> str:
    return (
        f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size:.2f}" '
        f'font-weight="{weight}" text-anchor="{anchor}" fill="{fill}">'
        f"{html.escape(content, quote=True)}</text>"
    )


def render_strip_svg(
    *,
    artifact_id: str,
    run_id: str,
    request_id: str,
    voucher_id: str,
    order_id: str,
    artifact_kind: str,
    plan: StripPlan,
    paper_format: PaperFormat,
    copy_index: int,
    copies_in_run: int,
    printed_at: str,
) -> str:
    width = paper_format.length_for_cells(len(plan.cells))
    height = paper_format.width_mm
    cell_w = paper_format.cell_width_mm
    cell_h = paper_format.cell_height_mm
    cell_y = paper_format.cell_y_mm

    parts: list[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}mm" height="{height}mm" '
        f'viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{html.escape(plan.product_name + " " + plan.label, quote=True)}">',
        "<title>"
        + html.escape(f"{plan.product_name} — {plan.label}", quote=True)
        + "</title>",
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#f6efdc" '
        'stroke="#7c6f4f" stroke-width="0.7"/>',
        f'<rect x="1.2" y="1.2" width="{width - 2.4}" height="{height - 2.4}" '
        'fill="none" stroke="#b8a77d" stroke-width="0.25" stroke-dasharray="2 1.5"/>',
        _text(
            paper_format.margin_mm,
            4.4,
            f"{plan.product_name}｜{plan.label}",
            size=2.7,
            anchor="start",
            weight="bold",
        ),
        _text(
            width - paper_format.margin_mm,
            4.4,
            f"{artifact_kind} {copy_index}/{copies_in_run}",
            size=2.0,
            anchor="end",
            fill="#5a4d31",
        ),
    ]

    for cell in plan.cells:
        x0 = paper_format.margin_mm + cell.sequence_index * paper_format.pitch_mm
        x = x0 + 3.0
        color = _frame_color(cell.frame_hash)
        parts.append(
            f'<rect x="{x:.2f}" y="{cell_y:.2f}" width="{cell_w:.2f}" '
            f'height="{cell_h:.2f}" rx="0.9" ry="0.9" fill="{color}" '
            'stroke="#241f16" stroke-width="0.35"/>'
        )
        parts.append(
            f'<rect x="{x + 0.9:.2f}" y="{cell_y + 0.9:.2f}" '
            f'width="{cell_w - 1.8:.2f}" height="{cell_h - 1.8:.2f}" rx="0.4" '
            'fill="none" stroke="#ffffff" stroke-opacity="0.62" stroke-width="0.25"/>'
        )
        parts.append(
            _text(
                x + cell_w / 2,
                cell_y + cell_h * 0.36,
                f"{cell.source_id}#{cell.original_frame}",
                size=3.5,
                weight="bold",
            )
        )
        parts.append(
            _text(
                x + cell_w / 2,
                cell_y + cell_h * 0.61,
                f"target {cell.target_frame}",
                size=2.5,
            )
        )
        parts.append(
            _text(
                x + cell_w / 2,
                cell_y + cell_h * 0.86,
                cell.frame_hash[:10],
                size=1.45,
                fill="#2b2518",
            )
        )
        parts.append(
            _text(
                x + 1.4,
                cell_y + 2.2,
                f"{cell.sequence_index + 1:02d}",
                size=1.7,
                anchor="start",
                weight="bold",
                fill="#1f1a10",
            )
        )

    footer_y1 = height - 4.0
    footer_y2 = height - 1.6
    parts.append(
        _text(
            paper_format.margin_mm,
            footer_y1,
            f"{artifact_id} | run {run_id} | voucher {voucher_id} | order {order_id}",
            size=1.55,
            anchor="start",
            fill="#4a402c",
        )
    )
    parts.append(
        _text(
            paper_format.margin_mm,
            footer_y2,
            f"{plan.version_id}:{plan.version_fingerprint[:12]} | "
            f"auth {plan.authorization_id} | sig {plan.sequence_signature[:16]} | "
            f"printed {printed_at}",
            size=1.45,
            anchor="start",
            fill="#4a402c",
        )
    )
    parts.append("</svg>")
    return "\n".join(parts)


@dataclass(frozen=True)
class PaperStripArtifact:
    artifact_id: str
    artifact_kind: str
    run_id: str
    request_id: str
    voucher_id: str
    order_id: str
    product_name: str
    policy: ContractPolicy
    label: str
    paper_format: PaperFormat
    plan: StripPlan
    copy_index: int
    copies_in_run: int
    printed_at: str
    svg: str
    svg_sha256: str

    @property
    def physical_length_mm(self) -> int:
        return self.paper_format.length_for_cells(len(self.plan.cells))

    @property
    def svg_bytes(self) -> bytes:
        return self.svg.encode("utf-8")

    def to_dict(self) -> dict[str, Any]:
        return {
            "artifact_id": self.artifact_id,
            "artifact_kind": self.artifact_kind,
            "run_id": self.run_id,
            "request_id": self.request_id,
            "voucher_id": self.voucher_id,
            "order_id": self.order_id,
            "product_name": self.product_name,
            "policy": self.policy.value,
            "label": self.label,
            "paper_format": self.paper_format.to_dict(),
            "physical_length_mm": self.physical_length_mm,
            "copy_index": self.copy_index,
            "copies_in_run": self.copies_in_run,
            "printed_at": self.printed_at,
            "svg_sha256": self.svg_sha256,
            "plan": self.plan.to_dict(),
        }

    def write_bundle(self, directory: str | Path) -> tuple[Path, Path]:
        out = Path(directory)
        out.mkdir(parents=True, exist_ok=True)
        svg_path = out / f"{self.artifact_id}.svg"
        json_path = out / f"{self.artifact_id}.json"
        svg_path.write_bytes(self.svg_bytes)
        json_path.write_text(
            json.dumps(self.to_dict(), sort_keys=True, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        return svg_path, json_path


def compose_paper_strip(
    *,
    artifact_id: str,
    run_id: str,
    request_id: str,
    voucher_id: str,
    order_id: str,
    plan: StripPlan,
    paper_format: PaperFormat,
    copy_index: int = 1,
    copies_in_run: int = 1,
    printed_at: str,
    artifact_kind: str = "printed_strip",
) -> PaperStripArtifact:
    svg = render_strip_svg(
        artifact_id=artifact_id,
        run_id=run_id,
        request_id=request_id,
        voucher_id=voucher_id,
        order_id=order_id,
        artifact_kind=artifact_kind,
        plan=plan,
        paper_format=paper_format,
        copy_index=copy_index,
        copies_in_run=copies_in_run,
        printed_at=printed_at,
    )
    return PaperStripArtifact(
        artifact_id=artifact_id,
        artifact_kind=artifact_kind,
        run_id=run_id,
        request_id=request_id,
        voucher_id=voucher_id,
        order_id=order_id,
        product_name=plan.product_name,
        policy=plan.policy,
        label=plan.label,
        paper_format=paper_format,
        plan=plan,
        copy_index=copy_index,
        copies_in_run=copies_in_run,
        printed_at=printed_at,
        svg=svg,
        svg_sha256=hashlib.sha256(svg.encode("utf-8")).hexdigest(),
    )


def verify_artifact_bundle(svg_path: str | Path, manifest_path: str | Path) -> bool:
    svg_path = Path(svg_path)
    manifest_path = Path(manifest_path)
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    actual = hashlib.sha256(svg_path.read_bytes()).hexdigest()
    return actual == manifest["svg_sha256"]
