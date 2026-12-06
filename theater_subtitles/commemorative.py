"""Convenience facade for the commemorative frame-strip printing subsystem.

The implementation is split into :mod:`print_domain`,
:mod:`print_eligibility`, :mod:`paper_strip`, :mod:`print_records` and
:mod:`print_shop`; :mod:`commemorative_route` runs the chosen reservation route.
This module re-exports the main entry points under domain-friendly names.
"""

from __future__ import annotations

from .paper_strip import PaperStripArtifact, compose_paper_strip, verify_artifact_bundle
from .print_domain import (
    FORMAT_35,
    FORMAT_50,
    AmendmentKind,
    ContractPolicy,
    CopyLimitExceeded,
    EligibilityStatus,
    FrameCell,
    PaperFormat,
    PaperStockShortage,
    PrintDomainError,
    PrintPurpose,
    ReprintQuotaExceeded,
    ReservationStatus,
    StripPlan,
    TimeWindow,
    VoucherError,
)
from .print_eligibility import (
    EligibilityItem,
    EligibilityPacket,
    LegalModification,
    ModificationAuthorization,
    PrintEligibilityAuthority,
    RestHoldAuthorization,
    ScreeningAuthorization,
    ScreeningSession,
)
from .print_records import (
    CopyAccount,
    OrderRegistry,
    PaperInventory,
    PaperSignoff,
    PrintRequest,
    PrintRun,
    PrintVoucher,
    ReprintContract,
    SignedPaperOrder,
    StockMovement,
    StockReservation,
    VoucherAmendment,
)
from .print_shop import PrintShop
from .commemorative_route import (
    RouteOutcome,
    build_commemorative_scenario,
    run_reserved_old_route,
)

# Domain-friendly aliases for callers that think in terms of a print station.
CommemorativePrintAuthority = PrintEligibilityAuthority
PrintStation = PrintShop
CommemorativePaperStrip = PaperStripArtifact
SegmentPrintEligibility = EligibilityItem
CommemorativeEligibilityPacket = EligibilityPacket
CommemorativeOrder = SignedPaperOrder
CommemorativeVoucher = PrintVoucher

__all__ = [
    "AmendmentKind",
    "CommemorativeEligibilityPacket",
    "CommemorativeOrder",
    "CommemorativePaperStrip",
    "CommemorativePrintAuthority",
    "CommemorativeVoucher",
    "ContractPolicy",
    "CopyAccount",
    "CopyLimitExceeded",
    "EligibilityItem",
    "EligibilityPacket",
    "EligibilityStatus",
    "FORMAT_35",
    "FORMAT_50",
    "FrameCell",
    "LegalModification",
    "ModificationAuthorization",
    "OrderRegistry",
    "PaperFormat",
    "PaperInventory",
    "PaperSignoff",
    "PaperStripArtifact",
    "PaperStockShortage",
    "PrintDomainError",
    "PrintEligibilityAuthority",
    "PrintPurpose",
    "PrintRequest",
    "PrintRun",
    "PrintShop",
    "PrintStation",
    "PrintVoucher",
    "ReprintContract",
    "ReprintQuotaExceeded",
    "ReservationStatus",
    "RestHoldAuthorization",
    "RouteOutcome",
    "ScreeningAuthorization",
    "ScreeningSession",
    "SegmentPrintEligibility",
    "SignedPaperOrder",
    "StockMovement",
    "StockReservation",
    "StripPlan",
    "TimeWindow",
    "VoucherAmendment",
    "VoucherError",
    "build_commemorative_scenario",
    "compose_paper_strip",
    "run_reserved_old_route",
    "verify_artifact_bundle",
]
