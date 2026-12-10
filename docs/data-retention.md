# Foundation data purpose, retention and privacy operations

> Context: run website commands from the `website/` folder. Code paths and `.local/` below refer to that folder.

This is the implemented technical inventory and proposed operational schedule, not a statement of legal retention requirements. The pilot operator must approve the retention periods, named owners, hosting arrangements and applicable exceptions before collecting real pilot data. No commercial ledger or contractual records are implemented here.

| Data | Purpose | Access | Proposed retention / deletion behavior |
|---|---|---|---|
| User / credential account | Authentication and contact identity | Subject; platform account administrators receive safe account fields only | Deactivation retains identity; deletion requires reviewed privacy request and reference inventory. Never expose credential hashes. |
| Sessions | Access and revocation | Owner; trusted operator | Seven-day fixed expiry; revoke immediately for relevant lifecycle changes. Purge expired sessions in a separately reviewed maintenance task. |
| Verification and reset records | Prove email/recovery authority | Authentication provider only | Verification24h; recovery1h; remove expired records through bounded maintenance. |
| MFA secrets / recovery codes | Second-factor proof | Better Auth only; enrollment secrets returned only to owner once in memory | Encrypted by provider; remove through provider disable flow where permitted. Never include in export/audit. |
| Organizations and memberships | Approved business representation | Active scoped members; platform organization reviewers | Keep lifecycle history while operationally required; remove/anonymize through reviewed process when no preserved references remain. |
| Invitations | Email-bound enrollment | Organization managers; recipient at acceptance | Seven-day token expiry; token hash only. Proposed purge of terminal/expired invitation personal fields after90days, subject to audit requirements. |
| Artisan profile and skills | Voluntary craft participation | Owner; explicitly authorized delegate, field restrictions applied | Optional fields can be corrected by owner; processing consent withdrawal pauses profile availability and revokes assistance. Deletion reviewed against obligations. |
| Capacity declarations | Independently declared effective capacity | Owner; authorized capacity delegate | Append history; proposed review after24months. Future accepted obligations must have a separate retained commitment model. |
| Association / delegation / consent | Document purpose, authority and withdrawal | Subject; scoped delegate/coordinator as allowed | Revocations take effect immediately. Preserve permission evidence only for the approved dispute/accountability period; proposed24months after relationship ends. |
| Support cases | Resolve account/organization assistance | Subject; explicit organization SUPPORT role; global ADMIN for unscoped account cases | Proposed12months after resolution; remove unnecessary free text after review. Attachments are not implemented. |
| Privacy requests | Track correction/export/deletion handling | Subject; global ADMIN reviewer | Proposed24months after resolution; resolution must list retained data and reasons. |
| Audit events | Investigate critical access changes | Scoped organization managers or platform governance administrators | Append-only database trigger prevents UPDATE/DELETE. Proposed24months; scheduled retention requires explicit schema-owner migration and access review. No automatic truncate/delete endpoint. |
| Notification preferences | Honor channel/category choices | Owner; notification sender for required fields only | Retain while account exists; optional notifications require opt-in. SMTP acceptance is recorded separately from actual delivery. |
| Rate buckets | Abuse control | Security runtime / trusted operator | Remove expired buckets through bounded maintenance; keys are HMACs, not raw client IPs. |
| Demo records | Synthetic review only | Separate demo deployment | Dedicated demo database and volume. No demo seed/reset command targets the primary database. |

## Privacy workflow

Users create EXPORT, CORRECTION or DELETION requests and view their own history. Self-service export is immediate, authenticated, audited and excludes credentials, sessions, invitation hashes and unrelated users. An administrator can assign themselves a request by moving it to IN_REVIEW, then record RESOLVED or REJECTED with notes. Deletion resolution additionally requires a recorded retention review.

Request resolution is a reviewer attestation. It does not execute an automatic database erasure job. The reviewer must inventory dependencies, correct/delete eligible information through approved operator procedures, document actions taken and explicitly state retained records and reasons before closing the request. The application never claims that deactivation erased data. Automated selective erasure, verified work-history portability and legal approval remain future work.

## Incident ownership and rollout gate

Before a real pilot, name a security operator, privacy-request reviewer and organization-support owner. Validate backups/restores, SMTP delivery/receipts, alerts, data processors and retention maintenance in the deployment environment. Preserve evidence safely and revoke sessions/memberships during incidents. Emergency suspension can strand a sole organization manager; use the audited trusted-operator recovery command in lifecycle-recovery.md, never grant web-admin access to unrelated organization resources.

Raw wearable readings, strain summaries, biometric data and health-derived eligibility never enter these models, audit snapshots or exports. Local wearable consent and storage remain outside the commerce platform.
