"""The print bench: vouchers, copy accounts, stock occupation and real runs."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from .paper_strip import PaperStripArtifact, compose_paper_strip, verify_artifact_bundle
from .print_domain import (
    AmendmentKind,
    ContractPolicy,
    ContractViolation,
    CopyLimitExceeded,
    PaperFormat,
    PaperStockShortage,
    PrintDomainError,
    PrintPurpose,
    FORMAT_35,
    ReprintQuotaExceeded,
    StripPlan,
    VoucherError,
    digest,
)
from .print_eligibility import EligibilityPacket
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
    StockReservation,
    VoucherAmendment,
)


class PrintShop:
    """Stateful print station.

    The shop never mutates a signed order.  A voucher's current authorization,
    format and quota can be amended; every actual run snapshots the packet and
    plan and writes immutable SVG/JSON bundles while deducting real paper.
    """

    def __init__(
        self,
        *,
        registry: Optional[OrderRegistry] = None,
        inventory: Optional[PaperInventory] = None,
        output_dir: Optional[str | Path] = None,
    ) -> None:
        self.registry = registry or OrderRegistry()
        self.inventory = inventory or PaperInventory("box-default", 10_000)
        self.output_dir = Path(output_dir) if output_dir is not None else None
        if self.output_dir is not None:
            self.output_dir.mkdir(parents=True, exist_ok=True)
        self.vouchers: dict[str, PrintVoucher] = {}
        self.accounts: dict[str, CopyAccount] = {}
        self.runs: list[PrintRun] = []
        self.samples: list[PaperStripArtifact] = []
        self.reservations: dict[str, StockReservation] = {}
        self._amendment_seq = 0
        self._movement_seq = 0

    # -- orders and vouchers ---------------------------------------------

    def add_signed_order(
        self, order: SignedPaperOrder, contract: ReprintContract
    ) -> SignedPaperOrder:
        self.registry.add_order(order, contract)
        self.accounts[order.order_id] = CopyAccount(
            order_id=order.order_id, signed_copies=order.signed_copies
        )
        return order

    def open_voucher(
        self,
        voucher_id: str,
        *,
        order_id: str,
        paper_format: PaperFormat,
        reprint_quota: Optional[int] = None,
        packet: Optional[EligibilityPacket] = None,
    ) -> PrintVoucher:
        order = self.registry.order(order_id)
        contract = self.registry.contract(order.contract_id)
        if voucher_id in self.vouchers:
            raise VoucherError(f"voucher {voucher_id!r} already exists")
        quota = contract.reprint_quota if reprint_quota is None else reprint_quota
        if quota < 0:
            raise VoucherError("reprint quota must be nonnegative")
        voucher = PrintVoucher(
            voucher_id=voucher_id,
            order_id=order_id,
            contract_id=contract.contract_id,
            paper_format=paper_format,
            reprint_quota=quota,
            current_packet_id=packet.packet_id if packet is not None else None,
            authorization_id=packet.authorization_id if packet is not None else None,
        )
        self.vouchers[voucher_id] = voucher
        return voucher

    def _next_amendment_id(self, voucher_id: str, kind: AmendmentKind) -> str:
        self._amendment_seq += 1
        return f"AMND-{voucher_id}-{kind.value}-{self._amendment_seq:03d}"

    def change_authorization(
        self,
        voucher_id: str,
        packet: EligibilityPacket,
        *,
        amended_at: str,
        reason: str = "",
    ) -> VoucherAmendment:
        """Change only the screening authorization/packet on a voucher.

        A fixed-exact contract is protected here: a packet for another version
        or timetable fingerprint cannot be attached to its voucher.
        """

        voucher = self._voucher(voucher_id)
        order = self.registry.order(voucher.order_id)
        if order.policy == ContractPolicy.FIXED_EXACT:
            if (
                packet.target_version != order.version_id
                or packet.version_fingerprint != order.version_fingerprint
            ):
                raise ContractViolation(
                    f"fixed-exact order {order.order_id} is bound to "
                    f"{order.version_id}/{order.version_fingerprint[:12]}; "
                    f"refusing authorization for {packet.target_version}/"
                    f"{packet.version_fingerprint[:12]}"
                )
        old_value = {
            "packet_id": voucher.current_packet_id,
            "authorization_id": voucher.authorization_id,
        }
        new_value = {
            "packet_id": packet.packet_id,
            "authorization_id": packet.authorization_id,
            "target_version": packet.target_version,
            "version_fingerprint": packet.version_fingerprint,
        }
        amendment = VoucherAmendment(
            amendment_id=self._next_amendment_id(voucher_id, AmendmentKind.AUTHORIZATION),
            voucher_id=voucher_id,
            kind=AmendmentKind.AUTHORIZATION,
            amended_at=amended_at,
            old_value=old_value,
            new_value=new_value,
            reason=reason,
        )
        voucher.current_packet_id = packet.packet_id
        voucher.authorization_id = packet.authorization_id
        voucher.amendments.append(amendment)
        return amendment

    def amend_format(
        self,
        voucher_id: str,
        paper_format: PaperFormat,
        *,
        amended_at: str,
        reason: str = "",
    ) -> VoucherAmendment:
        voucher = self._voucher(voucher_id)
        old_value = voucher.paper_format.to_dict()
        amendment = VoucherAmendment(
            amendment_id=self._next_amendment_id(voucher_id, AmendmentKind.FORMAT),
            voucher_id=voucher_id,
            kind=AmendmentKind.FORMAT,
            amended_at=amended_at,
            old_value=old_value,
            new_value=paper_format.to_dict(),
            reason=reason,
        )
        voucher.paper_format = paper_format
        voucher.amendments.append(amendment)
        return amendment

    def amend_reprint_quota(
        self,
        voucher_id: str,
        reprint_quota: int,
        *,
        amended_at: str,
        reason: str = "",
    ) -> VoucherAmendment:
        if reprint_quota < 0:
            raise VoucherError("reprint quota must be nonnegative")
        voucher = self._voucher(voucher_id)
        amendment = VoucherAmendment(
            amendment_id=self._next_amendment_id(
                voucher_id, AmendmentKind.REPRINT_QUOTA
            ),
            voucher_id=voucher_id,
            kind=AmendmentKind.REPRINT_QUOTA,
            amended_at=amended_at,
            old_value=voucher.reprint_quota,
            new_value=reprint_quota,
            reason=reason,
        )
        voucher.reprint_quota = reprint_quota
        voucher.amendments.append(amendment)
        return amendment

    def register_signoff(
        self,
        order_id: str,
        *,
        signoff_id: str,
        signer: str,
        copies: int,
        signed_at: str,
        customer_id: Optional[str] = None,
        note: str = "",
    ) -> PaperSignoff:
        order = self.registry.order(order_id)
        account = self.accounts[order_id]
        if copies <= 0:
            raise VoucherError("signoff copies must be positive")
        if account.signoff_copies + copies > account.total_printed:
            raise VoucherError(
                f"cannot sign off {copies} copies; only {account.total_printed} "
                f"have been printed and {account.signoff_copies} already signed"
            )
        signoff = PaperSignoff(
            signoff_id=signoff_id,
            order_id=order_id,
            signer=signer,
            customer_id=customer_id or order.customer_id,
            copies=copies,
            signed_at=signed_at,
            product_name=order.product_name,
            note=note,
        )
        self.registry.add_signoff(signoff)
        account.signoff_copies += copies
        return signoff

    # -- stock and samples -------------------------------------------------

    def _new_movement_id(self, reservation_id: str, kind: str) -> str:
        self._movement_seq += 1
        return f"MOV-{reservation_id}-{kind}-{self._movement_seq:03d}"

    def reserve(
        self,
        voucher_id: str,
        plan: StripPlan,
        copies: int,
        *,
        reservation_id: str,
        request_id: str,
        at: str,
    ) -> StockReservation:
        voucher = self._voucher(voucher_id)
        if copies <= 0:
            raise PaperStockShortage("reserved copies must be positive")
        paper_mm = voucher.paper_format.length_for_cells(len(plan.cells)) * copies
        reservation = StockReservation(
            reservation_id=reservation_id,
            voucher_id=voucher_id,
            request_id=request_id,
            paper_mm=paper_mm,
            copies=copies,
            cell_count=len(plan.cells),
            created_at=at,
        )
        self.inventory.reserve(
            paper_mm,
            movement_id=self._new_movement_id(reservation_id, "reserve"),
            at=at,
            reservation_id=reservation_id,
        )
        self.reservations[reservation_id] = reservation
        return reservation

    def make_sample(
        self,
        *,
        sample_id: str,
        packet: EligibilityPacket,
        plan: StripPlan,
        at: str,
        paper_format: PaperFormat = FORMAT_35,
        write: bool = True,
    ) -> PaperStripArtifact:
        """Composite one verifiable sample without consuming order copy quota.

        The sample uses the exact frozen plan renderer and a chosen bench format;
        production ``print_run`` calls the same compositor and deducts stock.
        """

        if plan.packet_id != packet.packet_id:
            raise PrintDomainError("sample plan does not belong to packet")
        artifact = compose_paper_strip(
            artifact_id=sample_id,
            run_id="SAMPLE",
            request_id="SAMPLE",
            voucher_id=f"packet:{packet.packet_id}",
            order_id=f"plan:{plan.plan_id}",
            plan=plan,
            paper_format=paper_format,
            copy_index=1,
            copies_in_run=1,
            printed_at=at,
            artifact_kind="composite_sample",
        )
        if write and self.output_dir is not None:
            artifact.write_bundle(self.output_dir / "samples")
        self.samples.append(artifact)
        return artifact

    # -- printing ----------------------------------------------------------

    def print_run(
        self,
        request: PrintRequest,
        packet: EligibilityPacket,
        plan: StripPlan,
        *,
        reservation: Optional[StockReservation] = None,
    ) -> PrintRun:
        voucher = self._voucher(request.voucher_id)
        order = self.registry.order(voucher.order_id)
        contract = self.registry.contract(voucher.contract_id)
        run_id = request.run_id or f"RUN-{request.request_id}"
        packet_id = request.packet_id or packet.packet_id

        if packet.packet_id != packet_id:
            raise VoucherError(
                f"request packet {packet_id!r} does not match supplied packet "
                f"{packet.packet_id!r}"
            )
        if voucher.current_packet_id is not None and (
            voucher.current_packet_id != packet.packet_id
        ):
            raise ContractViolation(
                "packet is not the voucher's current authorized packet; use "
                "change_authorization before printing a different version"
            )
        if plan.packet_id != packet.packet_id:
            raise VoucherError("strip plan was not built from the supplied packet")
        if plan.policy != order.policy:
            raise ContractViolation(
                f"plan policy {plan.policy.value} does not match order policy "
                f"{order.policy.value}"
            )
        self._check_contract_policy(order, contract, packet, plan)
        self._check_copy_allowance(order, voucher, request)

        amount_mm = voucher.paper_format.length_for_cells(len(plan.cells)) * request.copies
        own_reservation = reservation is None
        if reservation is None:
            reservation = self.reserve(
                voucher.voucher_id,
                plan,
                request.copies,
                reservation_id=f"RSV-{request.request_id}",
                request_id=request.request_id,
                at=request.requested_at,
            )
        else:
            self._validate_existing_reservation(
                reservation, voucher, request, plan, amount_mm
            )

        files: list[str] = []
        artifacts: list[PaperStripArtifact] = []
        try:
            for copy_index in range(1, request.copies + 1):
                artifact = compose_paper_strip(
                    artifact_id=f"{run_id}-C{copy_index:02d}",
                    run_id=run_id,
                    request_id=request.request_id,
                    voucher_id=voucher.voucher_id,
                    order_id=order.order_id,
                    plan=plan,
                    paper_format=voucher.paper_format,
                    copy_index=copy_index,
                    copies_in_run=request.copies,
                    printed_at=request.requested_at,
                    artifact_kind=(
                        "initial_print"
                        if request.purpose == PrintPurpose.INITIAL
                        else "reprint"
                    ),
                )
                artifacts.append(artifact)
                if self.output_dir is not None:
                    svg_path, json_path = artifact.write_bundle(self.output_dir)
                    files.extend((str(svg_path), str(json_path)))
        except Exception:
            if own_reservation and reservation.status.value == "reserved":
                self.inventory.release(
                    reservation,
                    movement_id=self._new_movement_id(
                        reservation.reservation_id, "release-failure"
                    ),
                    at=request.requested_at,
                )
            raise

        self.inventory.commit(
            reservation,
            movement_id=self._new_movement_id(reservation.reservation_id, "commit"),
            at=request.requested_at,
        )

        account = self.accounts[order.order_id]
        if request.purpose == PrintPurpose.INITIAL:
            account.initial_printed += request.copies
        elif request.purpose == PrintPurpose.REPRINT:
            account.reprint_printed += request.copies
        else:  # pragma: no cover - samples use make_sample
            raise VoucherError("PrintRequest.SAMPLE is not a production print run")

        input_digest = digest(
            {
                "request_id": request.request_id,
                "purpose": request.purpose.value,
                "copies": request.copies,
                "packet_hash": packet.packet_hash,
                "plan_signature": plan.sequence_signature,
                "format": voucher.paper_format.to_dict(),
                "amendment_count": len(voucher.amendments),
            }
        )
        run = PrintRun(
            run_id=run_id,
            request_id=request.request_id,
            voucher_id=voucher.voucher_id,
            order_id=order.order_id,
            packet_id=packet.packet_id,
            authorization_id=packet.authorization_id,
            purpose=request.purpose,
            copies=request.copies,
            consumed_paper_mm=amount_mm,
            created_at=request.requested_at,
            input_digest=input_digest,
            artifacts=tuple(artifacts),
            files=tuple(files),
        )
        self.runs.append(run)
        return run

    # -- queries and verification ------------------------------------------

    def voucher(self, voucher_id: str) -> PrintVoucher:
        return self._voucher(voucher_id)

    def _voucher(self, voucher_id: str) -> PrintVoucher:
        try:
            return self.vouchers[voucher_id]
        except KeyError as exc:
            raise VoucherError(f"unknown print voucher {voucher_id!r}") from exc

    def runs_for_order(self, order_id: str) -> tuple[PrintRun, ...]:
        return tuple(run for run in self.runs if run.order_id == order_id)

    def runs_for_voucher(self, voucher_id: str) -> tuple[PrintRun, ...]:
        return tuple(run for run in self.runs if run.voucher_id == voucher_id)

    def amendments_for_voucher(self, voucher_id: str) -> tuple[VoucherAmendment, ...]:
        return tuple(self._voucher(voucher_id).amendments)

    def account_for_order(self, order_id: str) -> CopyAccount:
        return self.accounts[order_id]

    def verify_run_files(self, run: PrintRun) -> bool:
        if not run.files:
            return False
        if len(run.files) != 2 * len(run.artifacts):
            return False
        for index, artifact in enumerate(run.artifacts):
            svg_path = run.files[2 * index]
            json_path = run.files[2 * index + 1]
            if not verify_artifact_bundle(svg_path, json_path):
                return False
            if Path(svg_path).name != f"{artifact.artifact_id}.svg":
                return False
        return True

    # -- internal validation ------------------------------------------------

    def _check_contract_policy(
        self,
        order: SignedPaperOrder,
        contract: ReprintContract,
        packet: EligibilityPacket,
        plan: StripPlan,
    ) -> None:
        if not contract.active:
            raise ContractViolation(f"contract {contract.contract_id} is inactive")
        if order.policy == ContractPolicy.FIXED_EXACT:
            if (
                packet.target_version != order.version_id
                or packet.version_fingerprint != order.version_fingerprint
                or plan.sequence_signature != order.sequence_signature
            ):
                raise ContractViolation(
                    f"order {order.order_id} is a fixed-exact contract; the run "
                    "would print a different version or sequence"
                )
            if plan.policy is not ContractPolicy.FIXED_EXACT:
                raise ContractViolation("fixed-exact order requires fixed-exact plan")
            return

        if order.policy == ContractPolicy.LABELED_VARIANT:
            if not contract.allow_same_source_variant:
                raise ContractViolation(
                    f"contract {contract.contract_id} does not allow labeled variants"
                )
            if not plan.label.strip():
                raise ContractViolation("labeled variant strip must carry a label")
            if contract.allowed_labels and not any(
                token in plan.label for token in contract.allowed_labels
            ):
                raise ContractViolation(
                    f"plan label {plan.label!r} is outside allowed labels "
                    f"{contract.allowed_labels}"
                )

    def _check_copy_allowance(
        self, order: SignedPaperOrder, voucher: PrintVoucher, request: PrintRequest
    ) -> None:
        account = self.accounts[order.order_id]
        if request.purpose == PrintPurpose.INITIAL:
            if account.initial_printed + request.copies > order.signed_copies:
                raise CopyLimitExceeded(
                    f"order {order.order_id}: signed {order.signed_copies} initial "
                    f"copies, already printed {account.initial_printed}, request "
                    f"{request.copies}"
                )
        elif request.purpose == PrintPurpose.REPRINT:
            if account.reprint_printed + request.copies > voucher.reprint_quota:
                raise ReprintQuotaExceeded(
                    f"voucher {voucher.voucher_id}: reprint quota "
                    f"{voucher.reprint_quota}, already used "
                    f"{account.reprint_printed}, request {request.copies}"
                )
        else:
            raise VoucherError("use make_sample for composite samples")

    @staticmethod
    def _validate_existing_reservation(
        reservation: StockReservation,
        voucher: PrintVoucher,
        request: PrintRequest,
        plan: StripPlan,
        expected_mm: int,
    ) -> None:
        if reservation.voucher_id != voucher.voucher_id:
            raise PaperStockShortage("reservation belongs to another voucher")
        if reservation.request_id != request.request_id:
            raise PaperStockShortage("reservation belongs to another request")
        if reservation.paper_mm != expected_mm:
            raise PaperStockShortage(
                f"reservation paper {reservation.paper_mm} != required {expected_mm}"
            )
        if reservation.copies != request.copies or reservation.cell_count != len(
            plan.cells
        ):
            raise PaperStockShortage("reservation copy/cell count does not match run")
