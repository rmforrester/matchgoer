# Matchgoer product capability baseline

Existing functionality is part of the product contract. **Absence from a task specification is never permission to remove it.**

## Future Codex contract

1. Load the capability baseline.
2. Identify all capabilities touching that surface.
3. State the intended delta.
4. Preserve every capability not explicitly approved for removal/change.
5. Run applicable preservation tests.
6. Report any capability loss as HOLD.

Baseline changes require an explicit founder product decision, or evidence adding a newly discovered pre-existing capability. Removal authorization defaults to **NO**. A regression must never be normalized into the baseline. Root `AGENTS.md` installs this contract.

## Last known-good evidence and limits

Current public checks and retained deployed Build 20 source lead the evidence hierarchy. Delivered Build 19 (`9bfd2b43…`) supplies the pre-redesign source anchor. Founder-confirmed accepted Build 17 email/auth mechanics and previously working social auth supply physical/auth anchors. Build 19/20 upload receipts are **not** whole-build physical acceptance. Historical documents with pending retests remain pending. Build 21 is the comparison target, never the definition of the product.

“PROVEN LIVE” records identify deployed-source presence unless a cited live receipt proves exercised behavior; they do not assert new end-to-end acceptance. “PROVEN ACCEPTED” auth records retain founder-reported accepted mechanics; current presentation still requires Build 21 iPhone proof. Approved compact Account/guest conversion and dormant affiliate work remain implemented/pending acceptance. No deprecated capability is invented to explain a regression.

## Product inventory

### Discover

- **Guest football discovery**: Browse safely eligible stored fixtures without requiring signup.
- **Geographic fixture map**: Plot trusted ground positions; do not bypass venue holds.
- **Place autocomplete**: Choose a resolved place as search origin.
- **Find my location**: User-triggered location; denial preserves manual search.
- **Date selection**: Default next 14 days, custom dates and useful invalid-range errors.
- **Distance control**: Apply chosen radius to the selected origin.
- **Competition filters**: All competitions or explicitly selected leagues.
- **Search this area**: Use actual current map area; preserve map/list agreement.
- **Fixture cards and View match**: Open exact fixture with correct teams, competition, kickoff and ground.
- **Selected marker/card actions**: Selection and actions remain tied to the correct fixture.
- **Search and scroll restoration**: Retain applied search context when returning.
- **Discover shortlist**: See/remove saved plans without inferring attendance.

### Fixture

- **Fixture detail**: Trusted teams, kickoff, competition, canonical ground and status.
- **Score/result and highlights**: Show supplied scores and only reconciled canonical-team highlights.
- **Before-match places**: Show retained pre-match venues and precise destination links.
- **Official club/social links**: Open supplied official channels with safe external-link handling.
- **Match Board / replies / delete-own / reports**: Registered posting, replies and safety reporting; completed boards closed.
- **Open to meeting supporters / count**: Explicit opt-in and safe-meeting guidance; do not expose anonymous identities.

### Ground

- **Canonical ground detail**: Resolve the same venue identity/locality as linked fixture.
- **Ground matchdays**: Browse fixture inventory at the selected ground.
- **Ground photograph / fallback**: Existing photograph or honest fallback; no fabricated imagery.
- **Community Tips / contribute / helpful / report / block**: Approved tips, existing account gate, submission/moderation and safety actions.

### Fixture / Ground

- **Venue directions**: Target verified physical site; no town-centroid substitution.
- **KNOW/editorial guide**: Retain sourced club, supporter and matchday context where supplied.

### Matchdays

- **Interested / remove plan**: Interested means a plan, never attendance.
- **Going with atomic Interested**: Registered Going and Interested commit atomically; no partial plan.
- **My Matchdays / synchronization**: Show owner plans and refresh after account/state changes.
- **Went / Did you go / did not go**: Explicit attendance or remove plan; idempotent fixture-linked visit.
- **Device-only guest Interested/Going**: Temporary local plans; no anonymous persistent plan write.

### Grounds

