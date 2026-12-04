"""Exercise final work-session save failures through independent CLI processes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from freelance_cli.config import Config
from packages.storage_utils import atomic_write_json
from packages.tracking.timer import TimeTracker
from packages.work.storage import list_work_sessions, save_work_session
from packages.workspace.manager import WorkspaceManager

CLI = """
import sys

from freelance_cli import cli, work_commands
from freelance_cli.config import Config
from packages.work import manager as work_module
from packages.workspace.manager import WorkspaceManager

workspace, scenario, validation = sys.argv[1:4]

def ai_dev(project, *args):
    if args[0] == "check":
        assert validation != "forbidden", "validation already ran before the failed save"
        return {
            "status": validation,
            "summary": {"tests_total": 2, "tests_failed": int(validation == "failed")},
        }
    if args[0] == "task":
        return {"status": "success"}
    assert args == ("telemetry", "status")
    return {}

if scenario in ("fail-save", "pause-save"):
    original_save = work_module.save_work_session
    def fail_final_save(session, job_dir):
        if session.status != "ACTIVE":
            log = TimeTracker().get_time_log(job_dir, session.job_id)
            assert log.active_entry is None
            assert log.entries[-1].note == f"Work session {session.id}"
            if scenario == "fail-save":
                raise OSError("synthetic final session write failure")
            print("READY", file=sys.stderr, flush=True)
            assert sys.stdin.readline().strip() == "continue"
        original_save(session, job_dir)
    from packages.tracking.timer import TimeTracker
    work_module.save_work_session = fail_final_save

