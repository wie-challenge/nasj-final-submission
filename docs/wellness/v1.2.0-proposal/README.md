# Optional motion-feature observations — proposal only

This is a proposed additive `1.2.0` schema artifact, not a released or accepted contract. Released contract `1.1.0` remains immutable. No consumer is changed and no physical data collection is enabled.

The authenticated ingestion identity supplies the device identity; clients must not choose another user's/device's identity in the payload. The schema carries interval, feature-schema version, compact feature values, signal quality, coverage, firmware version, and provenance. Do not send raw IMU samples or fabricated EDA/PPG values.

Any future implementation must be disabled unless both a server capability flag and explicit wearer consent/retention authorization are enabled. It must reject features that fail the schema and quality policy. Bandwidth/storage/battery/privacy review and governance approval are prerequisites. Existing wellness contract consumers remain on their current version.
