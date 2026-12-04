# `ai-dev` integration

Install the optional engine with `pip install "freelance-dev-suite[ai-dev]"`.
The suite resolves the engine from `AI_DEV_EXECUTABLE`, then `ai-dev` on PATH,
then `python -m ai_dev_tools.cli` if the module is installed. Integrated calls
pass `--project <repository> --json` before the subcommand.

| Freelance command | Engine calls | Result |
| --- | --- | --- |
| `freelance analyze JOB-001 --check-mode fast --json` | `scan`, `map`, `check --mode fast --no-cache`, and `context build --max-chars 50000` (with `--task` when a description is present) | Saves `analysis/intake.json` and `analysis/ai-cost.json`. The default validation mode is `full`. |
| `freelance work start JOB-001 --task "Fix parser" --json` | `telemetry status`, then `task --task "Fix parser" --mode changed --profile implement --client generic` | Accepts engine status `success` or `partial`. Saves the work session and starts its timer. |
| `freelance work finish WORK-0001 --json` | `check --mode changed --no-cache` and `telemetry status` | Saves `VERIFIED` (exit 0) for successful validation or `NEEDS_FIX` (exit 3) otherwise. An execution error without a session result exits 1. |
| `freelance work resume WORK-0001 --json` | `task` with the same profile and client, plus `--ack-state` when a context fingerprint was saved | Resumes a `NEEDS_FIX` session. |
| `freelance handoff JOB-001 --json` | `check --no-cache` unless `--skip-technical` is set | Combines technical checks with the local requirements, Git, hygiene, secrets, and documentation checks. |

`freelance start` is the job bootstrap command. The repository-backed work
session starts with `freelance work start`.

## Running without the optional engine

Core commands such as `job new` and manual time tracking work without ai-dev.
`analyze` and `work start` report an execution error if the engine is missing.
Missing telemetry alone does not block a session. If a work session is already
active and validation cannot run because the engine is missing, `work finish`
records `NEEDS_FIX`.

The handoff technical check falls back to local `pytest -q` when there is a
`tests` directory and a `pyproject.toml`. Without that fixture it reports that
technical checks were skipped. A reported validation failure is a failed gate.
`freelance doctor` checks the PATH executable and its version against 1.2.0.
A missing executable appears as a warning.

## Installed-package verification

Run `python scripts/test_installed_package.py` after installing `build`. CI runs
it on Windows and Ubuntu at Python 3.12. It builds the suite wheel, tests the base
installation and fallback, then installs the ai-dev 1.2.2 wheel and exercises
the local job lifecycle with synthetic data.
