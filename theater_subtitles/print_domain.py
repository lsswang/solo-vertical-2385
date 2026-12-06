"""Shared domain objects for commemorative frame-strip printing.

The printing domain deliberately keeps three things separate:

* the version-bound evidence produced by the distribution index,
* the per-segment print eligibility audited from delivery facts and grants,
* the physical paper strip format, rendering and inventory at the print bench.

A signed order is immutable.  A voucher may be amended (authorization, paper
width or remaining reprint allowance), but every print run snapshots the exact
packet, plan and format it used.  Old paper artifacts therefore never drift to a
later cut.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Any, Mapping, Optional, Sequence


def canonical_json(payload: Any) -> str:
    return json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )


def digest(payload: Any) -> str:
    return hashlib.sha256(canonical_json(payload).encode("utf-8")).hexdigest()


class PrintDomainError(Exception):
    """Base class for commemorative printing errors."""


class EligibilityBlocked(PrintDomainError):
    """A segment does not satisfy the printing audit."""


class ContractViolation(PrintDomainError):
    """A print/voucher change would violate a customer's signed contract."""


class CopyLimitExceeded(PrintDomainError):
    """The requested initial copies exceed the signed order quantity."""


class ReprintQuotaExceeded(PrintDomainError):
    """The requested reprints exceed the voucher/contract allowance."""


class PaperStockShortage(PrintDomainError):
    """The one paper box cannot cover a reservation or print run."""


class VoucherError(PrintDomainError):
    """A voucher or amendment is invalid."""


class ContractPolicy(str, Enum):
    FIXED_EXACT = "fixed_exact"
    LABELED_VARIANT = "labeled_variant"


class EligibilityStatus(str, Enum):
    ELIGIBLE = "eligible"
    BLOCKED = "blocked"


class PrintPurpose(str, Enum):
    INITIAL = "initial"
    REPRINT = "reprint"
    SAMPLE = "sample"


class ReservationStatus(str, Enum):
    RESERVED = "reserved"
    COMMITTED = "committed"
    RELEASED = "released"


class AmendmentKind(str, Enum):
    AUTHORIZATION = "screening_authorization"
    FORMAT = "paper_format"
    REPRINT_QUOTA = "reprint_quota"


@dataclass(frozen=True)
class TimeWindow:
    """Half-open UTC window using fixed ``YYYY-MM-DDTHH:MM:SSZ`` strings."""

    start: str
    end: Optional[str] = None

    def __post_init__(self) -> None:
        if not self.start:
            raise ValueError("time window start is required")
        if self.end is not None and self.end < self.start:
            raise ValueError(f"inverted time window: {self.start}..{self.end}")

    def contains(self, moment: str) -> bool:
        return self.start <= moment and (self.end is None or moment < self.end)

    def to_dict(self) -> dict[str, Any]:
        return {"start": self.start, "end": self.end}


def segment_key(target_version: str, source_id: str, src: Any) -> str:
    """Stable key for one verified original span."""

    return f"{target_version}|{source_id}|{src.start}-{src.end}"


@dataclass(frozen=True)
class FrameCell:
    """One original frame selected for a printed paper cell."""

    source_id: str
    original_frame: int
    target_frame: int
    sequence_index: int
    frame_hash: str
    source_fingerprint: str

    def key(self) -> tuple[str, int, int]:
        return self.source_id, self.original_frame, self.target_frame

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "original_frame": self.original_frame,
            "target_frame": self.target_frame,
            "sequence_index": self.sequence_index,
            "frame_hash": self.frame_hash,
            "source_fingerprint": self.source_fingerprint,
        }


