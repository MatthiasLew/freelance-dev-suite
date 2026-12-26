"""Acceptance evidence through the actual handoff command."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any, cast

import pytest
from click.testing import CliRunner

from freelance_cli.cli import main


def invoke(runner: CliRunner, args: list[str], expected: int = 0) -> dict[str, Any]:
    result = runner.invoke(main, [*args, "--json"])
    assert result.exit_code == expected, result.output
    data = json.loads(result.output)
    return cast(dict[str, Any], data.get("data", data))


def git(path: Path, *args: str) -> str:
    result = subprocess.run(["git", *args], cwd=path, check=True, capture_output=True, text=True)
    return result.stdout.strip()


def setup_job(runner: CliRunner) -> Path:
    from freelance_cli.cli import _get_manager

    invoke(
        runner,
        ["job", "new", "--client", "Synthetic", "--description", "Trial", "--source", "Direct"],
    )
    invoke(runner, ["requirements", "JOB-001", "--from-text", "Implement dashboard.", "--confirm"])
    invoke(runner, ["requirements", "JOB-001", "--check", "1"])
    invoke(runner, ["requirements", "JOB-001", "--check", "ac-1"])
    invoke(runner, ["start", "JOB-001", "--template", "python-cli", "--no-git"])
    job = _get_manager().get_job_dir("JOB-001")
    assert job is not None
    project = job / "project"
    git(project, "init")
    git(project, "add", ".")
    git(
        project,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-m",
        "fixture",
    )
    return job


def test_legacy_handoff_does_not_claim_checkbox_is_evidence(cli_runner: CliRunner) -> None:
    job = setup_job(cli_runner)
    report = invoke(cli_runner, ["handoff", "JOB-001", "--skip-technical", "--no-archive"])[
        "report"
    ]
    assert report["acceptance_evidence"]["status"] == "UNVERIFIED"
    assert all(row["status"] == "UNVERIFIED" for row in report["acceptance_evidence"]["rows"])
    assert "UNVERIFIED" in (job / "handoff" / "TEST_REPORT.md").read_text(encoding="utf-8")


def test_evidence_preview_and_handoff(cli_runner: CliRunner, tmp_path: Path) -> None:
    job = setup_job(cli_runner)
    preview = invoke(cli_runner, ["handoff", "JOB-001", "--evidence-preview"])
    assert not (job / "handoff" / "TEST_REPORT.md").exists()
    template = preview["template"]
    assert template["revision"] == git(job / "project", "rev-parse", "HEAD")
    for row in template["entries"]:
        row.update(
            method="manual",
            reference="synthetic local receipt",
            decision="accepted",
            reviewer="Test reviewer",
        )
    evidence = tmp_path / "evidence.json"
    evidence.write_text(json.dumps(template), encoding="utf-8")
    args = [
        "handoff",
        "JOB-001",
        "--skip-technical",
        "--no-archive",
        "--acceptance-evidence",
        str(evidence),
    ]
    report = invoke(cli_runner, args)["report"]["acceptance_evidence"]
    assert report["status"] == "RECORDED_ACCEPTED"
    assert report["independently_verified"] is False
    assert "RECORDED_ACCEPTED" in (job / "handoff" / "TEST_REPORT.md").read_text(encoding="utf-8")
    (job / "project" / "new.py").write_text("x = 2\n")
    blocked = invoke(cli_runner, args, 3)["report"]["acceptance_evidence"]
    assert blocked["status"] == "UNVERIFIED"
    assert not any(row["status"] == "RECORDED_ACCEPTED" for row in blocked["rows"])


def valid_document(runner: CliRunner) -> dict[str, Any]:
    template = invoke(runner, ["handoff", "JOB-001", "--evidence-preview"])["template"]
    for row in template["entries"]:
        row.update(
            method="ai-dev-report", reference="receipt-1", decision="accepted", reviewer="QA"
        )
    return cast(dict[str, Any], template)


@pytest.mark.parametrize(
    "variant",
    [
        "missing",
        "rejected",
        "duplicate",
        "unknown",
        "no_review",
        "bad_version",
        "bad_hash",
        "bad_revision",
        "bad_job",
        "invalid_json",
        "changed_scope",
        "new_commit",
        "no_checklist",
        "inside_project",
        "unapproved",
        "no_git",
    ],
)
def test_invalid_evidence_blocks_even_with_force(
    cli_runner: CliRunner,
    tmp_path: Path,
    variant: str,
) -> None:
    job = setup_job(cli_runner)
    doc = valid_document(cli_runner)
    evidence = tmp_path / "evidence.json"
    if variant == "missing":
        doc["entries"].pop()
    elif variant == "rejected":
        doc["entries"][0]["decision"] = "rejected"
    elif variant == "duplicate":
        doc["entries"].append(doc["entries"][0])
    elif variant == "unknown":
        doc["entries"][0]["id"] = "UNKNOWN"
    elif variant == "no_review":
        doc["entries"][0]["reviewer"] = ""
    elif variant == "bad_version":
        doc["scope_version"] = True
    elif variant == "bad_hash":
        doc["scope_sha256"] = "0" * 64
    elif variant == "bad_revision":
        doc["revision"] = "0" * 40
    elif variant == "bad_job":
        doc["job_id"] = "JOB-999"
    elif variant in {"changed_scope", "unapproved"}:
        spec = job / "analysis" / "requirements.json"
        changed = json.loads(spec.read_text(encoding="utf-8"))
        if variant == "changed_scope":
            changed["requirements"][0]["title"] += " changed"
        else:
            changed["approval_state"] = "CHANGED"
        spec.write_text(json.dumps(changed), encoding="utf-8")
    elif variant == "new_commit":
        git(
            job / "project",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "--allow-empty",
            "-m",
            "new revision",
        )
    elif variant == "no_checklist":
        invoke(cli_runner, ["requirements", "JOB-001", "--uncheck", "1"])
    elif variant == "inside_project":
        evidence = job / "project" / "evidence.json"
        with (job / "project" / ".git" / "info" / "exclude").open("a", encoding="utf-8") as file:
            file.write("\nevidence.json\n")
    elif variant == "no_git":
        (job / "project" / ".git").rename(job / "git-backup")
    evidence.write_text("{" if variant == "invalid_json" else json.dumps(doc), encoding="utf-8")
    data = invoke(
        cli_runner,
        [
            "handoff",
            "JOB-001",
            "--skip-technical",
            "--force",
            "--acceptance-evidence",
            str(evidence),
        ],
        3,
    )
    assert data["package"] is None
    assert data["report"]["acceptance_evidence"]["status"] == "UNVERIFIED"
    assert not (job / "handoff" / "TEST_REPORT.md").exists()
    assert not (job / "handoff" / "release.zip").exists()
    assert (
        json.loads((job / "job.json").read_text(encoding="utf-8"))["status"] != "READY_FOR_HANDOFF"
    )


def test_preview_rejects_combined_input(cli_runner: CliRunner, tmp_path: Path) -> None:
    setup_job(cli_runner)
    result = cli_runner.invoke(
        main,
        [
            "handoff",
            "JOB-001",
            "--evidence-preview",
            "--acceptance-evidence",
            str(tmp_path / "x.json"),
        ],
    )
    assert result.exit_code == 1
    assert "Choose preview" in result.output


def test_change_during_technical_check_blocks_handoff(
    cli_runner: CliRunner,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from packages.handoff.checker import QualityGateChecker
    from packages.handoff.models import QualityCheckResult

    job = setup_job(cli_runner)
    evidence = tmp_path / "evidence.json"
    evidence.write_text(json.dumps(valid_document(cli_runner)), encoding="utf-8")

    def mutate(_self: QualityGateChecker, project: Path) -> QualityCheckResult:
        (project / "during_validation.py").write_text("x = 1\n")
        return QualityCheckResult(category="Technical", name="Synthetic check")

    monkeypatch.setattr(QualityGateChecker, "check_technical_health", mutate)
    data = invoke(cli_runner, ["handoff", "JOB-001", "--acceptance-evidence", str(evidence)], 3)
    assert data["report"]["acceptance_evidence"]["status"] == "UNVERIFIED"
    assert data["package"] is None
    assert not (job / "handoff" / "TEST_REPORT.md").exists()
