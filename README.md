# theater_subtitles

A standalone, dependency-free Python model of a cross-venue theatrical subtitle
pipeline. Everything is addressed by **original frame number**, never by
timecode. The chain only stores what the distribution unit signed; the
distribution index verifies those signatures against the *actual* sample film
timetable; the delivery desk delivers line by line from freshly issued version
frame segments.

```
python3 -m unittest discover -s tests -v   # run the suite (25 tests)
python3 -m theater_subtitles.demo          # end-to-end subtitle walkthrough
python3 -m theater_subtitles.commemorative_demo  # reserved old-customer strip route
```

## Modules

| Module | Responsibility |
| --- | --- |
| `frames.py` | Half-open `FrameRange`, real `SourceReel` (bytes + fingerprints), rational playback `rate`, actual `Timetable`. |
| `mapping.py` | `EditMapping` from original → target frames. Explicit `Gap`s; lookups **refuse** to interpolate across discontinuities. Rational rates (2 = slow motion, `1/2` = shrunk segment). |
| `chain.py` | Append-only, hash-linked chain of HMAC-signed `Manifest`s. `verify_integrity()` detects tampering. Manifests are partial by nature. |
| `distribution.py` | `DistributionIndex.verify()` checks a signed manifest against the real timetable and emits evidenced `VerifiedSegment`s. Refuses frames not actually present. `request_segment()` serves translator fragment requests; `assert_source_identity()` blocks cross-version timecode reuse. |
| `cues.py` | `Cue`, `TranslatedCue`, `CueSheet`, `ScriptTicket`, `LanguageAuthorization`, `DeliveredCue` (with `render_srt`). |
| `delivery.py` | `DeliveryDesk`: holds available scripts, received word sheets (valid/draft), screening windows, and immutable `Receipt`s. Line-by-line delivery, per-script credential gating, real SRT materialization. |
| `kit.py` | `ReleaseKit`: positions frozen before dispatch, renders **offline** without the master library, and detects a modified source reel as stale. |
| `framework.py` | `Framework` + `FrameworkSession`: segmented originals + authorized mapping; schedule only after the version is fixed, only requested languages, with back-checks against still-authorized source drafts. |
| `order.py` | Ordinary screening order wired from real material through verification to the desk. |
| `print_domain.py` | Printing domain primitives: policy contracts, time windows, frame cells, physical `PaperFormat`, version-bound `StripPlan`, errors. |
| `print_eligibility.py` | `PrintEligibilityAuthority` turns verified reports + delivery receipts into per-segment packets after checking session, frame source, legal modification moment and rest/hold authorization. |
| `paper_strip.py` | Dependency-free real SVG paper-strip compositor; every artifact is frozen with its exact SVG SHA-256 and written with a JSON manifest. |
| `print_records.py` | One-box `PaperInventory` reservations/commits, immutable signed orders/contracts/sign-offs, amendable vouchers, copy accounts and `PrintRun` records. |
| `print_shop.py` | `PrintShop`: samples, voucher authorization/width/quota amendments, policy/copy/stock validation, actual file-bearing print runs and bundle verification. |
| `commemorative_route.py` | Builds the `cut-pre` → restored `cut-open` scenario and executes the chosen route: reserve and fulfill the old fixed-exact group first, then the labeled variant and separate reprints. |
| `commemorative.py` / `printing.py` | Convenience facades re-exporting the printing API with domain-friendly aliases (`PrintStation`, `PrintingDesk`, etc.). |

## How the brief's requirements are covered

* **Only the signed manifest goes on chain** and the index must confirm it
  matches the real timetable → `chain.ManifestChain` + `distribution.verify`
  (tests: `ChainTests`, `MappingAndSegmentTests`).
* **A segment can be shrunk to half / spliced after another** → rational
  `rate` in `CompositionEntry`/`Piece`; `test_segment_shrunk_to_half_...`.
* **Same timecode does not license moving promo subtitles onto the feature** →
  `assert_source_identity`, `test_promo_subtitles_are_not_moved_...`.
* **Partial mappings cannot be completed from two endpoints** → `Gap` + lookups
  that raise `LookupError`; `test_mapping_does_not_interpolate_...`.
* **Index output is evidenced frame segments + target version; translation
  houses request fragments** → `VerifiedSegment`, `SegmentRequest`,
  `Evidence` (source + first/last frame hashes + timetable fingerprint).
* **Desk independently holds scripts, received drafts, screening window, and
  prior deliveries; two-script packages are picked up under two separate
  authorizations** → `DeliveryDesk`, `test_two_scripts_taken_in_two_separate_authorized_movements`.
* **Ordinary order goes real material → delivery, not log-only** →
  `run_screening_order` writes real SRT files; `OrdinaryOrderTests`.
* **Old signed-off drafts stay queryable** → immutable `Receipt`s with
  delivery-time version fingerprint; `WithdrawalAndHistoryTests` and
  `OpeningNightRestoreTests`.