manager = WorkspaceManager(Config(workspace_root=workspace))
cli._get_manager = lambda: manager
work_commands._work_manager = lambda: work_module.WorkManager(manager, ai_dev_runner=ai_dev)
cli.main(args=sys.argv[4:])
"""


def cli_command(workspace: WorkspaceManager, scenario: str, validation: str) -> list[str]:
    return [sys.executable, "-c", CLI, str(workspace.config.workspace_path), scenario, validation]


def cli_environment() -> dict[str, str]:
    root = Path(__file__).resolve().parents[1]
    return dict(os.environ, PYTHONPATH=os.pathsep.join((str(root / "src"), str(root))))


def run_cli(
    workspace: WorkspaceManager,
    *args: str,
    scenario: str = "normal",
    validation: str = "success",
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*cli_command(workspace, scenario, validation), *args],
        env=cli_environment(),
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        encoding="utf-8",
        timeout=30,
        check=False,
    )


@pytest.fixture
def started_work(tmp_path: Path) -> tuple[WorkspaceManager, Path]:
    workspace = WorkspaceManager(Config(workspace_root=str(tmp_path / "workspace")))
    repo = tmp_path / "synthetic"
    repo.mkdir()
    (repo / "sample.py").write_text("answer = 42\n", encoding="utf-8")
    workspace.create_job(client="Synthetic", description="Synthetic job", repository=str(repo))
    started = run_cli(workspace, "work", "start", "JOB-001", "--task", "Finish me")
    assert started.returncode == 0, started.stderr
    job_dir = workspace.get_job_dir("JOB-001")
    assert job_dir is not None

    tracker = TimeTracker()
    log = tracker.get_time_log(job_dir, "JOB-001")
    assert log.active_entry is not None
    log.active_entry.start_time = (datetime.now().astimezone() - timedelta(minutes=12)).isoformat()
    tracker.save_time_log(log, job_dir)

    (session,) = list_work_sessions(job_dir)
    session.duration_minutes = 4.5  # Persisted duration from earlier work.
    save_work_session(session, job_dir)
    return workspace, job_dir


@pytest.mark.parametrize(
    ("validation", "status", "code"),
    [
        ("success", "VERIFIED", 0),
        ("failed", "NEEDS_FIX", 3),
    ],
)
@pytest.mark.parametrize("json_mode", [False, True], ids=["text", "json"])
def test_finish_retry_after_final_save_failure(
    started_work: tuple[WorkspaceManager, Path],
    validation: str,
    status: str,
    code: int,
    json_mode: bool,
) -> None:
    workspace, job_dir = started_work
    args = ["work", "finish", "WORK-0001"]
    if json_mode:
        args.append("--json")
    failed = run_cli(workspace, *args, scenario="fail-save", validation=validation)
    assert failed.returncode == 1
    assert "synthetic final session write failure" in failed.stderr
    assert "Retry 'freelance work finish WORK-0001'" in failed.stderr
    assert not failed.stdout
    (on_disk,) = list_work_sessions(job_dir)
    assert on_disk.status == "ACTIVE"
    assert on_disk.duration_minutes == 4.5
    assert on_disk.validation_status == validation
    tracker = TimeTracker()
    log = tracker.get_time_log(job_dir, "JOB-001")
    (stopped,) = log.entries
    assert log.active_entry is None
    assert stopped.note == "Work session WORK-0001"
    assert stopped.duration_minutes >= 12

    if json_mode:
        manual = run_cli(workspace, "timer", "start", "JOB-001", "--activity", "manual")
        assert manual.returncode == 0, manual.stderr
    before_retry = tracker.get_time_log(job_dir, "JOB-001").to_dict()

    result = run_cli(workspace, *args, validation="forbidden")
    assert result.returncode == code, result.stderr
    if json_mode:
        assert json.loads(result.stdout)["status"] == status
    else:
        assert f"Finished WORK-0001: {status}" in result.stdout
    (completed,) = list_work_sessions(job_dir)
    assert completed.status == status
    assert completed.validation_summary["tests_failed"] == int(validation == "failed")
    assert completed.duration_minutes == round(4.5 + stopped.duration_minutes, 2)
    assert tracker.get_time_log(job_dir, "JOB-001").to_dict() == before_retry
    again = run_cli(workspace, *args)
    assert again.returncode == 1
    assert "is not active" in again.stderr
    assert list_work_sessions(job_dir) == [completed]


@pytest.mark.parametrize(
    ("problem", "message"),
    [
        ("missing", "No active or completed timer"),
        ("id", "No active or completed timer"),
        ("job", "does not belong"),
        ("note", "does not belong"),
        ("ambiguous", "Ambiguous timer"),
        ("duration", "is invalid"),
        ("manual", "does not belong"),
    ],
)
def test_finish_refuses_unreliable_timer(
    started_work: tuple[WorkspaceManager, Path], problem: str, message: str
) -> None:
    workspace, job_dir = started_work
    tracker = TimeTracker()
    if problem != "manual":
        tracker.stop_timer(job_dir, "JOB-001", note="Work session WORK-0001")
    data = tracker.get_time_log(job_dir, "JOB-001").to_dict()
    if problem == "manual":
        data["active_entry"]["activity"] = "manual"
    elif problem == "missing":
        data["entries"].clear()
    elif problem == "ambiguous":
        data["entries"].append(dict(data["entries"][0]))
    elif problem == "duration":
        del data["entries"][0]["duration_minutes"]
    else:
        field = {"id": "id", "job": "job_id", "note": "note"}[problem]
        data["entries"][0][field] = "different"
    log_file = job_dir / "work" / "time-log.json"
    atomic_write_json(log_file, data)
    saved_log = log_file.read_bytes()
    sessions = list_work_sessions(job_dir)

    result = run_cli(workspace, "work", "finish", "WORK-0001", "--json", validation="forbidden")

    assert result.returncode == 1
    assert message in result.stderr
    assert not result.stdout
    assert log_file.read_bytes() == saved_log
    assert list_work_sessions(job_dir) == sessions


def test_finish_retries_without_old_validation_result(
    started_work: tuple[WorkspaceManager, Path],
) -> None:
    workspace, job_dir = started_work
    stopped = TimeTracker().stop_timer(job_dir, "JOB-001", note="Work session WORK-0001")
    result = run_cli(workspace, "work", "finish", "WORK-0001", "--json", validation="failed")
    assert result.returncode == 3, result.stderr
    session = json.loads(result.stdout)
    assert session["validation_summary"]["tests_failed"] == 1
    assert session["duration_minutes"] == round(4.5 + stopped.duration_minutes, 2)


def test_parallel_finish_retries_apply_time_once(
    started_work: tuple[WorkspaceManager, Path],
) -> None:
    workspace, job_dir = started_work
    args = ["work", "finish", "WORK-0001", "--json"]
    failed = run_cli(workspace, *args, scenario="fail-save")
    assert failed.returncode == 1
    tracker = TimeTracker()
    (stopped,) = tracker.get_time_log(job_dir, "JOB-001").entries

    with (
        ThreadPoolExecutor(max_workers=1) as reader,
        subprocess.Popen(
            [*cli_command(workspace, "pause-save", "forbidden"), *args],
            env=cli_environment(),
            cwd=Path(__file__).resolve().parents[1],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
        ) as first,
    ):
        try:
            assert first.stderr is not None
            assert reader.submit(first.stderr.readline).result(timeout=30).strip() == "READY"
            competing = run_cli(workspace, *args, validation="forbidden")
            assert competing.returncode == 1
            assert "already being finished" in competing.stderr
            output, error = first.communicate("continue\n", timeout=30)
        finally:
            if first.poll() is None:
                first.kill()
                first.wait()

    assert first.returncode == 0, error
    completed = json.loads(output)
    assert completed["status"] == "VERIFIED"
    assert completed["duration_minutes"] == round(4.5 + stopped.duration_minutes, 2)
    assert tracker.get_time_log(job_dir, "JOB-001").entries == [stopped]
