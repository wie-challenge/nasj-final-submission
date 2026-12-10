"""Separate model, evaluated-input, and device compatibility semantics.

Compatibility is an input-shape/property check. It does not imply that a model,
device, dataset, or operational use has been qualified.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Qualification = Literal["unqualified", "research_only", "qualified"]


@dataclass(frozen=True)
class ModelCapabilities:
    model_name: str
    numeric_channels_min: int
    numeric_channels_max: int | None
    required_channels: tuple[str, ...] = ()
    qualification_status: Qualification = "unqualified"


@dataclass(frozen=True)
class InputConfiguration:
    feature_schema_version: str
    feature_channels: tuple[str, ...]
    units: tuple[str, ...]
    source_sensor_channels: tuple[str, ...]
    sampling_frequency_hz: float
    dataset_name: str
    qualification_status: Qualification = "research_only"


@dataclass(frozen=True)
class DeviceCapabilities:
    device_name: str
    sensor_channels: tuple[str, ...]
    physically_validated: bool = False


@dataclass(frozen=True)
class CompatibilityReport:
    architecture_compatible: bool
    input_configuration_compatible: bool
    device_compatible: bool
    dataset_compatible: bool
    operationally_qualified: bool
    reasons: tuple[str, ...]


KUMO_NUMERIC = ModelCapabilities(
    model_name="nvidia/Kumo-Anomaly",
    numeric_channels_min=1,
    numeric_channels_max=None,
    required_channels=(),
    qualification_status="research_only",
)


def assess_compatibility(
    model: ModelCapabilities,
    inputs: InputConfiguration,
    device: DeviceCapabilities,
    *,
    dataset_has_independent_anomaly_labels: bool,
    release_verified: bool = False,
    supported_feature_schemas: tuple[str, ...] | None = None,
    expected_units: tuple[str, ...] | None = None,
) -> CompatibilityReport:
    """Assess independent compatibility dimensions without collapsing statuses."""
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
    return CompatibilityReport(
        architecture_compatible=architecture_ok,
        input_configuration_compatible=config_ok,
        device_compatible=device_ok,
        dataset_compatible=dataset_ok,
        operationally_qualified=qualified,
        reasons=tuple(reasons),
    )
