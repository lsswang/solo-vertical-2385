"""Projection-side print eligibility built from delivery facts.

The authority does not print anything.  For every verified segment it re-checks
the four facts named in the brief:

1. the screening session and the immutable delivery receipts for that session;
2. the original reel/frame hashes in the verified segment;
3. the legal modification record and the authorization window covering its
   modification moment;
4. the active rest/hold authorization for that session and segment.

A separate screening authorization scopes which packet may be used and when.
The resulting packet is an evidenced, version-bound input to the print bench.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Optional, Sequence

from .distribution import DistributionIndex, IndexReport, VerifiedSegment
from .frames import FrameRange
from .print_domain import (
    EligibilityStatus,
    FrameCell,
    PrintDomainError,
    TimeWindow,
    canonical_json,
    digest,
    segment_key,
)


@dataclass(frozen=True)
class ScreeningSession:
    """One actual screening/handover event tied to a verified manifest."""

    session_id: str
    venue_id: str
    screened_at: str
    target_version: str
    manifest_id: str
    receipts: tuple[Any, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "receipts", tuple(self.receipts))


@dataclass(frozen=True)
class ScreeningAuthorization:
    """The projection-side authorization that permits a print packet."""

    authorization_id: str
    session_id: str
    target_version: str
    valid_window: TimeWindow
    scope_keys: frozenset[str]
    granted_by: str
    label: str = ""
    revoked_at: Optional[str] = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "scope_keys", frozenset(self.scope_keys))

    def active_at(self, moment: str) -> bool:
        if self.revoked_at is not None and moment >= self.revoked_at:
            return False
        return self.valid_window.contains(moment)

    def to_dict(self) -> dict[str, Any]:
        return {
            "authorization_id": self.authorization_id,
            "session_id": self.session_id,
            "target_version": self.target_version,
            "valid_window": self.valid_window.to_dict(),
            "scope_keys": sorted(self.scope_keys),
            "granted_by": self.granted_by,
            "label": self.label,
            "revoked_at": self.revoked_at,
        }


@dataclass(frozen=True)
class ModificationAuthorization:
    """Legal authority for a cut/restore at a particular moment."""

    authorization_id: str
    granted_by: str
    valid_window: TimeWindow
    allowed_transitions: frozenset[tuple[str, str]] = frozenset()
    allowed_sources: frozenset[str] = frozenset()
    revoked_at: Optional[str] = None

    def __post_init__(self) -> None:
        object.__setattr__(
            self, "allowed_transitions", frozenset(self.allowed_transitions)
        )
        object.__setattr__(self, "allowed_sources", frozenset(self.allowed_sources))

    def covers(
        self, modification: "LegalModification", *, at_modification: str
    ) -> bool:
        if self.revoked_at is not None and at_modification >= self.revoked_at:
            return False
        if not self.valid_window.contains(at_modification):
            return False
        if self.allowed_transitions and (
            modification.from_version,
            modification.to_version,
        ) not in self.allowed_transitions:
            return False
        if self.allowed_sources and modification.source_id not in self.allowed_sources:
            return False
        return True


@dataclass(frozen=True)
class LegalModification:
    """A recorded lawful edit/restore, including its exact moment."""

    modification_id: str
    authorization_id: str
    from_version: str
    to_version: str
    source_id: str
    src: FrameRange
    modified_at: str
    note: str = ""

    def key(self) -> tuple[str, str, int, int]:
        return self.to_version, self.source_id, self.src.start, self.src.end

    def to_dict(self) -> dict[str, Any]:
        return {
            "modification_id": self.modification_id,
            "authorization_id": self.authorization_id,
            "from_version": self.from_version,
            "to_version": self.to_version,
            "source_id": self.source_id,
            "src": self.src.to_dict(),
            "modified_at": self.modified_at,
            "note": self.note,
        }


@dataclass(frozen=True)
class RestHoldAuthorization:
    """Signed rest/hold grant for a segment used by the souvenir strip.

    This is the ``休止授权`` check: it covers the segment and the print/hold
    moment, and can be revoked or bounded by a window.
    """

    rest_id: str
    session_id: str
    segment_key: str
    valid_window: TimeWindow
    holder: str
    permits_commemorative_print: bool = True
    revoked_at: Optional[str] = None

    def active_at(self, moment: str) -> bool:
        if not self.permits_commemorative_print:
            return False
        if self.revoked_at is not None and moment >= self.revoked_at:
            return False
        return self.valid_window.contains(moment)

    def to_dict(self) -> dict[str, Any]:
        return {
            "rest_id": self.rest_id,
            "session_id": self.session_id,
            "segment_key": self.segment_key,
            "valid_window": self.valid_window.to_dict(),
            "holder": self.holder,
            "permits_commemorative_print": self.permits_commemorative_print,
            "revoked_at": self.revoked_at,
        }


@dataclass(frozen=True)
class EligibilityItem:
    """One audited segment and the concrete frame cells it supplies."""

    eligibility_id: str
    segment_key: str
    session_id: str
    authorization_id: str
    segment: VerifiedSegment
    cells: tuple[FrameCell, ...]
    evaluated_at: str
    status: EligibilityStatus
    reasons: tuple[str, ...]
    delivery_ok: bool
    source_ok: bool
    authorization_ok: bool
    modification_ok: bool
    modification_at: Optional[str]
    rest_ok: bool
    rest_authorization_id: Optional[str]
    audit_hash: str

    @property
    def eligible(self) -> bool:
        return self.status == EligibilityStatus.ELIGIBLE and not self.reasons

    def to_dict(self) -> dict[str, Any]:
        return {
            "eligibility_id": self.eligibility_id,
            "segment_key": self.segment_key,
            "session_id": self.session_id,
            "authorization_id": self.authorization_id,
            "segment": self.segment.to_dict(),
            "cells": [cell.to_dict() for cell in self.cells],
            "evaluated_at": self.evaluated_at,
            "status": self.status.value,
            "reasons": list(self.reasons),
            "delivery_ok": self.delivery_ok,
            "source_ok": self.source_ok,
            "authorization_ok": self.authorization_ok,
            "modification_ok": self.modification_ok,
            "modification_at": self.modification_at,
            "rest_ok": self.rest_ok,
            "rest_authorization_id": self.rest_authorization_id,
            "audit_hash": self.audit_hash,
        }


@dataclass(frozen=True)
class EligibilityPacket:
    """A frozen, hash-bound set of segment eligibilities for one print run."""

    packet_id: str
    authorization_id: str
    session_id: str
    target_version: str
    version_fingerprint: str
    evaluated_at: str
    items: tuple[EligibilityItem, ...]
    packet_hash: str

    @property
    def ok(self) -> bool:
        return bool(self.items) and all(item.eligible for item in self.items)

    @property
    def eligible_items(self) -> tuple[EligibilityItem, ...]:
        return tuple(item for item in self.items if item.eligible)

    def item_for_key(self, key: str) -> EligibilityItem:
        for item in self.items:
            if item.segment_key == key:
                return item
        raise KeyError(key)

    def to_dict(self) -> dict[str, Any]:
        return {
            "packet_id": self.packet_id,
            "authorization_id": self.authorization_id,
            "session_id": self.session_id,
            "target_version": self.target_version,
            "version_fingerprint": self.version_fingerprint,
            "evaluated_at": self.evaluated_at,
            "items": [item.to_dict() for item in self.items],
            "packet_hash": self.packet_hash,
            "ok": self.ok,
        }


class PrintEligibilityAuthority:
    """Audit reports, delivery facts and grants into print eligibility."""

    def __init__(self, index: DistributionIndex) -> None:
        self.index = index
        self.sessions: dict[str, ScreeningSession] = {}
        self.screening_authorizations: dict[str, ScreeningAuthorization] = {}
        self.modification_authorizations: dict[str, ModificationAuthorization] = {}
        self.modifications: dict[tuple[str, str, int, int], LegalModification] = {}
        self.rest_authorizations: dict[str, RestHoldAuthorization] = {}
        self.packets: dict[str, EligibilityPacket] = {}

    def register_session(self, session: ScreeningSession) -> ScreeningSession:
        self.sessions[session.session_id] = session
        return session

    def register_screening_authorization(
        self, authorization: ScreeningAuthorization
    ) -> ScreeningAuthorization:
        self.screening_authorizations[authorization.authorization_id] = authorization
        return authorization

    def register_modification_authorization(
        self, authorization: ModificationAuthorization
    ) -> ModificationAuthorization:
        self.modification_authorizations[authorization.authorization_id] = authorization
        return authorization

    def register_modification(self, modification: LegalModification) -> LegalModification:
        self.modifications[modification.key()] = modification
        return modification

    def register_rest_authorization(
        self, authorization: RestHoldAuthorization
    ) -> RestHoldAuthorization:
        self.rest_authorizations[authorization.segment_key] = authorization
        return authorization

    def issue_packet(
        self,
        packet_id: str,
        *,
        session_id: str,
        report: IndexReport,
        authorization_id: str,
        evaluated_at: str,
        selected_keys: Optional[Sequence[str]] = None,
    ) -> EligibilityPacket:
        if packet_id in self.packets:
            raise PrintDomainError(f"eligibility packet {packet_id!r} already exists")
        if not report.ok:
            raise PrintDomainError(
                f"cannot issue print packet from invalid report {report.manifest_id}: "
                + "; ".join(report.discrepancies)
            )
        try:
            session = self.sessions[session_id]
        except KeyError as exc:
            raise PrintDomainError(f"unknown screening session {session_id!r}") from exc
        try:
            authorization = self.screening_authorizations[authorization_id]
        except KeyError as exc:
            raise PrintDomainError(
                f"unknown screening authorization {authorization_id!r}"
            ) from exc

        selected = frozenset(selected_keys) if selected_keys is not None else None
        items: list[EligibilityItem] = []
        for position, segment in enumerate(report.verified_segments):
            key = segment_key(segment.target_version, segment.source_id, segment.src)
            if selected is not None and key not in selected:
                continue
            items.append(
                self._evaluate_segment(
                    eligibility_id=f"{packet_id}:item:{position}",
                    key=key,
                    segment=segment,
                    session=session,
                    authorization=authorization,
                    evaluated_at=evaluated_at,
                )
            )

        if selected is not None and len(items) != len(selected):
            missing = sorted(selected - {item.segment_key for item in items})
            raise PrintDomainError(f"selected segments missing from report: {missing}")

        version_fingerprint = report.verified_segments[0].evidence.timetable_fingerprint
        packet_hash = digest(
            {
                "packet_id": packet_id,
                "authorization_id": authorization_id,
                "session_id": session_id,
                "target_version": report.target_version,
                "evaluated_at": evaluated_at,
                "item_audit_hashes": [item.audit_hash for item in items],
            }
        )
        packet = EligibilityPacket(
            packet_id=packet_id,
            authorization_id=authorization_id,
            session_id=session_id,
            target_version=report.target_version,
            version_fingerprint=version_fingerprint,
            evaluated_at=evaluated_at,
            items=tuple(items),
            packet_hash=packet_hash,
        )
        self.packets[packet_id] = packet
        return packet

    def _evaluate_segment(
        self,
        *,
        eligibility_id: str,
        key: str,
        segment: VerifiedSegment,
        session: ScreeningSession,
        authorization: ScreeningAuthorization,
        evaluated_at: str,
    ) -> EligibilityItem:
        reasons: list[str] = []

        delivery_ok = self._check_delivery(session, segment)
        if not delivery_ok:
            reasons.append("delivery receipt/session does not evidence this version")

        source_ok, cells = self._check_source_and_cells(segment)
        if not source_ok:
            reasons.append("frame source fingerprints or boundary hashes mismatch")

        authorization_ok = self._check_screening_authorization(
            authorization, session, segment, key, evaluated_at
        )
        if not authorization_ok:
            reasons.append("screening authorization is inactive, scoped elsewhere, or revoked")

        modification_ok, modification_at = self._check_modification(segment)
        if not modification_ok:
            reasons.append("legal modification moment/authorization is missing or invalid")

        rest = self.rest_authorizations.get(key)
        rest_ok = bool(rest and rest.active_at(evaluated_at))
        if not rest_ok:
            reasons.append("缺少该场次/帧段的有效休止（rest/hold）授权")

        status = EligibilityStatus.ELIGIBLE if not reasons else EligibilityStatus.BLOCKED
        audit_hash = digest(
            {
                "eligibility_id": eligibility_id,
                "key": key,
                "segment_evidence": segment.evidence.to_dict(),
                "evaluated_at": evaluated_at,
                "delivery_ok": delivery_ok,
                "source_ok": source_ok,
                "authorization_ok": authorization_ok,
                "modification_ok": modification_ok,
                "modification_at": modification_at,
                "rest_ok": rest_ok,
                "rest_id": rest.rest_id if rest else None,
                "reasons": reasons,
            }
        )
        return EligibilityItem(
            eligibility_id=eligibility_id,
            segment_key=key,
            session_id=session.session_id,
            authorization_id=authorization.authorization_id,
            segment=segment,
            cells=tuple(cells),
            evaluated_at=evaluated_at,
            status=status,
            reasons=tuple(reasons),
            delivery_ok=delivery_ok,
            source_ok=source_ok,
            authorization_ok=authorization_ok,
            modification_ok=modification_ok,
            modification_at=modification_at,
            rest_ok=rest_ok,
            rest_authorization_id=rest.rest_id if rest else None,
            audit_hash=audit_hash,
        )

    def _check_delivery(
        self, session: ScreeningSession, segment: VerifiedSegment
    ) -> bool:
        if session.target_version != segment.target_version:
            return False
        expected_fp = segment.evidence.timetable_fingerprint
        if not session.receipts:
            return False
        for receipt in session.receipts:
            if getattr(receipt, "target_version", None) != segment.target_version:
                return False
            if getattr(receipt, "version_fingerprint", None) != expected_fp:
                return False
        return True

    def _check_source_and_cells(
        self, segment: VerifiedSegment
    ) -> tuple[bool, list[FrameCell]]:
        timetable = self.index.timetable(segment.target_version)
        reel = timetable.reels[segment.source_id]
        source_ok = (
            reel.fingerprint == segment.evidence.source_fingerprint
            and reel.frame_hash(segment.src.start) == segment.evidence.first_frame_hash
            and reel.frame_hash(segment.src.end - 1)
            == segment.evidence.last_frame_hash
        )
        cells: list[FrameCell] = []
        for offset, original_frame in enumerate(range(segment.src.start, segment.src.end)):
            one = FrameRange(original_frame, original_frame + 1)
            target_span = segment.target_span_for(one)
            cells.append(
                FrameCell(
                    source_id=segment.source_id,
                    original_frame=original_frame,
                    target_frame=target_span.start,
                    sequence_index=offset,
                    frame_hash=reel.frame_hash(original_frame),
                    source_fingerprint=reel.fingerprint,
                )
            )
        return source_ok, cells

    def _check_screening_authorization(
        self,
        authorization: ScreeningAuthorization,
        session: ScreeningSession,
        segment: VerifiedSegment,
        key: str,
        evaluated_at: str,
    ) -> bool:
        return (
            authorization.session_id == session.session_id
            and authorization.target_version == segment.target_version
            and key in authorization.scope_keys
            and authorization.active_at(evaluated_at)
        )

    def _check_modification(
        self, segment: VerifiedSegment
    ) -> tuple[bool, Optional[str]]:
        modification = self.modifications.get(
            (
                segment.target_version,
                segment.source_id,
                segment.src.start,
                segment.src.end,
            )
        )
        if modification is None:
            return False, None
        grant = self.modification_authorizations.get(modification.authorization_id)
        if grant is None:
            return False, modification.modified_at
        return grant.covers(modification, at_modification=modification.modified_at), (
            modification.modified_at
        )

    def same_source_identity(
        self,
        *,
        from_version: str,
        to_version: str,
        source_id: str,
        src: FrameRange,
    ):
        """Expose the index cross-version same-source proof for a route."""

        return self.index.assert_source_identity(
            source_id=source_id,
            src=src,
            from_version=from_version,
            to_version=to_version,
        )
