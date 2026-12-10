# Minimal workspace UI

The workspace uses NASJ forest green and warm ivory semantic tokens, a desktop sidebar and a mobile navigation drawer. Work links follow the signed-in user's buyer, artisan and operator capabilities; administration appears only for administrators. API authorization remains authoritative.

Buyer requests, artisan production and operator review retain their existing commands. Request creation, planning assumptions, simulated payment records and notifications use expandable sections. Counts describe records returned in the current workspace, rather than organization-wide totals. The catalog keeps example and lead-time disclosures and the existing RFQ prefill flow.

Account settings use a responsive grid: three columns on wide screens, two on medium screens, and one on mobile. Personal details, email change, password, sessions, MFA, communication language and email notifications retain independent forms. Deactivation has a separate danger section and retains responsibility checks. Existing authentication, CSRF handling, validation and session behavior remain in place. Demo payments and example catalog content remain explicitly labelled.

## Authentication and onboarding reference mapping

The five supplied references are 1672 × 941 pixels. They specify layout; full screenshots are never served as interface backgrounds.

| Reference | Existing route / state | Implementation |
|---|---|---|
| NASJ Tunisian Craftsmanship Login.png | `/auth/login` | `auth-layout.tsx`, `auth-form.tsx`, `auth.module.css` |
| NASJ Reset Password Craft Portal.png | `/auth/forgot-password` | Shared auth layout, email-only recovery matching the actual API |
| NASJ Artisan Onboarding Welcome.png | `/welcome`, no organization | `market/welcome.tsx`, `onboarding-stepper.tsx`, `onboarding.module.css` |
| ChatGPT Image Dec 10, 2026, 03_29_02 PM.png | `/welcome`, company registration dialog | Shared `ApplicationFields`, existing POST and dropped-response recovery |
| ChatGPT Image Dec 10, 2026, 03_29_32 PM.png | `/welcome`, association registration dialog | Same fields/layout with association reference, icon and imagery |

Registration, recovery confirmation, set-password, email verification pending/success/error, document upload/review states, and `/settings/profile` extend this system. No separate profile or email reference was supplied. `mail/action-email.ts` provides the shared transactional email layout; `MailService` retains the plain-text alternative and configured sender. Reset, verification, email-change and invitation messages keep their existing expiry copy and destination contracts. The reset URL excludes an erroneous explanatory newline that previously followed its token.

The header stepper represents role selection, organization details and verification. The dialog explicitly says drafts save when **Save and continue** is submitted; there is no autosave claim or placeholder draft button. Region remains a free-text field, preserving the existing validation and accepted values. Recovery accepts email only; phone authentication is not supported. MFA remains required wherever enforced by the API.

## Identity assets and visual limits

Existing NASJ bilingual logos, `nasj-weave.png`, the Nasouj wave pose, `brand/artisan-weaving.jpg`, and `landing/embroidery.jpg` are reused. Next Image supplies responsive image sizes and optimized formats. No new brand identity or generated photography is introduced.

The exact courtyard portraits, association portrait, architectural illustration and corner embroidery from the references are unavailable as separate assets. Existing craft photography and the NASJ mark replace them. Consequently photographic composition differs substantially from the references; pixel-perfect fidelity is not claimed. The help widget retains its working Nasouj behavior rather than adding a decorative help action. Email clients can suppress external brand images; live text, CTA and fallback URL remain usable.

English, French and formal Arabic use the existing translation tables; new identity copy is in `i18n/tables/identity.ts`. Dialogs retain Radix focus trapping and restore focus to the selected organization card. Responsive layouts hide optional decoration and keep dialogs scrollable. Password controls retain explicit labels, visibility state and field-specific error associations.

## Components and styling

Components in `apps/web/src/components/ui` are adapted from the official [shadcn/ui new-york-v4 registry](https://ui.shadcn.com/r/styles/new-york-v4/button.json). The upstream [MIT license](../../apps/web/src/components/ui/LICENSE) is included. Local changes give buttons an explicit keyboard outline, improve tab-label contrast and enlarge the sheet close control.

`apps/web/components.json` records the registry configuration. Tailwind CSS v4 runs through PostCSS; CSS variables in `apps/web/src/app/globals.css` define colors, spacing and radii. The stylesheet also maintains shared styles for existing organization, artisan and authentication screens. Dependencies are pinned in the workspace lockfile. Add components under `src/components/ui`, preserve the license and check keyboard behavior and contrast when adapting their styles.

## Verification

Run `pnpm lint`, `pnpm typecheck`, `pnpm test`, `pnpm test:integration`, `pnpm test:e2e`, `pnpm audit --audit-level=high` and `pnpm build` from the website repository.

Browser tests use disposable PostgreSQL data and synthetic identities. `tests/e2e/workspace-ui.spec.ts` checks capability-based navigation, active links, the request composer, keyboard account tabs and the mobile drawer's focus, Escape and navigation behavior at 360px. It also checks page overflow and runs axe on the full desktop workspace, mobile account, open drawer and mobile catalog. Existing catalog and commerce tests cover the buyer-to-artisan-to-operator journey with QA, shipment, simulated payment and reports.

Screenshots are written to ignored `.local/ui-*.png`, `.local/catalog-*.png` and `.local/commerce-*-operator.png`; structured browser results are in `.local/e2e-report.json`. CI collects these as short-lived verification artifacts. No real user credentials are included.

See [the latest local verification results](../09-verification-and-quality/ui-verification.md) for counts and scope.

For the December identity refresh, `tests/e2e/identity-design.spec.ts` captures authentication,
company/association dialogs, verification review states, settings and email layouts at the
reference size and requested responsive widths. It checks overflow, Radix keyboard focus,
French/Arabic rendering and axe WCAG-tagged rules with disposable accounts. Captures are in
`output/playwright/nasj-redesign/`; the gallery is `index.html`. These are review captures, not
asserted pixel-diff baselines. See [the identity verification record](../engineering/evidence/nasj-identity-redesign/verification-2026-12-10.md)
for current results and limitations; the October report above remains historical.