- **Attended fixture history**: Remember actual attendance independently of review/tip.
- **My Grounds / legacy routes**: Grounds and legacy redirect preserve visited-ground destination.
- **Add a visited ground**: Search a canonical ground and record truthful manual history.
- **Historical Find Match**: Remembered date narrows trusted fixtures; manual fallback does not invent teams/score.
- **Repeat visits / date controls**: Add a distinct visit or edit an identified visit; preserve unrelated and unknown-date history.
- **Personal ground map**: Plot usable coordinates; disclose unplottable visits.
- **Football Passport / country collections**: Expand country and all-ground collections with existing ratings.
- **Football Footprint / season and lifetime**: Existing applicable-season league progress; undated/unclassified history remains Lifetime.
- **Ground ratings / recommendation / edit**: Optional atmosphere, pubs/food, travel, facilities and recommendation; never required for attendance.

### Authentication

- **Existing Apple authentication**: Reuse native Apple nonce/ID-token flow and cancellation.
- **Existing Google authentication**: Reuse enabled Google PKCE/native callback flow.
- **Email signup**: Existing signup and confirmation requirement; useful failure/recovery actions.
- **Email/password sign-in**: Existing password action and safe internal return.
- **Email verification / handoff / recovery**: Branded handoff, app opening, confirmed session and safe expired/used-link recovery.
- **Password reset / change**: Existing reset/recovery and authenticated password update.
- **Auth deep-link return**: Cold/warm pending return, safe paths, existing PKCE; reject invalid return.
- **Session / identity separation**: Restore bearer session; retain owner mapping and legacy handoff conflict protections; no silent merge.
- **Keep My Matchday**: Keep exploring or choose existing Apple/Google/email, retaining fixture intent.
- **Authenticated intent transfer**: Claim exact owner once; atomic Going; retain on failure; prevent cross-account replay.
- **Third-fixture signup nudge**: Third-distinct-fixture contextual offer with durable once-only suppression on the device; not a compulsory signup gate.

### Account

- **Sign out**: Existing logout clears correct session/UI; failed logout stays useful.
- **Compact Account overview**: Guest choices and authenticated focused destinations, not old long Account page.
- **Profile / email / display name**: Display email; validated name save/refresh; preserve current optional name.
- **Analytics settings**: Current consent state and existing grant/withdrawal controls.
- **Privacy / cookies**: Actual platform policy and privacy contacts remain reachable.
- **Personal data request**: Existing privacy email action; no invented automated export.
- **Help / support / feedback**: Existing guidance, contact and report pathways.
- **Blocked matchgoers / unblock**: Owner block list/unblock; hiding photos/authored tips is distinct from reporting.
- **Account deletion request/status**: Explicit request, status, Apple revocation and manual scope safeguards; not immediate unqualified deletion.
- **Account ready/conflict holding states**: Preserve success/holding behavior without identity merging.

### Photos

- **Attendance-linked photo upload**: Existing preview, attendance context and moderation-before-publication.
- **Your Photos / owner submission history**: Owner-only pending/approved/rejected/removed status; not admin moderation.
- **From the Terraces / photo viewer**: Approved grouped gallery and accessible retained viewer navigation.
- **Fixture/ground photo galleries**: Approved photos remain associated with exact ground/matchday.
- **Personal attended-match photo collection**: Approved photos from Went fixtures; manual visits remain in My Grounds.
- **Photo reporting / block author**: Registered report/block through protected existing endpoints.
- **Own-photo deletion**: Existing owner-only deletion safeguards and status feedback.

### Admin

- **Dedicated Photo Moderation pending queue/count**: Separate protected pending-only admin queue, count and link to other tools.
- **Approve & Share photo**: Confirmed approval publishes and removes acted item from pending.
- **Reject photo / reason**: Reason required; confirmed rejection removes pending item and updates count.
- **Approved/rejected/reported photo tools**: Retain full state tabs, report resolution, approved-photo removal and guarded actions.
- **Moderation attention indicator**: Existing web dot includes pending photos, reports and tips; refresh after action/focus.
- **Tip Reviews / approve/reject**: Protected state tabs, pending count and confirmed moderation decisions.
- **Account deletion request inspection**: Protected status/manual-scope queue; this UI does not execute account deletion.

### Navigation

