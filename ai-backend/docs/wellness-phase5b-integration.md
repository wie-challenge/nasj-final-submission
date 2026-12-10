# NASJ Wellness — Phase 5B: Private Wellness Dashboard, API, and Integration

## 1. Architecture Summary

Phase 5B delivers the private wearer-only wellness experience inside the existing NASJ web platform (`website/`), keeping zero Python/PyTorch/MLflow/Kumo/LLM runtime dependencies in the web/API stack:

- **Shared Deterministic Contracts (`website/packages/contracts/src/wellness.ts`)**:
  - `WellnessEvent` (`1.0.0`), `DailyWellnessSummary`, `WeeklyWellnessSummary`, `WellnessDeviceStatus`, `WellnessSettings`, `WellnessConsentState`
  - `validateWellnessEvent`, `deduplicateWellnessEvents` (SHA-256 canonical digest + conflict quarantine)
  - `aggregateDailyWellnessSummary` (`Africa/Tunis` half-open `[00:00, +1d)` intervals, interval-overlap merging for `sensor_availability`, explicit `no_reminders` / `insufficient_data` / `partial` / `complete`, `confirmedRestCount` derived solely from explicit `confirmed_rest`)
  - `aggregateWeeklyWellnessSummary` and `buildSimulatedWellnessScenarios` (`SIMULATED` provenance)
- **Private NestJS API (`website/apps/api/src/modules/wellness/`)**:
  - `GET /api/v1/wellness/me/daily`
  - `GET /api/v1/wellness/me/weekly`
  - `GET /api/v1/wellness/me/device`
  - `GET /api/v1/wellness/me/settings`
  - `PATCH /api/v1/wellness/me/settings`
  - `POST /api/v1/wellness/me/telemetry` (explicitly blocked with `503 PHYSICAL_INGESTION_DISABLED`)
  - All `GET`/`PATCH`/`POST` responses carry `Cache-Control: private, no-store`, and wearer identity is derived strictly from `@CurrentUser() actor: Actor` via `authorizeWearerSelfAccess`.
- **Private Next.js Dashboard (`website/apps/web/`)**:
  - Route: `/wellness` (`apps/web/src/app/(protected)/wellness/page.tsx`, `force-dynamic`, session-gated via `getMe()`)
  - Localization: `fr` (LTR), `ar` (RTL), `en` (LTR) in `apps/web/src/components/wellness/wellness-i18n.ts`
  - UI: `apps/web/src/components/wellness/wellness-dashboard.tsx` displaying `SIMULATED` provenance banners, daily/7-day summaries, device status, demonstration reminder preferences (`syncedToPhysicalDevice: false`), and separate consent toggles.

## 2. Privacy, Governance, and Authorization Boundaries

- **Wearer-only access**: `authorizeWearerSelfAccess` rejects unauthenticated (`401`), `ADMIN` (`403`), and cross-wearer (`403`) requests.
- **Commercial isolation**: Existing commercial API schemas and routes remain untouched and continue to reject wearable/biometric fields.
- **No AI/medical/productivity scoring**: Anomaly scores, reconstruction errors, stress/fatigue scores, medical diagnoses, and gamification/leaderboards are absent from contracts, API responses, and UI copy.
- **Separate consents**: `summaryAccessAllowed`, `collectionEnabled`, `syncEnabled`, and `researchOptIn` are tracked independently.

## 3. Remaining Phase 6A Hardware & Governance Blockers

1. Physical ESP32-S3 wristband qualification and BLE/Wi-Fi pairing protocol.
2. Governance sign-off on wearable telemetry retention policy before enabling `POST /api/v1/wellness/me/telemetry` (currently `503 PHYSICAL_INGESTION_DISABLED`).
3. Device-side synchronization of `WellnessSettings` (`syncedToPhysicalDevice` remains `false`).