@dataclass(frozen=True)
class PaperFormat:
    """Physical feed geometry in millimetres.

    ``width_mm`` is the transverse paper/gauge width.  ``pitch_mm`` is the
    feed distance allocated to one frame cell; changing width alone changes the
    rendered cell height and SVG viewBox, not the consumed feed length.
    """

    format_id: str
    width_mm: int = 35
    pitch_mm: int = 28
    margin_mm: int = 10

    def __post_init__(self) -> None:
        if self.width_mm <= 0 or self.pitch_mm <= 0 or self.margin_mm < 0:
            raise ValueError("paper format dimensions must be positive")
        if self.cell_height_mm <= 0 or self.cell_width_mm <= 0:
            raise ValueError("paper format is too small for a frame cell")

    @property
    def cell_width_mm(self) -> int:
        return max(8, self.pitch_mm - 6)

    @property
    def cell_height_mm(self) -> int:
        return max(8, self.width_mm - 12)

    @property
    def cell_y_mm(self) -> int:
        return (self.width_mm - self.cell_height_mm) // 2 + 2

    def length_for_cells(self, cell_count: int) -> int:
        if cell_count < 0:
            raise ValueError("cell count cannot be negative")
        return 2 * self.margin_mm + cell_count * self.pitch_mm

    def with_width(self, width_mm: int, format_id: Optional[str] = None) -> "PaperFormat":
        return PaperFormat(
            format_id=format_id or f"paper-{width_mm}mm",
            width_mm=width_mm,
            pitch_mm=self.pitch_mm,
            margin_mm=self.margin_mm,
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "format_id": self.format_id,
            "width_mm": self.width_mm,
            "pitch_mm": self.pitch_mm,
            "margin_mm": self.margin_mm,
            "cell_width_mm": self.cell_width_mm,
            "cell_height_mm": self.cell_height_mm,
        }


FORMAT_35 = PaperFormat("paper-35mm", width_mm=35, pitch_mm=28, margin_mm=10)
FORMAT_50 = PaperFormat("paper-50mm", width_mm=50, pitch_mm=28, margin_mm=10)


@dataclass(frozen=True)
class StripPlan:
    """Ordered, version-bound sequence of cells to composite on one strip."""

    plan_id: str
    product_name: str
    policy: ContractPolicy
    label: str
    version_id: str
    version_fingerprint: str
    packet_id: str
    authorization_id: str
    cells: tuple[FrameCell, ...]
    sequence_signature: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "cells", tuple(self.cells))
        if not self.cells:
            raise ValueError("a strip plan needs at least one frame cell")

    @classmethod
    def from_packet(
        cls,
        plan_id: str,
        packet: "EligibilityPacket",
        *,
        product_name: str,
        policy: ContractPolicy,
        label: str,
    ) -> "StripPlan":
        cells: list[FrameCell] = []
        for item in packet.eligible_items:
            for cell in item.cells:
                cells.append(
                    FrameCell(
                        source_id=cell.source_id,
                        original_frame=cell.original_frame,
                        target_frame=cell.target_frame,
                        sequence_index=len(cells),
                        frame_hash=cell.frame_hash,
                        source_fingerprint=cell.source_fingerprint,
                    )
                )
        if not cells:
            raise EligibilityBlocked("packet has no eligible frame cells")
        signature_payload = [
            [cell.source_id, cell.original_frame, cell.target_frame, cell.frame_hash]
            for cell in cells
        ]
        return cls(
            plan_id=plan_id,
            product_name=product_name,
            policy=policy,
            label=label,
            version_id=packet.target_version,
            version_fingerprint=packet.version_fingerprint,
            packet_id=packet.packet_id,
            authorization_id=packet.authorization_id,
            cells=tuple(cells),
            sequence_signature=digest(signature_payload),
        )

    def sequence_keys(self) -> tuple[tuple[str, int, int], ...]:
        return tuple(cell.key() for cell in self.cells)

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "product_name": self.product_name,
            "policy": self.policy.value,
            "label": self.label,
            "version_id": self.version_id,
            "version_fingerprint": self.version_fingerprint,
            "packet_id": self.packet_id,
            "authorization_id": self.authorization_id,
            "sequence_signature": self.sequence_signature,
            "cells": [cell.to_dict() for cell in self.cells],
        }


if TYPE_CHECKING:
    from .print_eligibility import EligibilityPacket
