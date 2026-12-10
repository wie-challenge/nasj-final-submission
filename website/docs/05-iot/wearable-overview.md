# Wearable boundary

The website has no connection to a wearable device or to the IoT repository. It has no pairing or
telemetry route, and its builds and tests do not use IoT code.

## What the website shows

The artisane health page (`/wellness`) and the association's view (`/association/wellbeing`) show
readings the API makes itself in `apps/api/src/modules/market/wellbeing.service.ts`:

- Every row is stored with source `SIMULATED`.
- Readings are made only when `WELLBEING_DEMO_ENABLED=true`. This setting is off by default and is
  for demonstrations with fictional accounts. Switched off, no health state is shown.
- `pnpm wellbeing:set <email or name> <FINE|NOT_OK|DANGER>` changes the state being demonstrated.

## Privacy

An artisane sees her own readings. Her association sees only her state, and her location while a
danger alert is open. No wellbeing value is sent to commercial workflows or external AI models.

## What remains from the earlier integration

The unused `Wellness*` tables and the wellness contract files in `packages/contracts` stay in place.
Removing the tables needs a separate reviewed migration. Collecting real readings from a device
needs separate qualification, consent and approval.
