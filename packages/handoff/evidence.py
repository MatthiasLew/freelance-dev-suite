"""Bind supplied acceptance decisions to an approved scope and clean Git revision.

This records claims, not independently verified test results or client consent.
"""

from __future__ import annotations

import os
import re
import subprocess
from pathlib import Path
from typing import Any

from packages.requirements.models import RequirementsSpec
from packages.scope.baseline import resolve_approved_scope, scope_fingerprint
from packages.storage_utils import StateError, safe_read_json


def clean_revision(project: Path) -> str | None:
    """Return the checked-out revision only for a clean, exact repository root."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-c", "core.fsmonitor=false", *args],
            cwd=project,
            check=True,
            capture_output=True,
            text=True,
            timeout=10,
            env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
        ).stdout.strip()

    try:
        if Path(git("rev-parse", "--show-toplevel")).resolve() != project.resolve():
            return None
        revision = git("rev-parse", "--verify", "HEAD")
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision):
            return None
        if git("status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=none"):
            return None
        return revision if git("rev-parse", "--verify", "HEAD") == revision else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _text(value: object, limit: int = 1024) -> bool:
    return (
        isinstance(value, str)
        and bool(value.strip())
        and len(value) <= limit
        and value.isprintable()
    )


def acceptance_matrix(
    job_dir: Path,
    job_id: str,
    project: Path,
    evidence_path: Path | None = None,
) -> dict[str, Any]:
    """Build a fresh matrix; stale, incomplete and malformed claims stay unverified."""
    current: RequirementsSpec | None = None
    scope_hash: str | None = None
    version: int | None = None
    reason = "No approved current scope."
    try:
        current = RequirementsSpec.from_dict(
            safe_read_json(job_dir / "analysis" / "requirements.json")
        )
        baseline = resolve_approved_scope(job_dir, job_id).specification
        if (
            baseline is not None
            and current.job_id == job_id
            and current.approval_state == "CLIENT_CONFIRMED"
            and scope_fingerprint(current) == scope_fingerprint(baseline)
        ):
            version = baseline.version
            scope_hash = scope_fingerprint(baseline)
            reason = "No acceptance evidence supplied."
    except (
        StateError,
        OSError,
        ValueError,
        TypeError,
        AttributeError,
        RecursionError,
    ):
        current = None

    rows: list[dict[str, Any]] = []
    if current is not None:
        rows = [
            {
                "id": item.id,
                "kind": "requirement",
                "description": item.title,
                "checklist_completed": item.completed,
                "status": "UNVERIFIED",
            }
            for item in current.requirements
        ] + [
            {
                "id": criterion.id,
                "kind": "criterion",
                "description": criterion.criterion,
                "checklist_completed": criterion.completed,
                "status": "UNVERIFIED",
            }
            for criterion in current.acceptance_criteria
        ]
    revision = clean_revision(project)
    result: dict[str, Any] = {
        "job_id": job_id,
        "scope_version": version,
        "scope_sha256": scope_hash,
        "revision": revision,
        "status": "UNVERIFIED",
        "independently_verified": False,
        "reason": reason,
        "rows": rows,
    }
    ids = [row["id"] for row in rows]
    if (
        not ids
        or not all(_text(i, 128) for i in ids)
        or len({i.casefold() for i in ids}) != len(ids)
    ):
        result["reason"] = "Missing or ambiguous requirement identifiers."
        return result
    if scope_hash is None:
        return result
    if revision is None:
        result["reason"] = "A clean exact Git checkout is required to bind evidence."
        return result
    if evidence_path is None:
        return result
    try:
        if evidence_path.resolve().is_relative_to(project.resolve()):
            result["reason"] = "Keep the evidence input outside the project/archive tree."
            return result
        data = safe_read_json(evidence_path, allow_legacy_without_version=False)
    except (OSError, StateError, ValueError, TypeError, RecursionError):
        result["reason"] = "Acceptance evidence could not be read."
        return result
    if (
        data.get("schema_version") != "1.0"
        or data.get("job_id") != job_id
        or type(data.get("scope_version")) is not int
        or data.get("scope_version") != version
        or data.get("scope_sha256") != scope_hash
        or data.get("revision") != revision
    ):
        result["reason"] = "Evidence does not match the approved scope and clean Git revision."
        return result
    entries = data.get("entries")
    if not isinstance(entries, list):
        result["reason"] = "Evidence entries must be a list."
        return result
    by_id: dict[str, dict[str, Any]] = {}
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str):
            result["reason"] = "Invalid evidence entry."
            return result
        key = entry["id"]
        if key not in ids or key in by_id:
            result["reason"] = "Unknown or duplicate evidence identifier."
            return result
        by_id[key] = entry
    for row in rows:
        entry = by_id.get(row["id"], {})
        if (
            entry.get("method") not in ("manual", "ai-dev-report")
            or not _text(entry.get("reference"))
            or not _text(entry.get("reviewer"), 128)
            or entry.get("decision") not in ("accepted", "rejected")
        ):
            continue
        row.update({key: entry[key] for key in ("method", "reference", "reviewer", "decision")})
        if entry["decision"] == "rejected":
            row["status"] = "REJECTED"
        elif row["checklist_completed"]:
            row["status"] = "RECORDED_ACCEPTED"
    if all(row["status"] == "RECORDED_ACCEPTED" for row in rows):
        result["status"] = "RECORDED_ACCEPTED"
        result["reason"] = (
            "All supplied decisions are bound; evidence contents were not independently verified."
        )
    else:
        result["reason"] = (
            "One or more items lack a completed checklist and explicit accepted decision."
        )
    return result


def evidence_template(matrix: dict[str, Any]) -> dict[str, Any]:
    """Produce blanks; never pre-approve anything."""
    return {
        "schema_version": "1.0",
        **{key: matrix[key] for key in ("job_id", "scope_version", "scope_sha256", "revision")},
        "entries": [
            {"id": row["id"], "method": "", "reference": "", "reviewer": "", "decision": ""}
            for row in matrix["rows"]
        ],
    }
