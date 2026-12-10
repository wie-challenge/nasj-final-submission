# NASJ Wellness — Phase 4D Closure & Phase 5A Personal Wellness Summary Architecture

## 1. Phase 4D Research Closure & Phase 4C Audit

- **Selected Statistical Baseline**: `mad_w120_mean` (`threshold = 15.0`, `models/artifacts/wellness/anomaly/statistical/v0.1.0/`) — retained strictly for offline research.
- **NVIDIA Kumo-Anomaly**: Archived as a comparative retrospective experiment (`models/artifacts/wellness/anomaly/kumo/v0.1.0/`); excluded from production and Nasouj's dependency graph.
- **Operational Status**: Neither detector is qualified for operational anomaly detection or wearer-facing alerts.
- **Supplemental Audit**: `models/artifacts/wellness/anomaly/comparison/v0.1.0_supplemental_audit.json` documents exact eligible vs scored counts (`1,980` causal vs `2,160` retrospective due to `15 s` warm-up), the `300 s` calibration vs `180 s` evaluation length difference, exact artifact-type flag counts (`mad_thr15`: `67` flagged across `1,890` scored artifact/missing points), full-split MAD budget exceedance (`80.27`/h > `60`/h), and workload-normalized compute costs (`48.7 µs/obs` MAD vs `0.320 s/obs` Kumo).
- **Checkpoint Security**: `research/kumo/runner/kumo_worker.py` enforces `weights_only=True` on `torch.load` at runtime without altering the pinned upstream SDK commit or `final_model.pth`.

## 2. Repository Wellness Inventory

| Component | Location | Status |
|---|---|---|
| Deterministic Reminder Simulator & Weekly Summary | `iot/simulator/src/simulator.ts` | Implemented (`SIMULATED` provenance, `Africa/Tunis` Monday boundary, 12 tests) |
| Portable C++17 FP32 TinyML Inference | `iot/embedded/` | Host-compiled & parity-verified (`1.84e-6` max prob diff); ESP32-S3 hardware pending |
| Commercial Privacy Boundary | `website/apps/api/src/modules/governance/retention.ts` | Implemented (`404`/`400` on wearable fields in commercial APIs) |
| Personal Wellness Event & Summary Engine | `ai-backend/src/nasj_ai/wellness/summaries/` | Implemented in Phase 5A (pure Python, zero ML/LLM/DB deps) |
| Private Wearer Dashboard (`/wellness`) | `website/apps/web/` | Pending (Phase 5B — contract defined below) |

## 3. Event Contract, Offline Sync & Summary Semantics

- **Events** (`WellnessEvent` v1.0.0): `reminder_issued`, `reminder_acknowledged`, `reminder_snoozed`, `reminder_dismissed`, `confirmed_rest`, `sensor_availability`, `activity_estimate` (disabled for `physical` provenance), `device_sync`.
- **Offline Sync**: `deduplicate_events` is idempotent on identical `event_id` payloads (ignoring `received_at` differences) and quarantines conflicting payloads with the same `event_id` without silent overwrite. Late-arriving events trigger deterministic re-aggregation of the affected `Africa/Tunis` `[00:00, +1d)` half-open day bucket.
- **Summaries**: `DailyWellnessSummary` and `WeeklyWellnessSummary` never infer rest from acknowledgment, snooze, stationary classification, or disconnection, never convert missing coverage to `0.0`, and distinguish `no_reminders` from `insufficient_data`.

## 4. Privacy, Frontend Contract & Reminder Integration

- **Access Control**: `authorize_wearer_summary_access` enforces `actor_id == wearer_ref`, `actor_role == "wearer"`, `explicit_wearer_consent == True`, and blocks all commercial roles. Retention period for persisted physical summaries remains an open governance decision (not invented here; simulator keeps 8 local weeks).
- **Frontend Contract (Phase 5B)**: Private wearer-only routes returning `DailyWellnessSummary` and `WeeklyWellnessSummary` JSON with explicit `data_completeness` (`complete`, `partial`, `insufficient_data`, `no_reminders`) and i18n keys (`wellness.summary.daily`, `wellness.summary.weekly`, `wellness.status.insufficient_data`, `wellness.status.offline`) for FR/AR/EN; zero anomaly scores exposed.
- **Reminder State Machine (W02 Integration)**: A single `stationary_proxy` prediction must not reset the timer (requires sustained consecutive low-motion confirmation matching `restResetMs = 60_000`); `other`, `unknown`, and invalid sensor data must not prove rest; deterministic `combined_005g_gyro10` fallback and local disconnected operation remain mandatory.
