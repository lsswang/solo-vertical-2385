import hashlib
import tempfile
import unittest
from pathlib import Path

from theater_subtitles import (
    AmendmentKind,
    ContractPolicy,
    PaperStockShortage,
    PrintPurpose,
    ReprintQuotaExceeded,
    StripPlan,
)
from theater_subtitles.commemorative_route import (
    NOW,
    OLD_ORDER_ID,
    OLD_VOUCHER_ID,
    NEW_ORDER_ID,
    NEW_VOUCHER_ID,
    build_commemorative_scenario,
    run_reserved_old_route,
)
from theater_subtitles.print_domain import FORMAT_35
from theater_subtitles.print_records import (
    PaperInventory,
    PrintRequest,
    ReprintContract,
    SignedPaperOrder,
)


def svg_bytes(run, index=0):
    return Path(run.files[2 * index]).read_bytes()


class EligibilityAuditTests(unittest.TestCase):
    def setUp(self):
        self.scenario = build_commemorative_scenario()

    def test_packets_audit_session_source_modification_and_rest(self):
        s = self.scenario
        self.assertTrue(s.packet_pre.ok, [i.reasons for i in s.packet_pre.items])
        self.assertTrue(s.packet_open.ok, [i.reasons for i in s.packet_open.items])

        for packet in (s.packet_pre, s.packet_open):
            for item in packet.items:
                self.assertTrue(item.delivery_ok)
                self.assertTrue(item.source_ok)
                self.assertTrue(item.authorization_ok)
                self.assertTrue(item.modification_ok)
                self.assertTrue(item.rest_ok)
                self.assertTrue(item.modification_at)
                self.assertTrue(item.rest_authorization_id)
                self.assertEqual(len(item.audit_hash), 64)

        old_sequence = [
            (cell.source_id, cell.original_frame, cell.target_frame)
            for cell in s.plan_old.cells
        ]
        new_sequence = [
            (cell.source_id, cell.original_frame, cell.target_frame)
            for cell in s.plan_new.cells
        ]
        # Half-open A[2,5) contains original frames 2,3,4; B[0,1) is B0.
        self.assertEqual(
            old_sequence,
            [("A", 2, 0), ("A", 3, 1), ("A", 4, 2), ("B", 0, 3)],
        )
        # Restoring A5 inserts one cell and shifts B's target position.
        self.assertEqual(
            new_sequence,
            [
                ("A", 2, 0),
                ("A", 3, 1),
                ("A", 4, 2),
                ("A", 5, 3),
                ("B", 0, 4),
            ],
        )

        old_by_key = {
            (c.source_id, c.original_frame): c.frame_hash for c in s.plan_old.cells
        }
        new_by_key = {
            (c.source_id, c.original_frame): c.frame_hash for c in s.plan_new.cells
        }
        # The visually shared shots are byte-identical source frames even though
        # their ordinal/target positions and the strip signature change.
        for key in (("A", 2), ("A", 3), ("A", 4), ("B", 0)):
            self.assertEqual(old_by_key[key], new_by_key[key])
        self.assertNotEqual(
            s.plan_old.sequence_signature, s.plan_new.sequence_signature
        )
        self.assertNotEqual(s.pre_tt.fingerprint, s.open_tt.fingerprint)

        identity = s.identity_checks[0]
        self.assertEqual(identity.target_version, "cut-open")
        self.assertEqual(identity.src.start, 2)
        self.assertEqual(identity.src.end, 5)
        self.assertEqual(
            identity.evidence.source_fingerprint,
            s.pre_tt.reels["A"].fingerprint,
        )

    def test_missing_rest_authorization_blocks_segment(self):
        s = self.scenario
        key = s.pre_keys[0]
        del s.authority.rest_authorizations[key]
        blocked = s.authority.issue_packet(
            "PKT-PRE-NO-REST",
            session_id="SESSION-PRE-OPEN",
            report=s.pre_report,
            authorization_id="AUTH-PRE-PRINT",
            evaluated_at=NOW,
        )
        item = blocked.item_for_key(key)
        self.assertFalse(item.eligible)
        self.assertFalse(item.rest_ok)
        self.assertTrue(any("休止" in reason for reason in item.reasons))

    def test_print_time_outside_authorization_window_blocks_packet(self):
        s = self.scenario
        blocked = s.authority.issue_packet(
            "PKT-PRE-FUTURE-AUTH",
            session_id="SESSION-PRE-OPEN",
            report=s.pre_report,
            authorization_id="AUTH-PRE-PRINT",
            evaluated_at="2027-01-01T00:00:00Z",
        )
        self.assertFalse(blocked.ok)
        self.assertTrue(all(not item.authorization_ok for item in blocked.items))