- **Web navigation / Account menu / legacy routes**: Discover, Matchdays, Grounds, Account and safe existing redirects remain.
- **Native bottom navigation / keyboard / safe-area**: Real guest Account destination; preserve tab visuals, keyboard handling and safe-area layout.

### Native iOS

- **Native Core Location / Matchgoer identity**: Standard app permission; allow/deny/retry without duplicate WebView prompt; manual search survives.
- **Native Apple bridge**: Existing native Apple implementation and secure exchange.
- **Native Google bridge**: Existing browser/PKCE callback and safe cancellation.
- **Native cold/warm auth return**: Pending return and authReturn event dispatch remain wired.
- **Native analytics bridge**: Consent-controlled native transport; no browser tag injection.

### Analytics / Privacy

- **Analytics consent / withdrawal / persistence**: No transport before opt-in; withdraw and persist correct choice.
- **Private-route / sensitive payload exclusion**: Existing strict allowlist excludes private content, tokens, email and exact locations.

### Ticketing

- **Official ticket CTA / honest guidance**: Trusted official source, matchday/time visibility and honest guidance.
- **Ticket-source architecture / dormant affiliate**: Preserve official source model; Ticombo disabled/invisible and Partnerize absent.

## Auth entry-point contract

| Native entry | Apple | Google | Email |
|---|---|---|---|
| Account create | Existing | Existing enabled provider | Existing |
| Account sign-in | Existing | Existing enabled provider | Existing |
| Interested conversion | Existing | Existing enabled provider | Existing |
| Going conversion | Existing | Existing enabled provider | Existing |
| Third-fixture nudge | Existing | Existing enabled provider | Existing |
| Verification re-authentication | Existing | Existing enabled provider | Existing |

Apple retains its native-only availability guard; do not require unsupported web Apple. Existing Google enablement and email actions remain unchanged. These are existing authentication capabilities, not new Build 21 auth.

## Photos are separate capabilities

Your Photos is private owner submission history. Admin Photo Moderation is a separate server-protected pending queue with count, Approve & Share, reasoned rejection and actioned-item removal. Other submission tools retains approved/rejected/reported photos, removal/report resolution, Tip Reviews and account-deletion request inspection.

The existing web Account attention dot includes photos, reports and tips and refreshes after actions/focus. Native retains the existing Account pending count. No pre-existing native tab dot or moderation push/email notification was established. Do not conflate these platform surfaces.

## Rediscovered capabilities

- Historical Find Match and manual/date-unknown history; repeat visits and date controls.
- Football Passport country collections, Lifetime/This Season Football Footprint and unplottable-ground disclosure.
- Optional ground ratings, recommendation and Community Tips helpful/report/block actions.
- From the Terraces grouped viewer and personal attended-match photos.
- Full photo state/report resolution/removal tools behind Other submission tools.
- Tip Reviews with protected approve/reject/status tabs.
- Protected account-deletion request inspection queue (not an automatic deletion tool).
- Web Match Board/replies/delete-own/reporting and meeting opt-in; explicitly excluded on native.
- Legacy routes, explicit account conflict/ready states and support/unblock controls.

## Build 21 comparison

84 capability records: {"PRESERVED": 64, "INTENTIONALLY CHANGED — FOUNDER APPROVED": 7, "MOVED BUT PRESERVED": 13}.

Missing/regressions: **0** by retained-source, route and authorization-continuity audit. Unverified source comparisons: **0**. This does **not** mean 84 physically accepted journeys: current physical Build 21 acceptance remains pending. Weak behavioral coverage is flagged per record.

## Build 21 changes only

**NEW**: No new authentication capability.

**CHANGED**: Native guest Account opens approved Account picker instead of bypassing it.; Existing social auth components precede email in both shared forms.

**MOVED_REEXPOSED**: Existing Apple/Google presentation, not new providers.

**UNCHANGED_REUSED**: Auth providers/nonce/PKCE/callbacks/session/identity; backend; moderation; guest transfer; analytics; location; ticketing; navigation styling.

**INHERITED_BUILD20_PENDING_PHYSICAL**: Compact Account; Device-only Interested/Going; Keep My Matchday; Authenticated intent transfer; Re-exposed admin moderation

