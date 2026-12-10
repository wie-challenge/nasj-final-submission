# NASJ identity redesign verification — 2026-12-10

Local Windows verification with Node 24.18.0, pnpm 11.3.0, Docker Desktop and Chromium.
This record describes the working-tree change, not a deployment or hosted CI result.

## Scope and reference comparison

All five supplied PNG references were inspected and their PNG dimensions read: **1672 × 941**.
The route/component mapping and asset decisions are maintained in
[workspace UI](../../../01-product/workspace-ui.md).

Authentication, registration, recovery confirmation, new-password and email verification states;
company/association onboarding dialogs; document upload, pending/rejected/approved applications;
and profile/security/preferences use the shared NASJ design system. Transactional reset,
verification, email-change and invitation emails share an inline-styled presentation-table
template, branded images, a live-text CTA and fallback URL. Plain-text alternatives remain.

Screenshots were captured at widths **1920, 1672, 1440, 1280, 1024, 768, 390 and 320** with a
941px viewport height. Full-page captures can be taller. Email captures additionally include
600px. French/Arabic welcome/dialog captures cover desktop and 320px; French/Arabic auth and
profile captures cover 320px. Tests assert no horizontal document overflow.

The [local screenshot gallery](../../../../output/playwright/nasj-redesign/index.html) and
manifest contain **153 PNGs**. Representative files:

- `output/playwright/nasj-redesign/login-1672.png`
- `output/playwright/nasj-redesign/forgot-password-1672.png`
- `output/playwright/nasj-redesign/welcome-1672.png`
- `output/playwright/nasj-redesign/company-dialog-1672.png`
- `output/playwright/nasj-redesign/association-dialog-1672.png`
- `output/playwright/nasj-redesign/company-dialog-ar-320.png`
- `output/playwright/nasj-redesign/profile-1672.png`
- `output/playwright/nasj-redesign/requested-changes-390.png`
- `output/playwright/nasj-redesign/password-reset-email-390.png`

Visual review compared the auth and onboarding captures with the supplied references and
inspected settings, mobile, Arabic, email and review-state captures. Corrections addressed logo
scale, card position/height, field spacing, duplicate required markers, dialog centering in RTL,
focus restoration, the settings organization summary and approved applicants' mobile navigation.
The login card measured approximately **x=1065, y=120, width=540, height=645** at the reference
viewport. The company dialog is approximately **1190 × 690**, positioned near **x=241, y=151**.
These are manually reviewed captures, not automated pixel-diff baselines.

## Executed checks

| Check | Result and practical limit |
|---|---|
| `pnpm typecheck` | VERIFIED: contracts, API, API tests and web completed with exit 0. |
| `pnpm lint` | VERIFIED: exit 0; 31 warnings, no errors. CSS Modules parsing is explicitly enabled. The lint script now accepts the scripts directory on Windows. |
| `pnpm --filter @nasj/web test` | VERIFIED: 61 passed, zero failures. Translation coverage, collisions and placeholders checked. |
| New `action-email.test.ts` | VERIFIED within API unit run: escaping, intact action URL, absolute assets, alt text and expiry copy. |
| `pnpm test` | PARTIAL: contracts 8 passed; API 318 passed, 3 failed, 1 skipped. The root command stops before web tests, which were run separately. |
| `pnpm test:integration` | PARTIAL: startup/migrations/readiness and initial wellness checks passed, then the unrelated disposable Nginx host-networking probe failed on Docker Desktop. No full integration pass. |
| Focused disposable PostgreSQL/SMTP identity scenarios | VERIFIED: 21 scenarios passed via `.local/redesign-focus.ts`, reusing the repository's organization, governance, lifecycle and MFA scenario functions. |
| Selected Playwright suite | VERIFIED: 19/19 passed across `foundation`, `identity-design`, `identity`, `organization-registration` and `workspace-ui`. |
| Final expanded visual suite | VERIFIED: 5/5 in `identity-design.spec.ts`, including real association PDF upload, pending review, rejection, resubmission and approval. |
| Final approved-navigation regression | VERIFIED: 1/1 targeted association verification test passed after narrowing the mobile menu rule. This run also built the final Next.js UI in production mode. |
| `pnpm build` | VERIFIED: contracts, API and Next.js production build passed. The final two navigation selectors were subsequently covered by the targeted production E2E build above. |
| `git diff --check` | VERIFIED: no whitespace errors. |