* **Restore original keeps only the withdrawn script; both remain translation
  drafts** → `DeliveryDesk.withdraw_script`; test asserts Latin becomes a draft
  while Cyrillic stays valid and old receipts survive.
* **Each original frame twice, first appearance, boundary check** →
  `test_each_original_frame_twice_and_boundary`.
* **Release kit: freeze positions, render offline, stale on source edit** →
  `kit.ReleaseKit`, `KitTests`.
* **Framework: wait for fixed version, schedule only requested languages,
  back-check authorized source** → `FrameworkSession`, `FrameworkTests`.

## Commemorative frame-strip route

The new printing subsystem answers the opening-film reprint question without
letting a repaired cut rewrite already collected paper:

* `cut-pre` is the actual old screening: `A[2,5)` (original frames 2, 3, 4)
  followed by `B[0,1)`.  Its old strip sequence is
  `A2@target0, A3@1, A4@2, B0@3`.
* Restoring `A5` creates `cut-open`: `A[2,6)` followed by `B[0,1)`.  The new
  sequence is `A2@0, A3@1, A4@2, A5@3, B0@4`.  The shared frames have identical
  source hashes, but the inserted shot changes the sequence signature and the
  visible ordinal/target position of B.
* `PrintEligibilityAuthority.issue_packet()` audits the screening session and
  immutable delivery receipts, reel/frame hashes, the legal modification record
  against its authorization window, and the active `RestHoldAuthorization`
  (休止授权).  A missing rest grant or an authorization outside its window blocks
  the packet.
* `PrintShop` uses the packet/plan together with the voucher's current
  `PaperFormat`, signed-copy account, one-box paper ledger and reprint contract.
  It renders real SVG strips plus JSON manifests, verifies their hashes, and
  deducts the actual feed millimetres and copy counts.
* A `FIXED_EXACT` order is bound to `version_id`, timetable fingerprint and
  `sequence_signature`.  Attaching the restored packet to its voucher raises
  `ContractViolation`; the old voucher keeps `PKT-PRE-OPEN`.
* A `LABELED_VARIANT` order may use the approved same-source re-cut only when the
  contract permits variants and the strip carries the required label.  Its print
  run is a separate order/voucher/artifact and never overwrites the old delivered
  files.

The executed chosen route is **reserve the precise old set early**.  With the
demo's one 1,600 mm box and 35 mm format (28 mm pitch, 10 mm margins):

| Movement | Strip cells | Copies | Paper | Ledger after movement |
| --- | ---: | ---: | ---: | --- |
| Reserve old fixed group | 4 | 4 | 528 mm reserved | used 0, reserved 528, available 1,072 |
| Commit old initial run + sign-off | 4 | 4 | 528 mm used | used 528, reserved 0 |
| Reserve new labeled group | 5 | 2 | 320 mm reserved | used 528, reserved 320, available 752 |
| Commit new initial run + sign-off | 5 | 2 | 320 mm used | used 848, available 752 |
| Old exact contract reprint | 4 | 2 | 264 mm used | used 1,112, available 488 |
| New labeled contract reprint | 5 | 1 | 160 mm used | used 1,272, available 328 |

Thus the early reservation occupies 528 mm as reserved stock before printing and
then becomes actual consumed paper.  The item that can print another authorized
image is the separate labeled-variant order/run (including its one-contract
reprint); it consumes its own new copies and paper but does not replace or mutate
the old fixed-exact finished strips.  The old order's own reprint contract can
only reproduce the same frozen `cut-pre` sequence.

The mutation test exercises the requested voucher sequence directly: first
changing only the screening packet/authorization changes the printed sequence and
artifact digest; then changing only the paper width from 35 mm to 50 mm changes
the real SVG viewBox/cell geometry and file bytes; amending the reprint quota
from 2 to 5 permits the later replenishment while the original signed order and
original contract quota remain queryable and unchanged.

Run the route and inspect artifacts:

```bash
python3 -m theater_subtitles.commemorative_demo /tmp/theater-commemorative-route
find /tmp/theater-commemorative-route -name '*.svg' | sort
```

Tests:

```bash
python3 -m unittest tests.test_commemorative_print -v
```

## Design notes

* **Frame ranges are half-open** (`[start, end)`), so lengths and hand-off
  boundaries are unambiguous. The brief's "frames 2–5" is modeled as
  `FrameRange(2, 6)` where needed; tests state which convention they use.
* **The chain and the index are separate.** A signature proves *who claimed*
  a timeline; only the index proves the claim matches the real reels.
* **Failures are explicit.** No interpolation, no timecode-based cue reuse, no
  silent repair of a mismatched manifest — mismatches raise or are reported.
* **Receipts are immutable and version-bound.** Re-cutting the film produces
  new receipts; old receipts keep pointing at the version they were delivered
  against.
* Signatures are HMAC-SHA256 with a local keyring to model a private,
  single-venue chain; production would use public-key signatures.
