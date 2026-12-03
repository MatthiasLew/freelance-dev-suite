"""Test for CLI commands using Click's test runner."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest
from click.testing import CliRunner

from freelance_cli.cli import main
from packages.intake.analyzer import IntakeResult


class TestCLI:
    def test_version(self, cli_runner: CliRunner) -> None:
        from freelance_cli import __version__

        result = cli_runner.invoke(main, ["--version"])
        assert result.exit_code == 0
        assert __version__ in result.output

    def test_help(self, cli_runner: CliRunner) -> None:
        result = cli_runner.invoke(main, ["--help"])
        assert result.exit_code == 0
        assert "freelance" in result.output.lower() or "job" in result.output.lower()

    def test_job_new(self, cli_runner: CliRunner) -> None:
        result = cli_runner.invoke(
            main,
            [
                "job",
                "new",
                "--client",
                "TestCo",
                "--description",
                "Fix bug",
                "--source",
                "Useme",
                "--budget",
                "500",
                "--deadline",
                "2026-09-15",
            ],
        )
        assert result.exit_code == 0
        assert "JOB-001" in result.output
        assert "TestCo" in result.output

    def test_jobs_empty(self, cli_runner: CliRunner) -> None:
        result = cli_runner.invoke(main, ["jobs"])
        assert result.exit_code == 0
        assert "No active jobs" in result.output

    def test_jobs_after_create(self, cli_runner: CliRunner) -> None:
        cli_runner.invoke(
            main,
            ["job", "new", "--client", "A", "--description", "Task A", "--source", "Other"],
        )
        result = cli_runner.invoke(main, ["jobs"])
        assert result.exit_code == 0
        assert "JOB-001" in result.output
        assert "-" * 90 in result.output
        assert "\u2500" not in result.output

    def test_configure_streams(self, monkeypatch: pytest.MonkeyPatch) -> None:
        from freelance_cli.cli import _configure_streams

        reconfigured: list[dict[str, str]] = []

        class DummyStream:
            def reconfigure(self, **kwargs: str) -> None:
                reconfigured.append(kwargs)

        dummy = DummyStream()
        monkeypatch.setattr(sys, "stdout", dummy)
        monkeypatch.setattr(sys, "stderr", dummy)
        _configure_streams()
        assert len(reconfigured) == 2
        assert reconfigured[0] == {"encoding": "utf-8", "errors": "replace"}
        assert reconfigured[1] == {"encoding": "utf-8", "errors": "replace"}

    def test_jobs_with_cp1250_encoding(self) -> None:
        import os
        import subprocess

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "cp1250"
        res = subprocess.run(
            [sys.executable, "-m", "freelance_cli.cli", "jobs"],
            capture_output=True,
            text=True,
            env=env,
            check=False,
        )
        assert res.returncode == 0
        assert "\u2500" not in res.stdout

    def test_status(self, cli_runner: CliRunner) -> None:
        cli_runner.invoke(
            main,
            ["job", "new", "--client", "TestCo", "--description", "API fix", "--source", "Direct"],
        )
        result = cli_runner.invoke(main, ["status", "JOB-001"])
        assert result.exit_code == 0
        assert "JOB-001" in result.output
        assert "TestCo" in result.output

    def test_status_not_found(self, cli_runner: CliRunner) -> None:
        result = cli_runner.invoke(main, ["status", "JOB-999"])
        assert result.exit_code != 0
        assert "not found" in result.output.lower()

    def test_job_update(self, cli_runner: CliRunner) -> None:
        cli_runner.invoke(
            main,
            ["job", "new", "--client", "X", "--description", "Y", "--source", "Other"],
        )
        result = cli_runner.invoke(
            main,
            ["job", "update", "JOB-001", "--status", "ANALYSIS", "--note", "Starting"],
        )
        assert result.exit_code == 0
        assert "ANALYSIS" in result.output

    def test_cli_version_and_help(self, cli_runner: CliRunner) -> None:
        """CLI should provide help and version information."""
        result = cli_runner.invoke(main, ["--help"])
        assert result.exit_code == 0
        assert "freelance" in result.output.lower() or "usage" in result.output.lower()

    def test_analyze_then_estimate_json(
        self,
        cli_runner: CliRunner,
        tmp_path: Path,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        repository = tmp_path / "client-repo"
        repository.mkdir()
        created = cli_runner.invoke(
            main,
            [
                "job",
                "new",
                "--client",
                "Client",
                "--description",
                "Fix parser",
                "--source",
                "Direct",
                "--repository",
                str(repository),
            ],
        )
        assert created.exit_code == 0

        intake = IntakeResult(
            project_path=str(repository),
            languages=["python"],
            frameworks=[],
            package_managers=["pip/pyproject"],
            has_tests=True,
            has_lint=True,
            has_typecheck=True,
            has_docker=False,
            has_ci=True,
            total_files=10,
            source_files=4,
            loc=500,
            dependency_count=3,
            repo_size_bytes=1_000,
            risk_level="LOW",
            risk_factors=[],
            complexity="LOW",
            estimated_hours_min=1.0,
            estimated_hours_max=3.0,
            workspace_count=1,
            scan_data={},
            timestamp="2026-09-02T00:00:00+02:00",
            validation_status="success",
            tests_total=5,
            tests_passed=5,
            lint_status="passed",
            typecheck_status="passed",
            context_tokens=2_000,
        )
        monkeypatch.setattr(
            "packages.intake.analyzer.analyze_project",
            lambda *args, **kwargs: intake,
        )

        analyzed = cli_runner.invoke(main, ["analyze", "JOB-001", "--json"])
        assert analyzed.exit_code == 0, analyzed.output
        payload = json.loads(analyzed.output)
        assert payload["intake"]["tests_passed"] == 5
        stats = cli_runner.invoke(main, ["stats", "JOB-001", "--json"])
        assert stats.exit_code == 0, stats.output
        profit = json.loads(stats.output)
        assert profit["ai_cost_source"] == "estimated"
        assert profit["ai_costs_pln"] == round(payload["ai_cost"]["cost_pln_expected"], 2) > 0

        estimated = cli_runner.invoke(main, ["estimate", "JOB-001", "--json"])
        assert estimated.exit_code == 0, estimated.output
        assert json.loads(estimated.output)["minimum_technical_price_pln"] > 0

    def test_templates_json(self, cli_runner: CliRunner) -> None:
        """Verify templates listing in JSON format."""
        res = cli_runner.invoke(main, ["templates", "--json"])
        assert res.exit_code == 0
        payload = json.loads(res.output)
        assert payload["command"] == "templates"
        assert len(payload["data"]) >= 5

    def test_work_status_and_list(self, cli_runner: CliRunner) -> None:
        """Verify work status and list output when no sessions exist."""
        cli_runner.invoke(
            main,
            [
                "job",
                "new",
                "--client",
                "WorkCliClient",
                "--description",
                "Work CLI test",
                "--source",
                "Direct",
            ],
        )
        status_res = cli_runner.invoke(main, ["work", "status", "JOB-001"])
        assert status_res.exit_code != 0
        assert "No work sessions found" in status_res.output

        list_res = cli_runner.invoke(main, ["work", "list", "JOB-001"])
        assert list_res.exit_code == 0
        assert "No work sessions found" in list_res.output
