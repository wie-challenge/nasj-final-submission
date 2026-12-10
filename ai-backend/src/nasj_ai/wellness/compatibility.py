"""Model-to-sensor compatibility matrix (W7 section 22), checked in code.

Each model's input requirements and each device's verified capabilities are declared once here.
``check_compatibility`` returns every blocker, so a model can be enabled for a device only when the
list is empty. Unknown or unverified capabilities count as blockers (fail closed). Nothing here
fabricates a missing channel: a model that needs EDA is incompatible with a device without an
EDA sensor, whatever else matches.

Sources for the declarations (re-verify when they change):

* activity MLP: ``tinyml/features.py`` (FEATURE_SCHEMA_VERSION, 6-axis g/dps windows),
  ``configs/wellness/activity_mlp.yaml``; firmware ``iot/firmware`` (MPU6050, 20 Hz, 40/20).
* statistical anomaly: ``configs/wellness/anomaly_baseline.yaml`` (motion_energy + eda_us, 1 Hz).
* Kumo: ``configs/wellness/anomaly_kumo.yaml``, ``docs/wellness-anomaly-kumo.md``
  (retrospective batch, 300-row chunks, min segment 100, PyTorch CPU, isolated environment).
* ``motion_energy`` is defined in the PPG-DaLiA adapter as the 1 s RMS of (|acc| - 1 g) from a
  wrist accelerometer; it can be derived from an IMU but has not been validated on the MPU6050.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

ExecutionMode = Literal["causal_online", "retrospective_batch"]
Validation = Literal["validated", "derivable_unvalidated", "unavailable"]


@dataclass(frozen=True)
class ChannelRequirement:
    name: str
    unit: str
    sampling_hz: float


@dataclass(frozen=True)
class ModelInputRequirements:
    model_id: str
    status: str
    channels: tuple[ChannelRequirement, ...]
    window_seconds: float
    execution_mode: ExecutionMode
    missing_value_behaviour: str
    signal_quality_requirements: tuple[str, ...]
    preprocessing: str
    runtime_dependencies: tuple[str, ...]
    runtime_targets: tuple[str, ...]
    limitations: tuple[str, ...]


@dataclass(frozen=True)
class ChannelCapability:
    name: str
    unit: str
    sampling_hz: float
    validation: Validation
    note: str = ""


@dataclass(frozen=True)
class DeviceCapabilities:
    device_id: str
    hardware_verified: bool
    channels: tuple[ChannelCapability, ...]
    supports_runtimes: tuple[str, ...]
    note: str = ""


@dataclass(frozen=True)
class CompatibilityResult:
    model_id: str
    device_id: str
    blockers: tuple[str, ...] = field(default_factory=tuple)

    @property
    def compatible(self) -> bool:
        return not self.blockers


_IMU_6AXIS = (
    ChannelRequirement("accel_x", "g", 20.0),
    ChannelRequirement("accel_y", "g", 20.0),
    ChannelRequirement("accel_z", "g", 20.0),
    ChannelRequirement("gyro_x", "dps", 20.0),
    ChannelRequirement("gyro_y", "dps", 20.0),
    ChannelRequirement("gyro_z", "dps", 20.0),
)
_PHYSIO_1HZ = (
    ChannelRequirement("motion_energy", "g_rms", 1.0),
    ChannelRequirement("eda_us", "microsiemens", 1.0),
)

MODELS: dict[str, ModelInputRequirements] = {
    "activity-mlp-compact-l2-v1": ModelInputRequirements(
        model_id="activity-mlp-compact-l2-v1",
        status="development_only_unapproved",
        channels=_IMU_6AXIS,
        window_seconds=2.0,
        execution_mode="causal_online",
        missing_value_behaviour="non-finite or gapped windows are rejected (no imputation)",
        signal_quality_requirements=(
            "monotonic timestamps, max gap 250 ms",
            "finite values within configured sensor range",
        ),
        preprocessing="77 features, schema 1.0.0, frozen normalization from v0.2.0 bundle",
        runtime_dependencies=("python: numpy", "c++17: none", "esp32s3: ESP-IDF v5.3.2"),
        runtime_targets=("python", "portable_cpp", "esp32s3_firmware"),
        limitations=(
            "WISDM smartwatch ADL proxy labels; motion classes, not rest/fatigue/productivity",
            "not yet evaluated on MPU6050 data from the NASJ bracelet",
        ),
    ),
    "statistical-anomaly-v0.1.0": ModelInputRequirements(
        model_id="statistical-anomaly-v0.1.0",
        status="research_only_unapproved",
        channels=_PHYSIO_1HZ,
        window_seconds=120.0,
        execution_mode="causal_online",
        missing_value_behaviour="trailing window resets on gaps; scores unavailable on gaps",
        signal_quality_requirements=("flatline detection (15 s)", "min 15 history samples"),
        preprocessing="per-participant reference normalization (PPG-DaLiA v0.1.2)",
        runtime_dependencies=("python: numpy",),
        runtime_targets=("python",),
        limitations=("Phase 4C did not qualify it for operational alerts",),
    ),
    "kumo-anomaly-1.0.1": ModelInputRequirements(
        model_id="kumo-anomaly-1.0.1",
        status="research_only_unapproved",
        channels=_PHYSIO_1HZ,
        window_seconds=300.0,
        execution_mode="retrospective_batch",
        missing_value_behaviour=(
            "sequences split at invalid intervals; segments < 100 rows unscored"
        ),
        signal_quality_requirements=("assess_sequence_quality before scoring",),
        preprocessing="sequence-level scaling inside upstream SDK; nsample=5, seed=42",
        runtime_dependencies=("python 3.12 isolated env: torch 2.7.1 cpu, kumo-anomaly 1.0.1",),
        runtime_targets=("python_research",),
        limitations=(
            "retrospective: future samples change past scores; never a real-time alert",
            "Phase 4C did not qualify it for operational anomaly detection",
            "IMU-only use is unverified against the official model and needs a new protocol",
        ),
    ),
}

DEVICES: dict[str, DeviceCapabilities] = {
    "nasj-bracelet-phase6a": DeviceCapabilities(
        device_id="nasj-bracelet-phase6a",
        hardware_verified=False,
        channels=(
            *(
                ChannelCapability(c.name, c.unit, 20.0, "validated", "MPU6050 driver, unit tests")
                for c in _IMU_6AXIS
            ),
            ChannelCapability(
                "motion_energy",
                "g_rms",
                1.0,
                "derivable_unvalidated",
                "computable from MPU6050 accel; not validated against the E4-derived definition",
            ),
            ChannelCapability("eda_us", "microsiemens", 0.0, "unavailable", "no EDA/GSR sensor"),
        ),
        supports_runtimes=("esp32s3_firmware",),
        note="Firmware declares MPU6050 only; physical bring-up not yet recorded",
    ),
    "nasj-wearable-simulator": DeviceCapabilities(
        device_id="nasj-wearable-simulator",
        hardware_verified=False,
        channels=(),
        supports_runtimes=("python",),
        note="Emits canonical events only; never a source of physiological observations",
    ),
}


def check_compatibility(
    model: ModelInputRequirements,
    device: DeviceCapabilities,
    *,
    require_hardware_verified: bool = True,
    allow_unvalidated_derivations: bool = False,
) -> CompatibilityResult:
    """List every reason ``model`` must not run on data from ``device``."""
    blockers: list[str] = []
    if model.status != "approved":
        blockers.append(f"model status is {model.status}")
    if model.execution_mode == "retrospective_batch":
        blockers.append("retrospective model cannot produce real-time device alerts")
    if require_hardware_verified and not device.hardware_verified:
        blockers.append("device hardware has not been physically validated")
    available = {c.name: c for c in device.channels}
    for need in model.channels:
        have = available.get(need.name)
        if have is None or have.validation == "unavailable":
            blockers.append(f"channel {need.name} is not available on {device.device_id}")
            continue
        if have.validation == "derivable_unvalidated" and not allow_unvalidated_derivations:
            blockers.append(f"channel {need.name} is derivable but not validated")
        if have.unit != need.unit:
            blockers.append(f"channel {need.name} unit {have.unit} != required {need.unit}")
        if have.sampling_hz < need.sampling_hz:
            blockers.append(
                f"channel {need.name} at {have.sampling_hz} Hz < required {need.sampling_hz} Hz"
            )
    return CompatibilityResult(model.model_id, device.device_id, tuple(blockers))


def compatibility_matrix() -> list[CompatibilityResult]:
    return [check_compatibility(m, d) for m in MODELS.values() for d in DEVICES.values()]


def render_markdown() -> str:
    lines = ["| Model | Device | Compatible | Blockers |", "| --- | --- | --- | --- |"]
    for result in compatibility_matrix():
        blockers = "<br>".join(result.blockers) or "none"
        lines.append(
            f"| `{result.model_id}` | `{result.device_id}` | "
            f"{'yes' if result.compatible else 'no'} | {blockers} |"
        )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    print(render_markdown(), end="")


# Kumo's dataset and operational checks are deliberately separate from the
# model-to-device matrix above: a compatible tensor shape is not qualification.
Qualification = Literal["unqualified", "research_only", "qualified"]


@dataclass(frozen=True)
class KumoModelCapabilities:
    model_name: str
    numeric_channels_min: int
    numeric_channels_max: int | None
    required_channels: tuple[str, ...] = ()
    qualification_status: Qualification = "unqualified"


@dataclass(frozen=True)
class KumoInputConfiguration:
    feature_schema_version: str
    feature_channels: tuple[str, ...]
    units: tuple[str, ...]
    source_sensor_channels: tuple[str, ...]
    sampling_frequency_hz: float
    dataset_name: str
    qualification_status: Qualification = "research_only"


@dataclass(frozen=True)
class KumoDeviceCapabilities:
    device_name: str
    sensor_channels: tuple[str, ...]
    physically_validated: bool = False


@dataclass(frozen=True)
class KumoCompatibilityReport:
    architecture_compatible: bool
    input_configuration_compatible: bool
    device_compatible: bool
    dataset_compatible: bool
    operationally_qualified: bool
    reasons: tuple[str, ...]


KUMO_NUMERIC = KumoModelCapabilities(
    model_name="nvidia/Kumo-Anomaly",
    numeric_channels_min=1,
    numeric_channels_max=None,
    required_channels=(),
    qualification_status="research_only",
)


def assess_compatibility(
    model: KumoModelCapabilities,
    inputs: KumoInputConfiguration,
    device: KumoDeviceCapabilities,
    *,
    dataset_has_independent_anomaly_labels: bool,
    release_verified: bool = False,
    supported_feature_schemas: tuple[str, ...] | None = None,
    expected_units: tuple[str, ...] | None = None,
) -> KumoCompatibilityReport:
    """Assess Kumo input compatibility without treating it as qualification."""
    reasons: list[str] = []
    n_channels = len(inputs.feature_channels)
    architecture_ok = (
        n_channels >= model.numeric_channels_min
        and (model.numeric_channels_max is None or n_channels <= model.numeric_channels_max)
        and set(model.required_channels).issubset(inputs.feature_channels)
    )
    if not architecture_ok:
        reasons.append("feature channel count or required channels violate model capability")
    if len(inputs.units) != n_channels or any(not unit for unit in inputs.units):
        config_ok = False
        reasons.append("each feature channel must have an explicit unit")
    else:
        config_ok = inputs.sampling_frequency_hz > 0 and bool(inputs.feature_schema_version)
    if (
        supported_feature_schemas is not None
        and inputs.feature_schema_version not in supported_feature_schemas
    ):
        config_ok = False
        reasons.append("unsupported feature schema version")
    if expected_units is not None and inputs.units != expected_units:
        config_ok = False
        reasons.append("feature units do not match the declared schema")
    device_ok = set(inputs.source_sensor_channels).issubset(device.sensor_channels)
    if not device_ok:
        reasons.append("device does not provide every source sensor channel")
    dataset_ok = dataset_has_independent_anomaly_labels
    if not dataset_ok:
        reasons.append("dataset lacks independent anomaly ground truth")
    qualified = (
        architecture_ok
        and config_ok
        and device_ok
        and dataset_ok
        and device.physically_validated
        and model.qualification_status == "qualified"
        and inputs.qualification_status == "qualified"
        and release_verified
    )
    if not qualified:
        reasons.append("input compatibility does not establish operational qualification")
    return KumoCompatibilityReport(
        architecture_compatible=architecture_ok,
        input_configuration_compatible=config_ok,
        device_compatible=device_ok,
        dataset_compatible=dataset_ok,
        operationally_qualified=qualified,
        reasons=tuple(reasons),
    )
