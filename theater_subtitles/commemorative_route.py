"""End-to-end chosen route: reserve the exact old-customer strips first.

The route builds the same real materials used by the regression suite:

* ``cut-pre`` is the actual opening-night segment old customers signed for
  (A frames 2..5, then B frame 0);
* ``cut-open`` restores A frame 5 and shifts B to a later target position;
* both deliveries produce immutable receipts;
* the projection authority audits session, source, modification time and rest
  authorization and issues version-bound packets;
* one paper box is reserved/committed through the print bench.

The old fixed-exact order is fulfilled and reprinted only with its original
sequence.  The new labeled-variant order is a separate voucher/order and may use
the lawful same-source re-cut without replacing any old artifact.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from .chain import Manifest, ManifestChain
from .cues import CueSheet, LanguageAuthorization, TranslatedCue
from .delivery import DeliveryDesk, DeliveryRequest
from .distribution import DistributionIndex
from .frames import CompositionEntry, FrameRange, Timetable, build_synthetic_reel
from .print_domain import (
    FORMAT_35,
    ContractPolicy,
    ContractViolation,
    StripPlan,
    TimeWindow,
    segment_key,
)
from .print_eligibility import (
    LegalModification,
    ModificationAuthorization,
    PrintEligibilityAuthority,
    RestHoldAuthorization,
    ScreeningAuthorization,
    ScreeningSession,
)
from .print_records import (
    PaperInventory,
    PrintRequest,
    ReprintContract,
    SignedPaperOrder,
)
from .print_shop import PrintShop

NOW = "2026-12-06T19:30:00Z"
OLD_SIGNOFF_AT = "2026-12-06T19:45:00Z"
NEW_SIGNOFF_AT = "2026-12-06T20:05:00Z"
PRE_MODIFIED_AT = "2026-11-20T10:30:00Z"
OPEN_MODIFIED_AT = "2026-12-05T18:00:00Z"

PRODUCT = "开幕片"
OLD_ORDER_ID = "ORDER-OLD-OPENING-FIXED"
NEW_ORDER_ID = "ORDER-NEW-OPENING-LABELED"
OLD_VOUCHER_ID = "VOUCHER-OLD-FIXED"
NEW_VOUCHER_ID = "VOUCHER-NEW-LABELED"
BOX_ID = "BOX-OPENING-ONE"
BOX_CAPACITY_MM = 1_600


def _cue(source_id: str, start: int, end: int, text: str, cue_id: str) -> TranslatedCue:
    return TranslatedCue(
        cue_id=cue_id,
        source_id=source_id,
        src=FrameRange(start, end),
        text=text,
        language="en",
        script="latin",
    )


def _sheet(sheet_id: str, version: str, cues: tuple[TranslatedCue, ...]) -> CueSheet:
    return CueSheet(
        sheet_id=sheet_id,
        target_version=version,
        language="en",
        script="latin",
        cues=cues,
    )


def _timetable_pre(reel_a, reel_b) -> Timetable:
    return Timetable(
        reels={"A": reel_a, "B": reel_b},
        composition=(
            CompositionEntry("A", FrameRange(2, 5)),
            CompositionEntry("B", FrameRange(0, 1)),
        ),
    )


def _timetable_open(reel_a, reel_b) -> Timetable:
    return Timetable(
        reels={"A": reel_a, "B": reel_b},
        composition=(
            CompositionEntry("A", FrameRange(2, 6)),
            CompositionEntry("B", FrameRange(0, 1)),
        ),
    )


@dataclass
class CommemorativeScenario:
    output_dir: Optional[Path]
    index: DistributionIndex
    chain: ManifestChain
    desk: DeliveryDesk
    reel_a: Any
    reel_b: Any
    pre_tt: Timetable
    open_tt: Timetable
    pre_report: Any
    open_report: Any
    pre_receipts: tuple[Any, ...]
    open_receipts: tuple[Any, ...]
    authority: PrintEligibilityAuthority
    packet_pre: Any
    packet_open: Any
    plan_old: StripPlan
    plan_new: StripPlan
    identity_checks: tuple[Any, ...]
    inventory: PaperInventory
    shop: PrintShop
    old_order: SignedPaperOrder
    new_order: SignedPaperOrder
    old_contract: ReprintContract
    new_contract: ReprintContract
    old_voucher: Any
    new_voucher: Any
    pre_keys: tuple[str, ...]
    open_keys: tuple[str, ...]


@dataclass
class RouteOutcome:
    scenario: CommemorativeScenario
    samples: tuple[Any, ...]
    old_hold: Any
    new_hold: Any
    runs: tuple[Any, ...]
    old_hold_occupancy: dict[str, Any]
    new_hold_occupancy: dict[str, Any]
    blocked_old_variant_change: str = ""

    def summary(self) -> dict[str, Any]:
        shop = self.scenario.shop
        return {
            "box": self.scenario.inventory.to_dict(),
            "old_hold_occupancy": self.old_hold_occupancy,
            "new_hold_occupancy": self.new_hold_occupancy,
            "orders": {
                order_id: shop.registry.order(order_id).to_dict()
                for order_id in (OLD_ORDER_ID, NEW_ORDER_ID)
            },
            "accounts": {
                order_id: shop.account_for_order(order_id).to_dict()
                for order_id in (OLD_ORDER_ID, NEW_ORDER_ID)
            },
            "vouchers": {
                voucher_id: shop.voucher(voucher_id).to_dict()
                for voucher_id in (OLD_VOUCHER_ID, NEW_VOUCHER_ID)
            },
            "runs": [run.to_dict() for run in self.runs],
            "signoffs": [
                signoff.to_dict()
                for signoff in shop.registry.signoffs
            ],
            "blocked_old_variant_change": self.blocked_old_variant_change,
            "verified_run_files": {
                run.run_id: shop.verify_run_files(run) for run in self.runs
            },
            "sample_ids": [artifact.artifact_id for artifact in self.samples],
        }


def build_commemorative_scenario(output_dir: str | Path | None = None) -> CommemorativeScenario:
    """Build all evidence, eligibility, orders and vouchers without printing."""

    output_path = Path(output_dir) if output_dir is not None else None
    print_root = output_path / "commemorative-prints" if output_path is not None else None
    delivery_root = output_path / "delivery" if output_path is not None else None

    reel_a = build_synthetic_reel("A", 12, marker="alpha")
    reel_b = build_synthetic_reel("B", 12, marker="beta")
    pre_tt = _timetable_pre(reel_a, reel_b)
    open_tt = _timetable_open(reel_a, reel_b)

    index = DistributionIndex()
    index.register_timetable("cut-pre", pre_tt)
    index.register_timetable("cut-open", open_tt)

    chain = ManifestChain({"distribution": b"commemorative-key"})
    pre_manifest = Manifest.from_timetable(
        pre_tt, manifest_id="MAN-PRE-OPEN", target_version="cut-pre", signer="distribution"
    )
    open_manifest = Manifest.from_timetable(
        open_tt, manifest_id="MAN-OPEN-RESTORED", target_version="cut-open", signer="distribution"
    )
    chain.append(pre_manifest, signer="distribution")
    pre_report = index.verify(pre_manifest, chain=chain)
    chain.append(open_manifest, signer="distribution")
    open_report = index.verify(open_manifest, chain=chain)
    if not pre_report.ok or not open_report.ok:
        raise RuntimeError(
            f"timetable verification failed: pre={pre_report.discrepancies} "
            f"open={open_report.discrepancies}"
        )

    desk = DeliveryDesk(root=delivery_root)
    desk.make_available("en", "latin")
    desk.receive_cue_sheet(
        _sheet(
            "sheet-pre-opening",
            "cut-pre",
            (_cue("A", 2, 4, "opening kept line", "cue-pre-a24"),),
        )
    )
    pre_delivery = desk.deliver(
        DeliveryRequest(
            request_id="DELIVERY-PRE-OPEN",
            target_version="cut-pre",
            segments=pre_report.verified_segments,
            authorizations=(LanguageAuthorization("en", "latin", "cred-opening"),),
            presented_credentials=frozenset({"cred-opening"}),
            order_id="screening-session-pre",
        )
    )
    pre_receipts = pre_delivery.all_receipts
    if len(pre_receipts) != 1:
        raise RuntimeError(f"expected one pre delivery receipt, got {pre_receipts}")

    desk.receive_cue_sheet(
        _sheet(
            "sheet-open-restored",
            "cut-open",
            (
                _cue("A", 2, 4, "opening kept line", "cue-open-a24"),
                _cue("A", 5, 6, "restored shot line", "cue-open-a5"),
            ),
        )
    )
    open_delivery = desk.deliver(
        DeliveryRequest(
            request_id="DELIVERY-OPEN-RESTORED",
            target_version="cut-open",
            segments=open_report.verified_segments,
            authorizations=(LanguageAuthorization("en", "latin", "cred-opening"),),
            presented_credentials=frozenset({"cred-opening"}),
            order_id="screening-session-open",
        )
    )
    open_receipts = open_delivery.all_receipts
    if len(open_receipts) != 2:
        raise RuntimeError(f"expected two open delivery receipts, got {open_receipts}")

    pre_keys = tuple(
        segment_key(seg.target_version, seg.source_id, seg.src)
        for seg in pre_report.verified_segments
    )
    open_keys = tuple(
        segment_key(seg.target_version, seg.source_id, seg.src)
        for seg in open_report.verified_segments
    )

    authority = PrintEligibilityAuthority(index)
    authority.register_session(
        ScreeningSession(
            session_id="SESSION-PRE-OPEN",
            venue_id="VENUE-FILM-HALL",
            screened_at="2026-11-22T20:00:00Z",
            target_version="cut-pre",
            manifest_id="MAN-PRE-OPEN",
            receipts=pre_receipts,
        )
    )
    authority.register_session(
        ScreeningSession(
            session_id="SESSION-OPEN-RESTORED",
            venue_id="VENUE-FILM-HALL",
            screened_at="2026-12-05T20:30:00Z",
            target_version="cut-open",
            manifest_id="MAN-OPEN-RESTORED",
            receipts=open_receipts,
        )
    )

    authority.register_screening_authorization(
        ScreeningAuthorization(
            authorization_id="AUTH-PRE-PRINT",
            session_id="SESSION-PRE-OPEN",
            target_version="cut-pre",
            valid_window=TimeWindow("2026-11-22T00:00:00Z", "2026-12-31T00:00:00Z"),
            scope_keys=frozenset(pre_keys),
            granted_by="distribution-rights",
            label="old opening-night print authorization",
        )
    )
    authority.register_screening_authorization(
        ScreeningAuthorization(
            authorization_id="AUTH-OPEN-PRINT",
            session_id="SESSION-OPEN-RESTORED",
            target_version="cut-open",
            valid_window=TimeWindow("2026-12-05T00:00:00Z", "2026-12-31T00:00:00Z"),
            scope_keys=frozenset(open_keys),
            granted_by="distribution-rights",
            label="approved same-source re-edit print authorization",
        )
    )

    authority.register_modification_authorization(
        ModificationAuthorization(
            authorization_id="MODAUTH-PRE-CUT",
            granted_by="film-legal",
            valid_window=TimeWindow("2026-11-20T00:00:00Z", "2026-11-21T00:00:00Z"),
            allowed_transitions=frozenset({("source-master", "cut-pre")}),
            allowed_sources=frozenset({"A", "B"}),
        )
    )
    authority.register_modification_authorization(
        ModificationAuthorization(
            authorization_id="MODAUTH-OPEN-RESTORE",
            granted_by="film-legal",
            valid_window=TimeWindow("2026-12-05T00:00:00Z", "2026-12-06T00:00:00Z"),
            allowed_transitions=frozenset({("cut-pre", "cut-open")}),
            allowed_sources=frozenset({"A", "B"}),
        )
    )

    for source_id, src in (("A", FrameRange(2, 5)), ("B", FrameRange(0, 1))):
        authority.register_modification(
            LegalModification(
                modification_id=f"MOD-PRE-{source_id}",
                authorization_id="MODAUTH-PRE-CUT",
                from_version="source-master",
                to_version="cut-pre",
                source_id=source_id,
                src=src,
                modified_at=PRE_MODIFIED_AT,
                note="actual opening-night composition",
            )
        )
    for source_id, src in (("A", FrameRange(2, 6)), ("B", FrameRange(0, 1))):
        authority.register_modification(
            LegalModification(
                modification_id=f"MOD-OPEN-{source_id}",
                authorization_id="MODAUTH-OPEN-RESTORE",
                from_version="cut-pre",
                to_version="cut-open",
                source_id=source_id,
                src=src,
                modified_at=OPEN_MODIFIED_AT,
                note="restore A5; B ordinal shifts after the inserted shot",
            )
        )

    for key in pre_keys:
        source_id = key.split("|")[1]
        authority.register_rest_authorization(
            RestHoldAuthorization(
                rest_id=f"REST-PRE-{source_id}",
                session_id="SESSION-PRE-OPEN",
                segment_key=key,
                valid_window=TimeWindow("2026-11-22T00:00:00Z", "2026-12-31T00:00:00Z"),
                holder="commemorative-rights-holder",
            )
        )
    for key in open_keys:
        source_id = key.split("|")[1]
        authority.register_rest_authorization(
            RestHoldAuthorization(
                rest_id=f"REST-OPEN-{source_id}",
                session_id="SESSION-OPEN-RESTORED",
                segment_key=key,
                valid_window=TimeWindow("2026-12-05T00:00:00Z", "2026-12-31T00:00:00Z"),
                holder="commemorative-rights-holder",
            )
        )

    packet_pre = authority.issue_packet(
        "PKT-PRE-OPEN",
        session_id="SESSION-PRE-OPEN",
        report=pre_report,
        authorization_id="AUTH-PRE-PRINT",
        evaluated_at=NOW,
    )
    packet_open = authority.issue_packet(
        "PKT-OPEN-RESTORED",
        session_id="SESSION-OPEN-RESTORED",
        report=open_report,
        authorization_id="AUTH-OPEN-PRINT",
        evaluated_at=NOW,
    )
    if not packet_pre.ok or not packet_open.ok:
        raise RuntimeError(
            f"eligibility packets not eligible: pre={packet_pre.to_dict()} "
            f"open={packet_open.to_dict()}"
        )

    plan_old = StripPlan.from_packet(
        "PLAN-OLD-FIXED-SEQUENCE",
        packet_pre,
        product_name=PRODUCT,
        policy=ContractPolicy.FIXED_EXACT,
        label="定版原画面 · cut-pre · 实际放映段",
    )
    plan_new = StripPlan.from_packet(
        "PLAN-NEW-LABELED-SEQUENCE",
        packet_open,
        product_name=PRODUCT,
        policy=ContractPolicy.LABELED_VARIANT,
        label="经标识异版 · cut-open · 恢复一镜同源翻剪",
    )

    identity_checks = (
        authority.same_source_identity(
            from_version="cut-pre",
            to_version="cut-open",
            source_id="A",
            src=FrameRange(2, 5),
        ),
        authority.same_source_identity(
            from_version="cut-pre",
            to_version="cut-open",
            source_id="B",
            src=FrameRange(0, 1),
        ),
    )

    inventory = PaperInventory(BOX_ID, BOX_CAPACITY_MM)
    shop = PrintShop(inventory=inventory, output_dir=print_root)

    old_contract = ReprintContract(
        contract_id="CONTRACT-OLD-FIXED-2REPRINT",
        order_id=OLD_ORDER_ID,
        policy=ContractPolicy.FIXED_EXACT,
        base_signed_copies=4,
        reprint_quota=2,
        allowed_labels=("定版",),
        allow_same_source_variant=False,
    )
    new_contract = ReprintContract(
        contract_id="CONTRACT-NEW-LABELED-1REPRINT",
        order_id=NEW_ORDER_ID,
        policy=ContractPolicy.LABELED_VARIANT,
        base_signed_copies=2,
        reprint_quota=1,
        allowed_labels=("经标识异版",),
        allow_same_source_variant=True,
    )
    old_order = SignedPaperOrder(
        order_id=OLD_ORDER_ID,
        customer_id="CUSTOMER-OLD-FIXED",
        product_name=PRODUCT,
        policy=ContractPolicy.FIXED_EXACT,
        signed_copies=4,
        signed_at="2026-11-22T21:10:00Z",
        session_id="SESSION-PRE-OPEN",
        version_id="cut-pre",
        version_fingerprint=pre_tt.fingerprint,
        sequence_signature=plan_old.sequence_signature,
        segment_keys=pre_keys,
        contract_id=old_contract.contract_id,
        signer="OLD-CUSTOMER",
        note="旧客户持定版契约；两次签领凭证均写开幕片",
    )
    new_order = SignedPaperOrder(
        order_id=NEW_ORDER_ID,
        customer_id="CUSTOMER-NEW-LABELED",
        product_name=PRODUCT,
        policy=ContractPolicy.LABELED_VARIANT,
        signed_copies=2,
        signed_at="2026-12-06T18:20:00Z",
        session_id="SESSION-OPEN-RESTORED",
        version_id="cut-open",
        version_fingerprint=open_tt.fingerprint,
        sequence_signature=plan_new.sequence_signature,
        segment_keys=open_keys,
        contract_id=new_contract.contract_id,
        signer="NEW-CUSTOMER",
        note="新客户接受经标识的同源异版",
    )
    shop.add_signed_order(old_order, old_contract)
    shop.add_signed_order(new_order, new_contract)
    shop.open_voucher(
        OLD_VOUCHER_ID,
        order_id=OLD_ORDER_ID,
        paper_format=FORMAT_35,
        packet=packet_pre,
    )
    shop.open_voucher(
        NEW_VOUCHER_ID,
        order_id=NEW_ORDER_ID,
        paper_format=FORMAT_35,
        packet=packet_open,
    )

    return CommemorativeScenario(
        output_dir=print_root,
        index=index,
        chain=chain,
        desk=desk,
        reel_a=reel_a,
        reel_b=reel_b,
        pre_tt=pre_tt,
        open_tt=open_tt,
        pre_report=pre_report,
        open_report=open_report,
        pre_receipts=pre_receipts,
        open_receipts=open_receipts,
        authority=authority,
        packet_pre=packet_pre,
        packet_open=packet_open,
        plan_old=plan_old,
        plan_new=plan_new,
        identity_checks=identity_checks,
        inventory=inventory,
        shop=shop,
        old_order=old_order,
        new_order=new_order,
        old_contract=old_contract,
        new_contract=new_contract,
        old_voucher=shop.voucher(OLD_VOUCHER_ID),
        new_voucher=shop.voucher(NEW_VOUCHER_ID),
        pre_keys=pre_keys,
        open_keys=open_keys,
    )


def _occupancy(inventory: PaperInventory, reservation_id: str) -> dict[str, Any]:
    return {
        "reservation_id": reservation_id,
        "capacity_mm": inventory.capacity_mm,
        "used_mm": inventory.used_mm,
        "reserved_mm": inventory.reserved_mm,
        "available_mm": inventory.available_mm,
    }


def run_reserved_old_route(output_dir: str | Path | None = None) -> RouteOutcome:
    """Choose and execute route A: reserve exact old strips and fulfill early."""

    scenario = build_commemorative_scenario(output_dir)
    shop = scenario.shop

    sample_old = shop.make_sample(
        sample_id="SAMPLE-OLD-EXACT-PROOF",
        packet=scenario.packet_pre,
        plan=scenario.plan_old,
        at=NOW,
        paper_format=FORMAT_35,
    )
    sample_new = shop.make_sample(
        sample_id="SAMPLE-NEW-LABELED-PROOF",
        packet=scenario.packet_open,
        plan=scenario.plan_new,
        at=NOW,
        paper_format=FORMAT_35,
    )

    old_hold = shop.reserve(
        OLD_VOUCHER_ID,
        scenario.plan_old,
        copies=4,
        reservation_id="RSV-OLD-EARLY-4",
        request_id="REQ-OLD-INIT",
        at=NOW,
    )
    old_hold_occupancy = _occupancy(scenario.inventory, old_hold.reservation_id)
    old_init_request = PrintRequest(
        request_id="REQ-OLD-INIT",
        voucher_id=OLD_VOUCHER_ID,
        copies=4,
        requested_at=NOW,
        purpose="initial",
        run_id="RUN-OLD-INIT-4",
    )
    old_init_run = shop.print_run(
        old_init_request,
        scenario.packet_pre,
        scenario.plan_old,
        reservation=old_hold,
    )
    shop.register_signoff(
        OLD_ORDER_ID,
        signoff_id="SIGNOFF-OLD-OPENING-4",
        signer="OLD-CUSTOMER",
        copies=4,
        signed_at=OLD_SIGNOFF_AT,
        note="旧客户早履行：领取四组定版开幕片纸带",
    )

    new_hold = shop.reserve(
        NEW_VOUCHER_ID,
        scenario.plan_new,
        copies=2,
        reservation_id="RSV-NEW-LABELED-2",
        request_id="REQ-NEW-INIT",
        at=NOW,
    )
    new_hold_occupancy = _occupancy(scenario.inventory, new_hold.reservation_id)
    new_init_request = PrintRequest(
        request_id="REQ-NEW-INIT",
        voucher_id=NEW_VOUCHER_ID,
        copies=2,
        requested_at=NOW,
        purpose="initial",
        run_id="RUN-NEW-INIT-2",
    )
    new_init_run = shop.print_run(
        new_init_request,
        scenario.packet_open,
        scenario.plan_new,
        reservation=new_hold,
    )
    shop.register_signoff(
        NEW_ORDER_ID,
        signoff_id="SIGNOFF-NEW-LABELED-2",
        signer="NEW-CUSTOMER",
        copies=2,
        signed_at=NEW_SIGNOFF_AT,
        note="新客户签领经标识异版",
    )

    old_reprint_request = PrintRequest(
        request_id="REQ-OLD-REPRINT-2",
        voucher_id=OLD_VOUCHER_ID,
        copies=2,
        requested_at="2026-12-06T20:20:00Z",
        purpose="reprint",
        run_id="RUN-OLD-REPRINT-2",
    )
    old_reprint_run = shop.print_run(
        old_reprint_request, scenario.packet_pre, scenario.plan_old
    )

    new_reprint_request = PrintRequest(
        request_id="REQ-NEW-REPRINT-1",
        voucher_id=NEW_VOUCHER_ID,
        copies=1,
        requested_at="2026-12-06T20:30:00Z",
        purpose="reprint",
        run_id="RUN-NEW-REPRINT-1",
    )
    new_reprint_run = shop.print_run(
        new_reprint_request, scenario.packet_open, scenario.plan_new
    )

    blocked_old_variant_change = ""
    try:
        shop.change_authorization(
            OLD_VOUCHER_ID,
            scenario.packet_open,
            amended_at="2026-12-06T20:40:00Z",
            reason="attempt to move fixed old voucher onto restored variant",
        )
    except ContractViolation as exc:
        blocked_old_variant_change = f"{type(exc).__name__}: {exc}"

    return RouteOutcome(
        scenario=scenario,
        samples=(sample_old, sample_new),
        old_hold=old_hold,
        new_hold=new_hold,
        runs=(old_init_run, new_init_run, old_reprint_run, new_reprint_run),
        old_hold_occupancy=old_hold_occupancy,
        new_hold_occupancy=new_hold_occupancy,
        blocked_old_variant_change=blocked_old_variant_change,
    )
