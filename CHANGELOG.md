# Changelog

## Unreleased

### Added
- Handoff acceptance evidence preview and optional strict evidence matrix bind each requirement and acceptance criterion to an approved scope fingerprint, clean Git revision and supplied reviewer decision. Legacy checklists no longer imply verified evidence. No external report is fetched or independently attested.

### Fixed
- Scope check, work start and MCP scope analysis use the recorded approved requirements version, not unapproved draft edits. Explicit confirmation preserves a snapshot; contradictory or unreadable records require review.

## 0.2.2

### Fixed
- `doctor` now reports workspace initialization/access failures in text and JSON while retaining environment/tool diagnostics and marking unavailable state verification as incomplete (#4).
- Unhealthy `doctor --json` results now exit with code 1, matching the JSON envelope.
- Profitability distinguishes measured, estimated, and unknown AI costs. Unknown cost leaves profit and related metrics unavailable (#5).
- `work finish` returns exit code 3 after saving a `NEEDS_FIX` result (#6).
- Concurrent work starts for one job can no longer share a timer (#7).
- Retrying `work finish` after a failed session write recovers the recorded timer duration once (#8).

### Documentation & Testing

- Document the ai-dev commands and optional fallback. Test the installed wheel lifecycle on Windows and Ubuntu with pinned ai-dev 1.2.2 (#9).

## 0.2.1 — 2026-09-18

### Performance
- **Append-Only Timeline $O(1)$ Fast Path**: Implemented backward-seek on the last 8KB tail buffer of `events.jsonl` in `TimelineManager.record_event()`, eliminating $O(N)$ full-file JSON deserialization per event while maintaining an $O(N)$ resilient fallback scan with `max_seen` sequence recovery for corrupted or truncated records.
- **CLI Startup & Cold-Process Latency**: Deferred `filelock` import to dynamic execution inside `storage_lock()`, reducing cold startup time from ~480 ms to ~270 ms (-44%) for `--version`, `--help`, and read-only commands without impacting lock safety.
- **Workspace & Storage Scanning**: Replaced recursive `iterdir()` and `glob()` scans with streaming `os.scandir()` and lazy high-watermark ID counter synchronization, speeding up job lookups in 1,000-job workspaces by 9.6x (2.24 ms to 0.23 ms).
- **Archive Import & Packaging**: Implemented buffered single-pass streaming with in-flight SHA-256 hash calculation and pre-resolved path traversal checks, speeding up archive imports by up to 8.8x (1MB) and 3.5x (30MB).
- **Work Sessions, Bugs, and Scope Processing**: Replaced repetitive directory checks and regex-based ID parsing with direct slicing and streaming directory entries across `WorkManager`, `BugProcessor`, `ScopeChangeDetector`, and `TimeTracker`.
- **MCP Server Latency**: Eliminated duplicate workspace lookups in `get_job_status` tool handler (3.9 ms to 1.1 ms).
- **Benchmark & Profiling Suite**: Added reproducible benchmark harness (`benchmarks/run_benchmarks.py`), cProfile hotspot analyzer (`benchmarks/profile_hotspots.py`), and detailed performance reports (`BASELINE.md`, `OPTIMIZED.md`, `COMPARISON.md`, `PROFILE.md`).

### Reliability & Testing
- **Expanded Test Suite**: Added 27 new regression tests covering timeline backward-seek boundaries, corrupted JSONL recovery, archive streaming, and workspace scalability (241 passed, 1 skipped, 83.11% branch coverage).
- **Native Acceleration Analysis**: Thorough profiling demonstrated that filesystem I/O and synchronous durability flushes (`fsync` / `FlushFileBuffers`, accounting for 35–50% of write latency) dominate execution; native extensions (Rust/C) are not justified at this stage.


## 0.2.0 — 2026-09-17

### Added
- **Storage & Schema Compatibility**: Persistent schema versioning (`1.0`) across all models (`Job`, `WorkSession`, `BugReport`, `ScopeChangeItem`, `TimeLog`, `ProfitabilityReport`, `RequirementsSpec`) with `safe_read_json`, `IncompatibleSchemaError`, and `CorruptedStateError`.
- **Concurrency & Re-Entrancy**: Cross-process file locking with thread-local re-entrant lock tracking (`storage_lock`) resolving nested calls and Windows temporary path resolution issues.
- **Security & Secret Redaction**: Provider-agnostic credential masking in `packages/security/secrets.py` (OpenAI, Anthropic, OpenRouter, GitHub, database connection strings, private keys) and path traversal guards (`assert_safe_path`).
- **Standard CLI Output Contract**: Standard process exit codes (`0: SUCCESS`, `1: ERROR`, `2: USAGE`, `3: BLOCKED`), structured JSON response envelope with dual backward-compatible key access.
- **System Diagnostics**: `freelance doctor` command validating Python runtime, workspace permissions, Git availability, `ai-dev` engine version, and persistent state schema health.
- **Configuration Inspection**: `freelance config show` and `freelance config validate` commands.
- **Business Audit Timeline**: Append-only chronological timeline (`events.jsonl`) and `freelance history <JOB-ID>` CLI command.
- **Archive Portability & Safety**: `freelance export` and `freelance import` with SHA-256 manifest integrity and Tar/Zip Slip path traversal prevention.
- **Local Model Context Protocol (MCP) Server**: Local stdio JSON-RPC 2.0 server (`freelance mcp serve`) exposing 9 business workflow tools to Cursor and Claude Desktop with automated secret redaction.
- **Safe Mutation UX**: Interactive `--dry-run` simulation and `--explain` operational breakdowns across state-mutating commands.
- **Engineering Documentation**: Comprehensive documentation suite in `docs/` covering architecture, state format, `ai-dev` integration, CLI contract, security, recovery, and MCP server.
- **Automated Security Scanning**: GitHub Actions CodeQL analysis workflow (`.github/workflows/codeql.yml`).
- **Test Suite & Coverage**: Added 53 new tests (214 total passing tests) increasing branch coverage to 83.42% and raising enforcement threshold in `pyproject.toml` to 82%.


### Fixed
- **Timer Concurrency Testing**: Aligned timer concurrency tests with the single-active-session-per-job model (`TimeLog.active_entry` stores one active session per job, `start_timer()` returns existing active timer if running, `stop_timer()` closes current timer) and added parallel multi-job test coverage.
- **Benchmark Tolerances**: Adjusted scale benchmark assertions in `tests/test_benchmarks.py` to tolerate virtualized disk I/O latency under CI.
- **Gitleaks Secret Scanning**: Configured repository `.gitleaks.toml` allowlist and `.gitleaksignore` for controlled synthetic dummy tokens used in secret masking unit tests, preserving strict repository-wide secret detection.
- **Documentation & Relative Paths**: Replaced local file URLs in `README.md` with standard relative documentation links and added repository status badges (CI, CodeQL, PyPI, Python 3.11+, License). Removed local developer paths in audit reports.
- **Release Readiness & Tasks**: Updated `TODO.md` to reflect completed Trusted Publisher configuration and current project milestones.


## 0.1.1 — 2026-09-08

### Added

- Post-publish smoke test that installs the tagged release from the public PyPI index with bounded
  retries before creating the GitHub release.

### Fixed

- PyPI installation guidance now points to the published distribution.
- GitHub release creation now provides the repository explicitly when no checkout is present.

## 0.1.0 — 2026-09-08

### Added

- Automatic tag-based PyPI Trusted Publishing and GitHub release workflow.
- Installed-wheel smoke test, Gitleaks history scan, and full installed job-lifecycle CI test using
  the real `ai-dev-cli-tools` integration.
- Interprocess locks and durable atomic writes for job IDs, work IDs, timers, bugs, scope changes,
  configuration, and business records.
- Dedicated CLI modules for jobs, requirements, handoff, bugs, scope, tracking, and work sessions.
- Explicit architecture ownership boundary preventing duplicated repository analysis and telemetry.
- Repository-backed `freelance work` workflow with `start`, `status`, `finish`, `resume`, and `list`
  commands, resumable context fingerprints, scope linkage, timer integration, validation state, and
  provider-reported token/cost accounting.
- Atomic work-session persistence and regression coverage for the complete work lifecycle.
- Windows jobs in the Python 3.11-3.13 CI matrix.
- Client communication module (`packages/communication`) with `MessageGenerator` creating tailored client messages across all project lifecycle stages (`intake`, `quote`, `update`, `demo`, `delivery`, `reminder`, `scope-notice`) with multi-language support (Polish and English).
- Dynamic AI model pricing management and YAML persistence in `packages/ai_cost/pricing.py`.
- CLI commands `freelance message <JOB-ID> <STAGE>` and `freelance pricing`.
- Portfolio generator module (`packages/portfolio`) creating client case studies with optional anonymization and export to `portfolio/<JOB-ID>-case-study.md`.
- Estimator calibration & heuristic learning module (`packages/estimator/calibration.py`) computing historical quote-vs-actual multipliers and variance analysis.
- GitHub Actions continuous integration pipeline (`.github/workflows/ci.yml`) validating Python 3.11, 3.12, and 3.13 with Ruff, Mypy, and Pytest coverage.
- CLI commands `freelance portfolio <JOB-ID>` and `freelance calibrate`.
- Time tracking & profitability module (`packages/tracking`) with `TimeTracker` for recording work sessions, categorized activities, and durations in `work/time-log.json`.
- `ProfitabilityCalculator` for computing effective hourly rates, profit margins, AI tooling expenses, and quote vs actual variance in `analysis/profitability-report.md`.
- CLI commands `freelance timer start`, `freelance timer stop`, `freelance timer status`, `freelance timer log`, and `freelance stats`.
- Scope-change-detector module (`packages/scope`) for detecting scope creep against baseline requirements, classifying requests (`IN_SCOPE`, `MINOR_EXTENSION`, `OUT_OF_SCOPE`, `BREAKING_CHANGE`), and calculating extra hours, AI costs, and surcharges.
- Client proposal generator creating ready-to-send change order messages in `work/scope/CHANGE-XXX-proposal.md` and detailed technical assessments in `work/scope/CHANGE-XXX-analysis.md`.
- CLI commands `freelance scope check`, `freelance scope list`, `freelance scope show`, and `freelance scope snapshot`.
- Bug-report-to-reproduction module (`packages/bugs`) for deterministic issue parsing, automatic clarifying questions generator (`questions-for-client.md`), and standalone reproduction script generator (`repro.py`).
- Bug lifecycle state management (`REPORTED`, `NEEDS_INFO`, `REPRODUCED`, `FIX_IN_PROGRESS`, `FIXED`, `REGRESSION_TESTED`, `CLOSED`) and regression test linkage.
- CLI commands `freelance bug add`, `freelance bug list`, `freelance bug show`, `freelance bug status`, `freelance bug repro`, and `freelance bug test`.
- Client-handoff module (`packages/handoff`) providing automated Final Quality Gate checks (requirements completion, clean git working tree, code hygiene / debug code scan, secrets & API credentials detection, documentation validation, and technical tests runner).
- Client handoff package generator creating `handoff/` deliverables (`README_CLIENT.md`, `INSTALLATION.md`, `USER_GUIDE.md`, `CHANGELOG.md`, `TEST_REPORT.md`, `REQUIREMENTS.md`, and clean `release.zip` archive).
- CLI commands `freelance handoff <JOB-ID>` and `freelance finish <JOB-ID>` with support for `--force`, `--archive`, `--skip-technical`, and `--json`.
- Client-project-bootstrap module (`packages/bootstrap`) with 8 starter templates across Python (`python-cli`, `python-api`, `python-desktop`, `data-processing`, `automation-script`) and C# (`csharp-console`, `csharp-desktop`, `csharp-library`).
- Automatic project scaffolding with test frameworks, linter/typecheck configs, docs (`REQUIREMENTS.md`, `ACCEPTANCE.md`, `HANDOFF.md`), git initialization, and `ai-dev-cli-tools` integration.
- CLI commands `freelance templates`, `freelance bootstrap <TEMPLATE>`, and `freelance start <JOB-ID>`.
- Requirements-to-checklist module (`packages/requirements`) with `RequirementsSpec`, `RequirementItem`, and `AcceptanceCriterion` data models.
- Deterministic requirement extraction, section classification, and bidirectional Markdown synchronization (`client/requirements.md` <-> `work/checklist.md` <-> `analysis/requirements.json`).
- CLI command `freelance requirements` supporting text generation, file input, `--confirm`, `--changed`, `--check`, `--uncheck`, `--checklist`, and `--json`.
- Project intake backed by `ai-dev scan`, `map`, `check`, and `context build`.
- Structured AI-cost estimates with explicit assumptions and configurable pricing.
- Full quote calculation and JSON output for `analyze` and `estimate`.
- Integration tests for the MVP workflow and current `ai-dev` JSON contracts.

### Fixed

- `freelance finish` now persists the terminal `CLOSED` status it promises instead of leaving an
  archived job in `DELIVERED`.
- Installation documentation no longer claims an unpublished PyPI distribution is available.
- Caller-supplied in-memory workspace configurations no longer overwrite the user's global
  `~/.freelance/config.yaml` when creating a job.
- The development dependency set now installs `pytest-cov`, which is required by the CI coverage
  command.
- The optional `ai-dev` dependency now requires version 1.2.0 or newer, matching the `task` and
  telemetry APIs used by repository-backed work sessions.
- The handoff gate no longer reports a clean Git tree after a failed `git status`, no longer marks
  a run with zero technical checks as passed, and scans real dotenv files for credential patterns.
- Job metadata is written atomically, stale counters cannot silently reuse an existing `JOB-ID`, and
  updating archived jobs no longer creates an active duplicate.
- Handoff archives exclude dotenv secrets and symbolic links.
- Dependency counting normalizes requirement operators and duplicate constraints.
- Git scaffolding reports failed initialization, staging, or initial commit instead of a false success.
- Profitability reports prefer measured work-session AI costs over intake estimates.
- Intake no longer silently reports missing capabilities when `ai-dev` is unavailable.
- Repository maps use the current `file_count_scanned` field.
- PEP 621 dependencies are counted.
- Minimum technical prices are always rounded upward.
- `jobs --all` includes jobs stored under `finished`.

### Initial foundation

- Project foundation: `pyproject.toml`, repo structure, CI-ready layout.
- **freelance-workspace**: `Job` model with JSON persistence, `JOB-ID` generation, status tracking.
- **Common CLI**: `freelance job new`, `freelance jobs`, `freelance status <JOB-ID>`.
- User configuration via `~/.freelance/config.yaml`.
- Unit tests for workspace, storage, and CLI.