**DEFERRED**: Strict backend cutover; App Store submission; Branded auth domain; Ticombo activation

## Regression contract and gaps

Run `python scripts/test_product_capability_baseline.py` plus existing tests applicable to the changed surface. The small contract protects native Account routing, provider entry presence, owner/admin separation, full moderation tools, platform exclusions and explicit baseline change control. Static checks do not prove provider success, authorization security, map interaction or physical appearance.

Existing validation remains 575 required tests, 42 browser scenarios and unsigned archive CI 46947700282. Do not repeat it for documentation. One additional legacy packaging assertion expects an older analytics schema; unchanged and already documented.

Priority gaps: actual native navigation/auth after keyboard changes; conditional moderator routes for each role; full report/tip/deletion-inspection tools; historical visit/review/tip browser journeys; web-only social controls; physical provider/verification/session behavior. Use focused existing harnesses, not a new framework.

## Physical Build 21 acceptance

- Fresh app > Account > Sign in/create: all applicable providers visible and wired, including keyboard/scroll.
- Interested/Going > Keep My Matchday > existing auth > same fixture: correct owner, exactly-once intent and relaunch persistence.
- Third-fixture nudge, Keep exploring, cancellation and verification reauth.
- Real email verification/deep link and persisted authenticated session.
- Account destinations: Profile/name/password, analytics, Your Photos, support/blocks/privacy/data/deletion/sign out (avoid destructive testing solely for acceptance).
- Admin queue/count/approve/reject/removal; Other submission tools still reachable. Web notification dot is a separate platform check.
- Discover filters/map/manual and native location allow/deny; fixture/ground/directions; Matchdays/Went and Grounds.

## Experiments, deferred work and platform exclusions

- **/auth-test**: Diagnostic route, not supporter navigation; not established product requirement.
- **/account/onboarding**: Historical compatibility route; preserve actual profile behavior, not resurrection of abandoned onboarding.
- **Native Match Board / meeting opt-in**: Existing explicit native exclusion; web capability remains protected.
- **Automatic account merging**: Not implemented/approved; existing identity-conflict protection is the contract.
- **Ticombo / auth.matchgoer.com**: Dormant/deferred, not active product capability.
- **Automated personal data export / native moderation push or email**: Only existing contact action and in-product attention controls established.

## Release gate

GO for **separately authorized internal Build 21 delivery**: no established capability is unexpectedly missing. This audit authorizes no deployment or upload. Physical acceptance, strict backend cutover and App Store submission remain separate gates.

Complete records: [machine-readable baseline](matchgoer-product-capabilities.json). Each includes roles, entry points, dependencies, authorization, persistence, platform differences, expected behavior, evidence hashes and regression references.

## Build 21 physical-acceptance clarification

Founder confirms Account/Profile and auth choices are presented, and the Interested/Going prompt appears. The approved local delta removes only redundant signed-out Account links and reuses existing auth directly in the nudge. Retained Build 19 code proves the nudge has persistent localStorage once-only suppression, not once per session. Preserve previously consumed/dismissed state; do not increase frequency to make a test prompt appear. New local corrections still require physical acceptance.


## Founder-approved Build 23 guest Matchdays extension

Guests can view and manage their device-only Going/Interested fixtures in Matchdays before the account section. The contextual popup presents the existing providers directly. Explicit authentication imports eligible multiple-device intentions with an owner-pinned, create-only guard; existing registered choices win and conflicting or failed device intent remains recoverable. No attendance, contribution or cross-device account boundary is relaxed. The 84-capability inventory and every removal prohibition remain intact. Local validation is retained in reports/guest-matchdays-build23-20261203; physical Build 23 acceptance remains pending. Founder delivery authorization: 2026-12-03.


## Build 23 founder acceptance / Build 24 presentation correction

Founder confirms all tested Build 23 functionality passed physical acceptance. Build 24 only aligns guest Matchdays intention/remove controls with the existing authenticated button presentation; persistence, transfer, conflict, auth and registered Matchdays behavior remain unchanged. The 84-capability contract is preserved. Build 24 visual acceptance is pending.
