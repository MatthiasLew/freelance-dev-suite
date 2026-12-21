"""Approved scope must not be silently replaced by working requirements."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import click
import pytest
from click.testing import CliRunner

from freelance_cli.config import Config
from freelance_cli.requirements_commands import register_requirements_command
from freelance_cli.scope_commands import register_scope_commands
from packages.mcp import server
from packages.requirements.models import RequirementItem, RequirementsSpec
from packages.scope.detector import ScopeChangeDetector
from packages.storage_utils import atomic_write_json
from packages.work.manager import WorkManager
from packages.workspace.manager import WorkspaceManager

REQUEST = "PDF invoice generation"


def create_fixture(tmp_path: Path) -> tuple[WorkspaceManager, Path, RequirementsSpec]:
    repo = tmp_path / "repo"
    repo.mkdir()
    manager = WorkspaceManager(Config(workspace_root=str(tmp_path / "workspace")))
    manager.create_job(client="Fixture", description="Login", repository=str(repo))
    job_dir = manager.get_job_dir("JOB-001")
    assert job_dir is not None
    spec = RequirementsSpec(
        "JOB-001", "Fixture", requirements=[RequirementItem("R1", "Login password")]
    )
    spec.confirm("fixture")
    atomic_write_json(job_dir / "analysis/requirements.json", spec.to_dict())
    return manager, job_dir, spec


def scope_cli(manager: WorkspaceManager) -> click.Group:
    main = click.Group()
    register_scope_commands(main, lambda: manager)
    return main


def check_cli(manager: WorkspaceManager) -> dict[str, Any]:
    result = CliRunner().invoke(
        scope_cli(manager), ["scope", "check", "JOB-001", REQUEST, "--json"]
    )
    assert result.exit_code == 0, (result.output, result.exception)
    return json.loads(result.output)["scope_change"]  # type: ignore[no-any-return]


def mark_changed(job_dir: Path, spec: RequirementsSpec) -> None:
    spec.requirements.append(RequirementItem("R2", REQUEST))
    spec.mark_changed("Unapproved proposal")
    atomic_write_json(job_dir / "analysis/requirements.json", spec.to_dict())


def test_cli_preserves_approved_baseline_after_unapproved_edit(tmp_path: Path) -> None:
    manager, job_dir, spec = create_fixture(tmp_path)
    snapshot = ScopeChangeDetector().create_snapshot(job_dir, spec)
    original = snapshot.read_bytes()
    before = check_cli(manager)
    mark_changed(job_dir, spec)
    after = check_cli(manager)
    assert before["classification"] == after["classification"] == "OUT_OF_SCOPE"
    assert before["suggested_extra_price_pln"] == after["suggested_extra_price_pln"] > 0
    assert snapshot.read_bytes() == original


def test_work_start_uses_approved_baseline(tmp_path: Path) -> None:
    manager, job_dir, spec = create_fixture(tmp_path)
    ScopeChangeDetector().create_snapshot(job_dir, spec)
    mark_changed(job_dir, spec)

    def fake_ai_dev(_root: Path, *args: str) -> dict[str, Any]:
        assert args[0] in ("telemetry", "task")
        return {"status": "success", "summary": {}}

    work = WorkManager(manager, ai_dev_runner=fake_ai_dev)
    session = work.start("JOB-001", REQUEST)
    assert session.scope_classification == "OUT_OF_SCOPE"


def test_mcp_uses_approved_baseline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    manager, job_dir, spec = create_fixture(tmp_path)
    ScopeChangeDetector().create_snapshot(job_dir, spec)
    mark_changed(job_dir, spec)
    monkeypatch.setattr(server, "load_config", lambda: manager.config)
    mcp = server.FreelanceMcpServer(manager.config.workspace_path)
    response = mcp.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "check_scope",
                "arguments": {"job_id": "JOB-001", "request_text": REQUEST},
            },
        }
    )
    assert response is not None
    result = response["result"]["structuredContent"]["scope_change"]
    assert result["classification"] == "OUT_OF_SCOPE"


def test_unapproved_spec_without_snapshot_requires_review(tmp_path: Path) -> None:
    manager, job_dir, spec = create_fixture(tmp_path)
    mark_changed(job_dir, spec)
    response = CliRunner().invoke(
        scope_cli(manager), ["scope", "check", "JOB-001", REQUEST, "--json"]
    )
    assert response.exit_code != 0
    assert "approved" in response.output.lower()
    assert not list((job_dir / "work/scope").glob("CHANGE-*.json"))


def test_new_explicitly_confirmed_revision_becomes_baseline(tmp_path: Path) -> None:
    manager, job_dir, spec = create_fixture(tmp_path)
    old = ScopeChangeDetector().create_snapshot(job_dir, spec)
    original = old.read_bytes()
    mark_changed(job_dir, spec)
    spec.confirm("fixture")
    atomic_write_json(job_dir / "analysis/requirements.json", spec.to_dict())
    result = check_cli(manager)
    assert result["classification"] == "IN_SCOPE"
    assert result["baseline_version"] == 2
    assert result["baseline_source"] == "requirements.json"
    assert old.read_bytes() == original


def test_same_version_conflicting_approved_records_require_review(tmp_path: Path) -> None:
    manager, job_dir, spec = create_fixture(tmp_path)
    detector = ScopeChangeDetector()
    first = detector.create_snapshot(job_dir, spec)
    spec.requirements.append(RequirementItem("R2", REQUEST))
    second = detector.create_snapshot(job_dir, spec)
    assert second != first
    response = CliRunner().invoke(scope_cli(manager), ["scope", "check", "JOB-001", REQUEST])
    assert response.exit_code != 0
    assert "Conflicting approved scope" in response.output
    assert not list((job_dir / "work/scope").glob("CHANGE-*.json"))


def test_checklist_progress_does_not_conflict_with_approved_snapshot(tmp_path: Path) -> None:
    manager, job_dir, spec = create_fixture(tmp_path)
    snapshot = ScopeChangeDetector().create_snapshot(job_dir, spec)
    spec.requirements[0].completed = True
    atomic_write_json(job_dir / "analysis/requirements.json", spec.to_dict())
    result = check_cli(manager)
    assert result["classification"] == "OUT_OF_SCOPE"
    assert result["baseline_version"] == 1
    assert result["baseline_source"] == f"snapshots/{snapshot.name}"


def test_corrupt_approved_history_requires_review(tmp_path: Path) -> None:
    manager, job_dir, spec = create_fixture(tmp_path)
    snapshot = ScopeChangeDetector().create_snapshot(job_dir, spec)
    snapshot.write_text("{", encoding="utf-8")
    response = CliRunner().invoke(scope_cli(manager), ["scope", "check", "JOB-001", REQUEST])
    assert response.exit_code != 0
    assert "invalid requirements record" in response.output
    assert not list((job_dir / "work/scope").glob("CHANGE-*.json"))


def test_explicit_confirmation_preserves_snapshot(tmp_path: Path) -> None:
    manager, job_dir, spec = create_fixture(tmp_path)
    main = scope_cli(manager)
    register_requirements_command(main, lambda: manager)
    runner = CliRunner()
    response = runner.invoke(main, ["requirements", "JOB-001", "--confirm", "--json"])
    assert response.exit_code == 0, (response.output, response.exception)
    records = list((job_dir / "analysis/snapshots").glob("requirements_baseline_*.json"))
    assert len(records) == 1
    original = records[0].read_bytes()
    mark_changed(job_dir, spec)
    assert check_cli(manager)["classification"] == "OUT_OF_SCOPE"
    assert records[0].read_bytes() == original


def test_unapproved_scope_blocks_work_before_timer_or_agent(tmp_path: Path) -> None:
    manager, job_dir, spec = create_fixture(tmp_path)
    mark_changed(job_dir, spec)

    def unexpected_ai_dev(_root: Path, *_args: str) -> dict[str, Any]:
        pytest.fail("No agent work should start without an approved recorded baseline")

    work = WorkManager(manager, ai_dev_runner=unexpected_ai_dev)
    with pytest.raises(ValueError, match="No approved scope baseline"):
        work.start("JOB-001", REQUEST)
    assert work.current_for_job("JOB-001") is None
    assert not list((job_dir / "work/scope").glob("CHANGE-*.json"))


def test_unapproved_scope_blocks_mcp_analysis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manager, job_dir, spec = create_fixture(tmp_path)
    mark_changed(job_dir, spec)
    monkeypatch.setattr(server, "load_config", lambda: manager.config)
    mcp = server.FreelanceMcpServer(manager.config.workspace_path)
    response = mcp.handle(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "tools/call",
            "params": {
                "name": "check_scope",
                "arguments": {"job_id": "JOB-001", "request_text": REQUEST},
            },
        }
    )
    assert response is not None
    assert response["error"]["code"] == -32602
    assert "No approved scope baseline" in response["error"]["message"]
    assert not list((job_dir / "work/scope").glob("CHANGE-*.json"))
