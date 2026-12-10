"""Runtime model activation, disable control and rollback (M05/M06).

The controller decides, at every call site, whether inference may use a model or must use the
deterministic fallback. It never trusts its own state file alone: the active release is
re-verified against the trust store on load, and any failure degrades to the fallback rather
than raising into the caller. Wearer-facing behaviour (for example the bracelet's local rest
reminders) therefore keeps working when a model is disabled, missing, revoked or tampered with.

State is a small JSON file written atomically. It records the activation history so that a
rollback can choose the most recent previously-active release that still verifies and is
compatible with the runtime's feature schema and class ordering.
"""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import AwareDatetime, Field

from nasj_ai.mlops.executable_authorization import (
    ActivityAuthorization,
    AuthorizedActivity,
    authorize_activity,
)
from nasj_ai.mlops.release import (
    ReleaseVerificationError,
    RuntimeTarget,
    TrustStore,
    VerifiedRelease,
    verify_release_for_activation,
)
from nasj_ai.schemas.common import StrictModel

InferenceMode = Literal["model", "deterministic_fallback"]
_REASON_MAX = 200


class ActivationEntry(StrictModel):
    release_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    model_name: str
    model_version: str
    package_dir: str
    activated_at: AwareDatetime
    activated_by: str = Field(min_length=1, max_length=64)


class ActivationState(StrictModel):
    schema_version: Literal["nasj.model-activation/1"] = "nasj.model-activation/1"
    enabled: bool = False
    active: ActivationEntry | None = None
    history: tuple[ActivationEntry, ...] = ()
    disabled_reason: str | None = Field(default=None, max_length=_REASON_MAX)
    updated_at: AwareDatetime | None = None


@dataclass(frozen=True, slots=True)
class InferenceDecision:
    mode: InferenceMode
    reason: str
    release: VerifiedRelease | None = None
    executable: AuthorizedActivity | None = None


def _atomic_write(path: Path, payload: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".activation-", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


class ModelActivationController:
    """Owns one runtime slot (for example: Python activity inference)."""

    def __init__(
        self,
        *,
        state_path: Path,
        trust_loader: Callable[[], TrustStore],
        target: RuntimeTarget,
        intended_use: str,
        expected_class_ordering: Sequence[str],
        expected_feature_schema_version: str,
        authorization: ActivityAuthorization | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._state_path = state_path
        self._trust_loader = trust_loader
        self._target: RuntimeTarget = target
        self._intended_use = intended_use
        self._classes = tuple(expected_class_ordering)
        self._schema_version = expected_feature_schema_version
        self._clock = clock
        self._authorization = authorization

    # ---------------------------------------------------------------- state

    def state(self) -> ActivationState:
        if not self._state_path.is_file():
            return ActivationState()
        try:
            return ActivationState.model_validate_json(self._state_path.read_text(encoding="utf-8"))
        except ValueError:
            # A corrupt state file must never enable a model.
            return ActivationState(disabled_reason="state_file_invalid")

    def _save(self, state: ActivationState) -> ActivationState:
        stamped = state.model_copy(update={"updated_at": self._clock()})
        _atomic_write(
            self._state_path, json.dumps(stamped.model_dump(mode="json"), indent=2) + "\n"
        )
        return stamped

    def _verify(self, package_dir: Path) -> AuthorizedActivity:
        now = self._clock()
        signed = verify_release_for_activation(
            package_dir,
            trust=self._trust_loader(),
            target=self._target,
            intended_use=self._intended_use,
            expected_class_ordering=self._classes,
            expected_feature_schema_version=self._schema_version,
            now=now,
        )
        return authorize_activity(signed, self._authorization, now)

    # ---------------------------------------------------------------- operations

    def activate(self, package_dir: Path, *, operator_id: str) -> ActivationState:
        """Verify then activate. Raises ReleaseVerificationError and leaves state untouched."""
        verified = self._verify(package_dir).release
        current = self.state()
        entry = ActivationEntry(
            release_digest=verified.release_digest,
            model_name=verified.manifest.model_name,
            model_version=verified.manifest.model_version,
            package_dir=verified.package_dir,
            activated_at=self._clock(),
            activated_by=operator_id,
        )
        history = current.history
        if current.active is not None:
            history = (*history, current.active)
        return self._save(
            ActivationState(enabled=True, active=entry, history=history, disabled_reason=None)
        )

    def disable(self, *, reason: str) -> ActivationState:
        """Kill switch: inference immediately uses the deterministic fallback."""
        current = self.state()
        return self._save(
            current.model_copy(update={"enabled": False, "disabled_reason": reason[:_REASON_MAX]})
        )

    def rollback(self, *, operator_id: str, reason: str) -> ActivationState:
        """Re-activate the most recent earlier release that still verifies.

        Candidates are checked newest first. Revoked, tampered, expired or incompatible
        releases are skipped. If nothing qualifies the slot is disabled (fail closed).
        """
        current = self.state()
        failures: list[str] = []
        for index in range(len(current.history) - 1, -1, -1):
            candidate = current.history[index]
            if current.active and candidate.release_digest == current.active.release_digest:
                continue
            try:
                verified = self._verify(Path(candidate.package_dir)).release
            except ReleaseVerificationError as exc:
                failures.append(exc.code)
                continue
            if verified.release_digest != candidate.release_digest:
                failures.append("history_digest_changed")
                continue
            entry = candidate.model_copy(
                update={"activated_at": self._clock(), "activated_by": operator_id}
            )
            remaining = current.history[:index]
            if current.active is not None:
                remaining = (*remaining, current.active)
            return self._save(ActivationState(enabled=True, active=entry, history=remaining))
        detail = ",".join(failures) or "no_previous_release"
        return self._save(
            current.model_copy(
                update={
                    "enabled": False,
                    "disabled_reason": f"rollback_failed:{detail}; {reason}"[:_REASON_MAX],
                }
            )
        )

    def decide(self) -> InferenceDecision:
        """Call before inference. Never raises; degrades to the deterministic fallback."""
        state = self.state()
        if not state.enabled or state.active is None:
            return InferenceDecision("deterministic_fallback", state.disabled_reason or "disabled")
        try:
            authorized = self._verify(Path(state.active.package_dir))
            verified = authorized.release
        except ReleaseVerificationError as exc:
            return InferenceDecision("deterministic_fallback", exc.code)
        except OSError:
            return InferenceDecision("deterministic_fallback", "package_unreadable")
        if verified.release_digest != state.active.release_digest:
            return InferenceDecision("deterministic_fallback", "active_digest_changed")
        return InferenceDecision("model", "verified", verified, authorized)

    def post_rollback_health(self) -> dict[str, object]:
        """Label-safe summary for monitoring after a rollback (no paths, no identifiers)."""
        decision = self.decide()
        state = self.state()
        return {
            "inference_mode": decision.mode,
            "reason": decision.reason,
            "model_version": state.active.model_version if state.active else None,
            "history_depth": len(state.history),
        }