class ReservedOldRouteTests(unittest.TestCase):
    def test_reserved_route_occupies_one_box_and_keeps_old_artifacts_immutable(self):
        with tempfile.TemporaryDirectory() as tmp:
            outcome = run_reserved_old_route(tmp)
            s = outcome.scenario
            shop = s.shop

            # The old exact group is reserved first: 4 strips * 132mm.
            self.assertEqual(outcome.old_hold.paper_mm, 528)
            self.assertEqual(outcome.old_hold_occupancy["reserved_mm"], 528)
            self.assertEqual(outcome.old_hold_occupancy["available_mm"], 1072)
            self.assertEqual(outcome.old_hold.status.value, "committed")

            # New labeled group holds 2 * 160mm after the old 528mm commit.
            self.assertEqual(outcome.new_hold.paper_mm, 320)
            self.assertEqual(outcome.new_hold_occupancy["used_mm"], 528)
            self.assertEqual(outcome.new_hold_occupancy["reserved_mm"], 320)
            self.assertEqual(outcome.new_hold_occupancy["available_mm"], 752)

            # Four real runs fit in the single 1600mm box.
            self.assertEqual(s.inventory.used_mm, 1272)
            self.assertEqual(s.inventory.reserved_mm, 0)
            self.assertEqual(s.inventory.available_mm, 328)

            runs_by_id = {run.run_id: run for run in outcome.runs}
            old_init = runs_by_id["RUN-OLD-INIT-4"]
            new_init = runs_by_id["RUN-NEW-INIT-2"]
            old_reprint = runs_by_id["RUN-OLD-REPRINT-2"]
            new_reprint = runs_by_id["RUN-NEW-REPRINT-1"]

            self.assertEqual(old_init.copies, 4)
            self.assertEqual(new_init.copies, 2)
            self.assertEqual(old_reprint.copies, 2)
            self.assertEqual(new_reprint.copies, 1)
            for run in outcome.runs:
                self.assertTrue(shop.verify_run_files(run), run.run_id)
                for path in run.files:
                    self.assertTrue(Path(path).exists())

            old_artifact = old_init.artifacts[0]
            old_svg = old_artifact.svg
            self.assertIn("cut-pre", old_svg)
            self.assertIn("定版原画面", old_svg)
            self.assertNotIn("cut-open", old_svg)
            self.assertEqual(
                hashlib.sha256(svg_bytes(old_init)).hexdigest(),
                old_artifact.svg_sha256,
            )

            new_artifact = new_init.artifacts[0]
            new_svg = new_artifact.svg
            self.assertIn("cut-open", new_svg)
            self.assertIn("经标识异版", new_svg)
            self.assertIn("A#5", new_svg)
            self.assertIn("target 4", new_svg)  # B shifted from old target 3.

            # The old first-delivered file is not overwritten by later runs.
            old_first_svg = Path(old_init.files[0])
            old_first_digest = hashlib.sha256(old_first_svg.read_bytes()).hexdigest()
            self.assertEqual(old_first_digest, old_artifact.svg_sha256)
            self.assertNotEqual(old_first_digest, new_artifact.svg_sha256)

            # Original signed order and contract remain queryable and unchanged.
            old_order = shop.registry.order(OLD_ORDER_ID)
            self.assertEqual(old_order.product_name, "开幕片")
            self.assertEqual(old_order.policy, ContractPolicy.FIXED_EXACT)
            self.assertEqual(old_order.signed_copies, 4)
            self.assertEqual(old_order.version_id, "cut-pre")
            self.assertEqual(old_order.sequence_signature, s.plan_old.sequence_signature)
            self.assertEqual(shop.registry.contract(old_order.contract_id).reprint_quota, 2)

            old_account = shop.account_for_order(OLD_ORDER_ID)
            self.assertEqual((old_account.initial_printed, old_account.reprint_printed), (4, 2))
            self.assertEqual(old_account.signoff_copies, 4)
            new_account = shop.account_for_order(NEW_ORDER_ID)
            self.assertEqual((new_account.initial_printed, new_account.reprint_printed), (2, 1))
            self.assertEqual(new_account.signoff_copies, 2)

            signoff_ids = {item.signoff_id for item in shop.registry.signoffs}
            self.assertEqual(
                signoff_ids,
                {"SIGNOFF-OLD-OPENING-4", "SIGNOFF-NEW-LABELED-2"},
            )
            for signoff in shop.registry.signoffs:
                self.assertEqual(signoff.product_name, "开幕片")

            # The fixed voucher cannot be moved to the restored authorization.
            self.assertIn("ContractViolation", outcome.blocked_old_variant_change)
            self.assertEqual(s.old_voucher.current_packet_id, "PKT-PRE-OPEN")
            self.assertEqual(s.old_voucher.authorization_id, "AUTH-PRE-PRINT")
            self.assertEqual(shop.amendments_for_voucher(OLD_VOUCHER_ID), ())

            # The separate labeled reprint is another authorized artifact; it
            # has a distinct ID/digest and does not replace the old delivered set.
            self.assertNotEqual(
                new_reprint.artifacts[0].artifact_id,
                old_init.artifacts[0].artifact_id,
            )
            self.assertNotEqual(
                new_reprint.artifacts[0].svg_sha256,
                old_init.artifacts[0].svg_sha256,
            )

    def test_insufficient_box_stock_refuses_before_reservation(self):
        s = build_commemorative_scenario()
        small_box = PaperInventory("BOX-TOO-SMALL", capacity_mm=100)
        s.shop.inventory = small_box
        with self.assertRaises(PaperStockShortage):
            s.shop.reserve(
                OLD_VOUCHER_ID,
                s.plan_old,
                copies=4,
                reservation_id="RSV-SMALL",
                request_id="REQ-SMALL",
                at=NOW,
            )
        self.assertEqual(small_box.reserved_mm, 0)
        self.assertEqual(small_box.used_mm, 0)


