"""Check concurrent starts through the CLI in separate processes."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from freelance_cli.config import Config
from packages.tracking.timer import TimeTracker
from packages.work.storage import list_work_sessions
from packages.workspace.manager import WorkspaceManager

# Synchronize at the ai-dev task boundary, after the original preflight checks.
# Everything else, including the Click entry point and persistence, is real.
CLI = """
import sys

from freelance_cli import cli, work_commands
from freelance_cli.config import Config
from packages.work.manager import WorkManager
from packages.workspace.manager import WorkspaceManager

workspace, paused = sys.argv[1:3]
manager = WorkspaceManager(Config(workspace_root=workspace))

def ai_dev(project, *arguments):
    if arguments == ("telemetry", "status"):
        return {"status": "success", "summary": {}}
    assert arguments[0] == "task"
    if paused == "yes":
        print("READY", file=sys.stderr, flush=True)
        assert sys.stdin.readline() == "continue\\n"
    return {"status": "success", "summary": {}}

cli._get_manager = lambda: manager
work_commands._work_manager = lambda: WorkManager(manager, ai_dev_runner=ai_dev)
cli.main(args=sys.argv[3:])
"""


@pytest.mark.parametrize("second_action", ["same_job", "different_job", "manual_timer"])
def test_concurrent_work_start(tmp_path: Path, second_action: str) -> None:
    workspace = WorkspaceManager(Config(workspace_root=str(tmp_path / "workspace")))
    for name in ("First", "Second"):
        repo = tmp_path / name
        repo.mkdir()
        workspace.create_job(client=name, description="Synthetic job", repository=str(repo))

    root = str(workspace.config.workspace_path)
    start = [sys.executable, "-c", CLI, root]
    first_args = ["work", "start", "JOB-001", "--task", "First task", "--json"]
    other_job = "JOB-002" if second_action == "different_job" else "JOB-001"
    if second_action == "manual_timer":
        second_args = ["timer", "start", other_job, "--activity", "manual"]
    else:
        second_args = ["work", "start", other_job, "--task", "Second task", "--json"]

    repo_root = Path(__file__).resolve().parents[1]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join((str(repo_root / "src"), str(repo_root))))
    with (
        ThreadPoolExecutor(max_workers=1) as reader,
        subprocess.Popen(
            [*start, "yes", *first_args],
            cwd=repo_root,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
        ) as first,
    ):
        try:
            assert first.stderr is not None
            assert reader.submit(first.stderr.readline).result(timeout=30).strip() == "READY"
            second = subprocess.run(
                [*start, "no", *second_args],
                cwd=repo_root,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
                check=False,
            )
            first_output, first_error = first.communicate("continue\n", timeout=30)
        finally:
            if first.poll() is None:
                first.kill()
                first.wait()

    first_dir = workspace.get_job_dir("JOB-001")
    assert first_dir is not None
    first_sessions = list_work_sessions(first_dir)
    timer = TimeTracker().get_time_log(first_dir, "JOB-001").active_entry
    assert timer is not None

    if second_action == "manual_timer":
        assert second.returncode == 0, second.stderr
        assert first.returncode == 1, first_output
        assert "already has active timer" in first_error
        assert first_sessions == []
        assert timer.activity == "manual"
        return

    assert first.returncode == 0, first_error
    assert len(first_sessions) == 1, (
        f"second exit={second.returncode}, persisted="
        f"{[(session.id, session.timer_entry_ids) for session in first_sessions]}, timer={timer.id}"
    )
    saved = first_sessions[0]
    assert saved.id == json.loads(first_output)["id"]
    assert saved.timer_entry_ids == [timer.id]
    assert timer.activity == "work: First task"

    if second_action == "same_job":
        assert second.returncode == 1, second.stdout
        assert "already starting a work session" in second.stderr
    else:
        assert second.returncode == 0, second.stderr
        second_dir = workspace.get_job_dir(other_job)
        assert second_dir is not None
        (second_session,) = list_work_sessions(second_dir)
        second_timer = TimeTracker().get_time_log(second_dir, other_job).active_entry
        assert second_timer is not None
        assert second_session.id == json.loads(second.stdout)["id"]
        assert second_session.id != saved.id
        assert second_session.timer_entry_ids == [second_timer.id]
        assert second_timer.activity == "work: Second task"
