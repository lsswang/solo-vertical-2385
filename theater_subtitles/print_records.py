"""Mutable print-bench records: paper stock, signed orders and vouchers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from .print_domain import (
    AmendmentKind,
    ContractPolicy,
    PaperStockShortage,
    PrintPurpose,
    ReservationStatus,
    VoucherError,
)


@dataclass(frozen=True)
class StockMovement:
    movement_id: str
    box_id: str
    kind: str
    amount_mm: int
    at: str
    reservation_id: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "movement_id": self.movement_id,
            "box_id": self.box_id,
            "kind": self.kind,
            "amount_mm": self.amount_mm,
            "at": self.at,
            "reservation_id": self.reservation_id,
        }


@dataclass
class PaperInventory:
    """One physical paper box/roll measured in feed millimetres."""

    box_id: str
    capacity_mm: int
    used_mm: int = 0
    reserved_mm: int = 0
    movements: list[StockMovement] = field(default_factory=list)

    @property
    def available_mm(self) -> int:
        return self.capacity_mm - self.used_mm - self.reserved_mm

    def reserve(
        self,
        amount_mm: int,
        *,
        movement_id: str,
        at: str,
        reservation_id: str = "",
    ) -> None:
        if amount_mm <= 0:
            raise PaperStockShortage(f"paper reservation must be positive: {amount_mm}")
        if amount_mm > self.available_mm:
            raise PaperStockShortage(
                f"paper box {self.box_id}: need {amount_mm}mm but only "
                f"{self.available_mm}mm is available "
                f"(capacity {self.capacity_mm}, used {self.used_mm}, "
                f"reserved {self.reserved_mm})"
            )
        self.reserved_mm += amount_mm
        self.movements.append(
            StockMovement(
                movement_id,
                self.box_id,
                "reserve",
                amount_mm,
                at,
                reservation_id,
            )
        )

    def commit(
        self, reservation: "StockReservation", *, movement_id: str, at: str
    ) -> None:
        if reservation.status != ReservationStatus.RESERVED:
            raise PaperStockShortage(
                f"reservation {reservation.reservation_id} is {reservation.status.value}"
            )
        if reservation.paper_mm > self.reserved_mm:
            raise PaperStockShortage(
                f"cannot commit {reservation.paper_mm}mm; reserved total is "
                f"{self.reserved_mm}mm"
            )
        self.reserved_mm -= reservation.paper_mm
        self.used_mm += reservation.paper_mm
        reservation.status = ReservationStatus.COMMITTED
        self.movements.append(
            StockMovement(
                movement_id,
                self.box_id,
                "commit",
                reservation.paper_mm,
                at,
                reservation.reservation_id,
            )
        )

    def release(
        self, reservation: "StockReservation", *, movement_id: str, at: str
    ) -> None:
        if reservation.status != ReservationStatus.RESERVED:
            return
        self.reserved_mm -= reservation.paper_mm
        reservation.status = ReservationStatus.RELEASED
        self.movements.append(
            StockMovement(
                movement_id,
                self.box_id,
                "release",
                reservation.paper_mm,
                at,
                reservation.reservation_id,
            )
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "box_id": self.box_id,
            "capacity_mm": self.capacity_mm,
            "used_mm": self.used_mm,
            "reserved_mm": self.reserved_mm,
            "available_mm": self.available_mm,
            "movements": [movement.to_dict() for movement in self.movements],
        }


@dataclass
class StockReservation:
    reservation_id: str
    voucher_id: str
    request_id: str
    paper_mm: int
    copies: int
    cell_count: int
    created_at: str
    status: ReservationStatus = ReservationStatus.RESERVED

    def to_dict(self) -> dict[str, Any]:
        return {
            "reservation_id": self.reservation_id,
            "voucher_id": self.voucher_id,
            "request_id": self.request_id,
            "paper_mm": self.paper_mm,
            "copies": self.copies,
            "cell_count": self.cell_count,
            "created_at": self.created_at,
            "status": self.status.value,
        }


@dataclass(frozen=True)
class ReprintContract:
    """The contractual basis for later补印 under one signed order."""

    contract_id: str
    order_id: str
    policy: ContractPolicy
    base_signed_copies: int
    reprint_quota: int
    allowed_labels: tuple[str, ...] = ()
    allow_same_source_variant: bool = False
    active: bool = True

    def __post_init__(self) -> None:
        object.__setattr__(self, "allowed_labels", tuple(self.allowed_labels))
        if self.base_signed_copies < 0 or self.reprint_quota < 0:
            raise ValueError("copy quantities must be nonnegative")

    def to_dict(self) -> dict[str, Any]:
        return {
            "contract_id": self.contract_id,
            "order_id": self.order_id,
            "policy": self.policy.value,
            "base_signed_copies": self.base_signed_copies,
            "reprint_quota": self.reprint_quota,
            "allowed_labels": list(self.allowed_labels),
            "allow_same_source_variant": self.allow_same_source_variant,
            "active": self.active,
        }


@dataclass(frozen=True)
class SignedPaperOrder:
    """Immutable original signed order; both sign-off events name 开幕片."""

    order_id: str
    customer_id: str
    product_name: str
    policy: ContractPolicy
    signed_copies: int
    signed_at: str
    session_id: str
    version_id: str
    version_fingerprint: str
    sequence_signature: str
    segment_keys: tuple[str, ...]
    contract_id: str
    signer: str
    note: str = ""

    def __post_init__(self) -> None:
        object.__setattr__(self, "segment_keys", tuple(self.segment_keys))
        if self.signed_copies <= 0:
            raise ValueError("signed_copies must be positive")

    def to_dict(self) -> dict[str, Any]:
        return {
            "order_id": self.order_id,
            "customer_id": self.customer_id,
            "product_name": self.product_name,
            "policy": self.policy.value,
            "signed_copies": self.signed_copies,
            "signed_at": self.signed_at,
            "session_id": self.session_id,
            "version_id": self.version_id,
            "version_fingerprint": self.version_fingerprint,
            "sequence_signature": self.sequence_signature,
            "segment_keys": list(self.segment_keys),
            "contract_id": self.contract_id,
            "signer": self.signer,
            "note": self.note,
        }


@dataclass(frozen=True)
class PaperSignoff:
    signoff_id: str
    order_id: str
    signer: str
    customer_id: str
    copies: int
    signed_at: str
    product_name: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "signoff_id": self.signoff_id,
            "order_id": self.order_id,
            "signer": self.signer,
            "customer_id": self.customer_id,
            "copies": self.copies,
            "signed_at": self.signed_at,
            "product_name": self.product_name,
            "note": self.note,
        }


@dataclass(frozen=True)
class VoucherAmendment:
    amendment_id: str
    voucher_id: str
    kind: AmendmentKind
    amended_at: str
    old_value: Any
    new_value: Any
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "amendment_id": self.amendment_id,
            "voucher_id": self.voucher_id,
            "kind": self.kind.value,
            "amended_at": self.amended_at,
            "old_value": self.old_value,
            "new_value": self.new_value,
            "reason": self.reason,
        }


@dataclass
class PrintVoucher:
    """One printable voucher linked to an immutable signed order.

    The voucher is the object amended during the exercise: current screening
    packet/authorization, paper width and reprint quota.  Amendments are appended
    and never rewrite the original order.
    """

    voucher_id: str
    order_id: str
    contract_id: str
    paper_format: Any
    reprint_quota: int
    current_packet_id: Optional[str] = None
    authorization_id: Optional[str] = None
    status: str = "active"
    amendments: list[VoucherAmendment] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "voucher_id": self.voucher_id,
            "order_id": self.order_id,
            "contract_id": self.contract_id,
            "paper_format": self.paper_format.to_dict(),
            "reprint_quota": self.reprint_quota,
            "current_packet_id": self.current_packet_id,
            "authorization_id": self.authorization_id,
            "status": self.status,
            "amendments": [item.to_dict() for item in self.amendments],
        }


@dataclass(frozen=True)
class PrintRequest:
    request_id: str
    voucher_id: str
    copies: int
    requested_at: str
    purpose: PrintPurpose = PrintPurpose.REPRINT
    run_id: Optional[str] = None
    packet_id: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.purpose, PrintPurpose):
            object.__setattr__(self, "purpose", PrintPurpose(self.purpose))
        if self.copies <= 0:
            raise ValueError("print copies must be positive")


@dataclass
class CopyAccount:
    order_id: str
    signed_copies: int
    initial_printed: int = 0
    reprint_printed: int = 0
    signoff_copies: int = 0

    @property
    def total_printed(self) -> int:
        return self.initial_printed + self.reprint_printed

    def to_dict(self) -> dict[str, Any]:
        return {
            "order_id": self.order_id,
            "signed_copies": self.signed_copies,
            "initial_printed": self.initial_printed,
            "reprint_printed": self.reprint_printed,
            "total_printed": self.total_printed,
            "signoff_copies": self.signoff_copies,
        }


@dataclass(frozen=True)
class PrintRun:
    run_id: str
    request_id: str
    voucher_id: str
    order_id: str
    packet_id: str
    authorization_id: str
    purpose: PrintPurpose
    copies: int
    consumed_paper_mm: int
    created_at: str
    input_digest: str
    artifacts: tuple[Any, ...]
    files: tuple[str, ...] = ()

    @property
    def artifact_digests(self) -> tuple[str, ...]:
        return tuple(artifact.svg_sha256 for artifact in self.artifacts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "run_id": self.run_id,
            "request_id": self.request_id,
            "voucher_id": self.voucher_id,
            "order_id": self.order_id,
            "packet_id": self.packet_id,
            "authorization_id": self.authorization_id,
            "purpose": self.purpose.value,
            "copies": self.copies,
            "consumed_paper_mm": self.consumed_paper_mm,
            "created_at": self.created_at,
            "input_digest": self.input_digest,
            "artifact_digests": list(self.artifact_digests),
            "files": list(self.files),
            "artifacts": [artifact.to_dict() for artifact in self.artifacts],
        }


class OrderRegistry:
    """Append-mostly registry for signed orders, contracts and sign-offs."""

    def __init__(self) -> None:
        self.orders: dict[str, SignedPaperOrder] = {}
        self.contracts: dict[str, ReprintContract] = {}
        self.signoffs: list[PaperSignoff] = []

    def add_order(
        self, order: SignedPaperOrder, contract: Optional[ReprintContract] = None
    ) -> SignedPaperOrder:
        if order.order_id in self.orders:
            raise VoucherError(f"order {order.order_id!r} already registered")
        self.orders[order.order_id] = order
        if contract is not None:
            if contract.order_id != order.order_id:
                raise VoucherError("contract order id does not match signed order")
            if contract.contract_id != order.contract_id:
                raise VoucherError("contract id does not match signed order")
            self.contracts[contract.contract_id] = contract
        return order

    def order(self, order_id: str) -> SignedPaperOrder:
        try:
            return self.orders[order_id]
        except KeyError as exc:
            raise VoucherError(f"unknown signed order {order_id!r}") from exc

    def contract(self, contract_id: str) -> ReprintContract:
        try:
            return self.contracts[contract_id]
        except KeyError as exc:
            raise VoucherError(f"unknown reprint contract {contract_id!r}") from exc

    def add_signoff(self, signoff: PaperSignoff) -> PaperSignoff:
        if signoff.order_id not in self.orders:
            raise VoucherError(f"cannot sign off unknown order {signoff.order_id!r}")
        self.signoffs.append(signoff)
        return signoff

    def signoffs_for_order(self, order_id: str) -> tuple[PaperSignoff, ...]:
        return tuple(item for item in self.signoffs if item.order_id == order_id)