class VoucherMutationTests(unittest.TestCase):
    def _mutation_shop(self, tmp: Path):
        s = build_commemorative_scenario(tmp)
        old_label_plan = StripPlan.from_packet(
            "PLAN-MUT-OLD-LABELED",
            s.packet_pre,
            product_name="开幕片",
            policy=ContractPolicy.LABELED_VARIANT,
            label="经标识异版 · 原签 cut-pre",
        )
        new_label_plan = StripPlan.from_packet(
            "PLAN-MUT-NEW-LABELED",
            s.packet_open,
            product_name="开幕片",
            policy=ContractPolicy.LABELED_VARIANT,
            label="经标识异版 · 恢复镜 cut-open",
        )
        contract = ReprintContract(
            contract_id="CONTRACT-MUT",
            order_id="ORDER-MUT",
            policy=ContractPolicy.LABELED_VARIANT,
            base_signed_copies=2,
            reprint_quota=2,
            allowed_labels=("经标识异版",),
            allow_same_source_variant=True,
        )
        order = SignedPaperOrder(
            order_id="ORDER-MUT",
            customer_id="CUSTOMER-MUT",
            product_name="开幕片",
            policy=ContractPolicy.LABELED_VARIANT,
            signed_copies=2,
            signed_at="2026-12-06T21:00:00Z",
            session_id="SESSION-PRE-OPEN",
            version_id="cut-pre",
            version_fingerprint=s.pre_tt.fingerprint,
            sequence_signature=old_label_plan.sequence_signature,
            segment_keys=s.pre_keys,
            contract_id="CONTRACT-MUT",
            signer="MUT-CUSTOMER",
        )
        s.shop.add_signed_order(order, contract)
        voucher = s.shop.open_voucher(
            "VOUCHER-MUT",
            order_id="ORDER-MUT",
            paper_format=FORMAT_35,
            reprint_quota=2,
            packet=s.packet_pre,
        )
        return s, voucher, old_label_plan, new_label_plan

    def test_authorization_then_width_and_quota_amendments_produce_verified_prints(self):
        with tempfile.TemporaryDirectory() as tmp_name:
            tmp = Path(tmp_name)
            s, voucher, old_plan, new_plan = self._mutation_shop(tmp)
            shop = s.shop

            initial = shop.print_run(
                PrintRequest(
                    "REQ-MUT-INIT",
                    "VOUCHER-MUT",
                    copies=2,
                    requested_at="2026-12-06T21:00:00Z",
                    purpose=PrintPurpose.INITIAL,
                    run_id="RUN-MUT-INIT",
                ),
                s.packet_pre,
                old_plan,
            )
            self.assertTrue(shop.verify_run_files(initial))

            # First mutation: screening authorization/packet only.  Width and
            # quota must remain untouched.
            auth_amendment = shop.change_authorization(
                "VOUCHER-MUT",
                s.packet_open,
                amended_at="2026-12-06T21:05:00Z",
                reason="单改放映授权：获准同源翻剪",
            )
            self.assertEqual(auth_amendment.kind.value, "screening_authorization")
            self.assertEqual(voucher.paper_format.width_mm, 35)
            self.assertEqual(voucher.reprint_quota, 2)
            self.assertEqual(voucher.authorization_id, "AUTH-OPEN-PRINT")

            auth_run = shop.print_run(
                PrintRequest(
                    "REQ-MUT-AUTH",
                    "VOUCHER-MUT",
                    copies=1,
                    requested_at="2026-12-06T21:05:00Z",
                    purpose=PrintPurpose.REPRINT,
                    run_id="RUN-MUT-AUTH",
                ),
                s.packet_open,
                new_plan,
            )
            auth_artifact = auth_run.artifacts[0]
            self.assertTrue(shop.verify_run_files(auth_run))
            self.assertNotEqual(
                initial.artifacts[0].svg_sha256, auth_artifact.svg_sha256
            )
            self.assertNotEqual(svg_bytes(initial), svg_bytes(auth_run))
            self.assertEqual(initial.artifacts[0].plan.version_id, "cut-pre")
            self.assertEqual(auth_artifact.plan.version_id, "cut-open")
            self.assertIn('viewBox="0 0 160 35"', auth_artifact.svg)
            self.assertIn('height="23.00"', auth_artifact.svg)
            self.assertIn("A#5", auth_artifact.svg)

            # Second mutation under the same voucher: paper width only.
            wide_format = FORMAT_35.with_width(50, "paper-50mm")
            format_amendment = shop.amend_format(
                "VOUCHER-MUT",
                wide_format,
                amended_at="2026-12-06T21:10:00Z",
                reason="同一凭单改纸张幅面",
            )
            self.assertEqual(format_amendment.kind.value, "paper_format")
            self.assertEqual(voucher.reprint_quota, 2)
            self.assertEqual(voucher.authorization_id, "AUTH-OPEN-PRINT")

            width_run = shop.print_run(
                PrintRequest(
                    "REQ-MUT-WIDTH",
                    "VOUCHER-MUT",
                    copies=1,
                    requested_at="2026-12-06T21:10:00Z",
                    purpose=PrintPurpose.REPRINT,
                    run_id="RUN-MUT-WIDTH",
                ),
                s.packet_open,
                new_plan,
            )
            width_artifact = width_run.artifacts[0]
            self.assertTrue(shop.verify_run_files(width_run))

            # The two real print results differ in both bytes and geometry.
            self.assertNotEqual(auth_artifact.svg_sha256, width_artifact.svg_sha256)
            self.assertNotEqual(svg_bytes(auth_run), svg_bytes(width_run))
            self.assertEqual(width_artifact.paper_format.width_mm, 50)
            self.assertIn('width="160mm" height="50mm"', width_artifact.svg)
            self.assertIn('viewBox="0 0 160 50"', width_artifact.svg)
            self.assertIn('height="38.00"', width_artifact.svg)
            # The authorization-only print remains exactly verifiable on disk.
            self.assertEqual(
                hashlib.sha256(svg_bytes(auth_run)).hexdigest(),
                auth_artifact.svg_sha256,
            )

            # Original quota is now exhausted by the authorization and width runs.
            with self.assertRaises(ReprintQuotaExceeded):
                shop.print_run(
                    PrintRequest(
                        "REQ-MUT-OVER-QUOTA",
                        "VOUCHER-MUT",
                        copies=1,
                        requested_at="2026-12-06T21:11:00Z",
                        purpose=PrintPurpose.REPRINT,
                        run_id="RUN-MUT-OVER",
                    ),
                    s.packet_open,
                    new_plan,
                )

            # Amend the future reprintable quantity under the same voucher.
            quota_amendment = shop.amend_reprint_quota(
                "VOUCHER-MUT",
                5,
                amended_at="2026-12-06T21:15:00Z",
                reason="补印合同增补后续可补数量",
            )
            self.assertEqual(quota_amendment.new_value, 5)
            quota_run = shop.print_run(
                PrintRequest(
                    "REQ-MUT-QUOTA-2",
                    "VOUCHER-MUT",
                    copies=2,
                    requested_at="2026-12-06T21:15:00Z",
                    purpose=PrintPurpose.REPRINT,
                    run_id="RUN-MUT-QUOTA-2",
                ),
                s.packet_open,
                new_plan,
            )
            self.assertTrue(shop.verify_run_files(quota_run))
            account = shop.account_for_order("ORDER-MUT")
            self.assertEqual(account.initial_printed, 2)
            self.assertEqual(account.reprint_printed, 4)

            # One more uses the amended allowance; the fifth reprint is blocked.
            last_run = shop.print_run(
                PrintRequest(
                    "REQ-MUT-LAST",
                    "VOUCHER-MUT",
                    copies=1,
                    requested_at="2026-12-06T21:16:00Z",
                    purpose=PrintPurpose.REPRINT,
                    run_id="RUN-MUT-LAST",
                ),
                s.packet_open,
                new_plan,
            )
            self.assertEqual(shop.account_for_order("ORDER-MUT").reprint_printed, 5)
            self.assertTrue(shop.verify_run_files(last_run))
            with self.assertRaises(ReprintQuotaExceeded):
                shop.print_run(
                    PrintRequest(
                        "REQ-MUT-ONE-TOO-MANY",
                        "VOUCHER-MUT",
                        copies=1,
                        requested_at="2026-12-06T21:17:00Z",
                        purpose=PrintPurpose.REPRINT,
                        run_id="RUN-MUT-TOO-MANY",
                    ),
                    s.packet_open,
                    new_plan,
                )

            # The original signed order and original contract cap are still queryable.
            original_order = shop.registry.order("ORDER-MUT")
            self.assertEqual(original_order.product_name, "开幕片")
            self.assertEqual(original_order.signed_copies, 2)
            self.assertEqual(original_order.version_id, "cut-pre")
            self.assertEqual(
                original_order.sequence_signature, old_plan.sequence_signature
            )
            self.assertEqual(
                shop.registry.contract("CONTRACT-MUT").reprint_quota, 2
            )
            amendment_kinds = [
                item.kind
                for item in shop.amendments_for_voucher("VOUCHER-MUT")
            ]
            self.assertEqual(
                amendment_kinds,
                [
                    AmendmentKind.AUTHORIZATION,
                    AmendmentKind.FORMAT,
                    AmendmentKind.REPRINT_QUOTA,
                ],
            )


if __name__ == "__main__":
    unittest.main()
