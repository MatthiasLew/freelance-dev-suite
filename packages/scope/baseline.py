"""Resolve a recorded approved scope without treating draft edits as approval."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from packages.requirements.models import RequirementApprovalState, RequirementsSpec
from packages.storage_utils import StateError, safe_read_json


class ScopeBaselineError(ValueError):
    """The recorded requirements cannot establish one approved scope."""


@dataclass(frozen=True)
class ScopeBaseline:
    specification: RequirementsSpec | None
    source: str | None

    @property
    def version(self) -> int | None:
        return self.specification.version if self.specification else None


def _read_spec(path: Path, job_id: str) -> RequirementsSpec:
    try:
        spec = RequirementsSpec.from_dict(safe_read_json(path))
        if spec.job_id != job_id or spec.version < 1:
            raise ValueError("Invalid job or version")
        spec.to_dict()
    except (OSError, StateError, ValueError, TypeError, AttributeError) as exc:
        raise ScopeBaselineError(
            f"Cannot establish approved scope: invalid requirements record {path.name}."
        ) from exc
    return spec


def _scope_content(spec: RequirementsSpec) -> dict[str, Any]:
    """Compare scope, not checklist progress or mutable bookkeeping timestamps."""
    data = spec.to_dict()
    for key in ("created_at", "updated_at", "confirmed_at", "confirmed_by"):
        data.pop(key)
    for entry in [*data["requirements"], *data["acceptance_criteria"]]:
        entry.pop("completed", None)
    return data


def scope_fingerprint(spec: RequirementsSpec) -> str:
    """Stable identifier for approved scope, excluding checklist progress."""
    payload = json.dumps(_scope_content(spec), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def resolve_approved_scope(job_dir: Path, job_id: str) -> ScopeBaseline:
    analysis = job_dir / "analysis"
    current = analysis / "requirements.json"
    records = sorted((analysis / "snapshots").glob("requirements_baseline_*.json"))
    if current.exists():
        records.append(current)
    if not records:
        # Legacy workflow: no requirements have been generated, so estimate a
        # new request as new scope, without claiming an approved baseline.
        return ScopeBaseline(None, None)

    approved = [
        ScopeBaseline(spec, path.relative_to(analysis).as_posix())
        for path in records
        if (spec := _read_spec(path, job_id)).approval_state
        == RequirementApprovalState.CLIENT_CONFIRMED.value
    ]
    if not approved:
        raise ScopeBaselineError(
            "No approved scope baseline. Confirm requirements or restore a confirmed snapshot "
            "before analyzing scope."
        )
    version = max(item.version or 0 for item in approved)
    latest = [item for item in approved if item.version == version]
    # Source order is only a deterministic tie-breaker for identical contents.
    # A timestamp alone must never resolve two conflicting approved records.
    first = latest[0]
    assert first.specification is not None
    expected = _scope_content(first.specification)
    for item in latest[1:]:
        assert item.specification is not None
        if _scope_content(item.specification) != expected:
            raise ScopeBaselineError(
                f"Conflicting approved scope records for version {version}. "
                "Review and explicitly confirm a new revision."
            )
    return first