The three API unit failures are existing POSIX ownership/mode checks in
`backup-logging.test.ts` (two) and `local-operations.test.ts` (one); Windows cannot satisfy the
private-file assertions used by those tests. One AI worker contract test skipped because the
adjacent worker checkout is absent. Neither file-permission safeguards nor test expectations
were weakened. The initial Windows `spawn pnpm ENOENT` was worked around for test execution by
adding the installed pnpm.exe directory to PATH; this is not a production configuration change.

Browser assertions cover registration/login, recovery and token-fragment cleanup, email
verification without a contradictory resend after success, profile/password updates, session
revocation, disabled/no-JavaScript forms, dropped draft responses, document review, scoped
invitations, MFA enrollment/recovery, and mobile drawer behavior. The focused API run additionally
covers verified email change, preferences, privacy, last-manager deactivation protection and
audited deactivation after responsibility reassignment.

Axe checks using WCAG A/AA tags reported zero violations at the tested checkpoints. Keyboard
checks cover dialog Tab trapping, Escape, return focus, password controls and the mobile drawer.
This is not a full WCAG 2.2 AA conformance assessment; manual screen-reader and full text-spacing
testing were not performed.

## Local performance diagnostic

`output/playwright/nasj-redesign/local-performance.json` records unthrottled local Chromium:

| Login viewport width | LCP | CLS | Longest observed interaction event |
|---|---|---|---|
| 1672 | 216ms | 0 | 16ms |
| 390 | 196ms | 0 | 16ms |

These are laboratory observations from two loads, not field Core Web Vitals or an INP
qualification. Production network/device measurements remain UNVERIFIED.

## Remaining discrepancies and decisions

- Exact courtyard portraits, association portrait, architecture and corner embroidery are
  unavailable as production assets. Existing NASJ craft photos, mark, border and mascot are
  reused. Photography therefore differs substantially; pixel-perfect compliance is not claimed.
- No separate profile or email mockup was supplied. Those layouts extend the attached visual
  system and need design-owner review if additional references exist.
- Recovery remains email-only; region remains free text. No unsupported phone login or region
  list was introduced. Drafts save on explicit submission; there is no autosave claim.
- Actual Gmail, Outlook and Apple Mail rendering was not tested. HTML uses presentation tables,
  inline styles and an Outlook container fallback; plain text and a fallback URL remain usable
  when images are suppressed. Existing email language, variables, URLs and expiry copy remain.
- No database schema, applied migration, permission, MFA enforcement, CSRF rule or payment
  provenance constraint changed. No deployment, commit, or real account operation was performed.

## Modified files

Implementation and verification files are grouped by purpose:

| Purpose | Files |
|---|---|
| Tokens and tooling | `apps/web/src/app/globals.css`, `biome.json`, `package.json` |
| Auth layout/forms | `apps/web/src/app/auth/[mode]/page.tsx`, `apps/web/src/components/auth-layout.tsx`, `auth.module.css`, `auth-form.tsx`, `field.tsx` |
| Onboarding | `apps/web/src/components/app-shell.tsx`, `onboarding-stepper.tsx`, `onboarding.module.css`, `market/welcome.tsx` |
| Shared forms/dialog | `apps/web/src/components/workspace-ui.tsx`, `ui/modal.tsx`, `ui/modal.module.css` |
| Account settings | `apps/web/src/components/profile.tsx`, `account.module.css`, `mfa-settings.tsx`, `governance.tsx` |
| Translations | `apps/web/src/i18n/tables/identity.ts`, `apps/web/src/i18n/tables/index.ts` |
| Emails | `apps/api/src/modules/mail/action-email.ts`, `mail.service.ts`, `apps/api/src/modules/auth/auth.service.ts` |
| Tests | `apps/api/test/unit/action-email.test.ts`, `tests/e2e/identity-design.spec.ts` |
| Documentation | `docs/01-product/workspace-ui.md`, `docs/00-project/current-status.md`, this record |

Existing source assets were reused without modifying the reference screenshots. Generated
captures, gallery, manifests, raw logs and the focused execution wrapper remain outside tracked
product code under `output/` and `.local/`.
