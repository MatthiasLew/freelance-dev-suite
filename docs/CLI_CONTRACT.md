# Global CLI Output & Execution Contract

`freelance-dev-suite` follows a strict command-line interface contract ensuring reliability for interactive shell users, script automations, and AI agent orchestrators.

---

## 1. Standard Exit Codes

The CLI strictly maps command results to standard process exit codes:

| Exit Code | Constant | Meaning | Examples |
| :---: | :--- | :--- | :--- |
| `0` | `EXIT_SUCCESS` | Command completed successfully. | `freelance job new`, `freelance doctor` with all checks passed. |
| `1` | `EXIT_ERROR` | Runtime error, IO failure, state corruption, or internal exception. | File read failure, missing job directory, uncaught exception. |
| `2` | `EXIT_USAGE` | Invalid command syntax, missing required arguments, or unknown option. | Passed invalid flag, omitted required `--client`. |
| `3` | `EXIT_BLOCKED` | Command blocked by business rule, failed quality gate, or safety precondition. | Attempting `freelance handoff package` when tests fail, or starting work on finished job. |

---

For `freelance work finish`, the process exits with `0` for `VERIFIED`, `3` for a saved
`NEEDS_FIX` session, and `1` if the command fails to produce a session result
(for example, an unknown work ID). The same codes apply in text and JSON modes. A
`NEEDS_FIX` session remains available to `freelance work resume`.

If saving the final session fails after its timer stops, retry `work finish` with the
same work ID. The command reuses the recorded duration and saved validation result
when it can identify the completed timer by its ID, job, and work-session note.
For older interrupted sessions without a saved validation result, it validates
again. Missing or ambiguous timer records produce an execution error.

## 2. Structured JSON Output Envelope (`--json`)

Commands using the standard `--json` envelope emit a single JSON object on stdout:

```json
{
  "schema_version": "1.0",
  "command": "job new",
  "status": "success",
  "exit_code": 0,
  "data": {
    "job_id": "JOB-001",
    "client": "Acme Corp",
    "status": "INTAKE"
  },
  "errors": []
}
```

For compatibility, `work finish --json` emits the session object directly for
`VERIFIED` and `NEEDS_FIX`. Read the exit code from the process. If the command
fails to produce a session result, it reports the error on stderr as in text mode.

### Top-Level Envelope Fields:
- `schema_version`: Version of the CLI envelope contract (currently `"1.0"`).
- `command`: Canonical name of the command invoked.
- `status`: `"success"` or `"error"`.
- `exit_code`: Numeric status code matching the process exit code.
- `data`: Object containing command-specific payload.
- `errors`: List of error messages if command failed.

### Dual Backward Compatibility:
For seamless backward compatibility with existing tests and scripts expecting direct access to payload keys (e.g., `payload["job"]`), `format_json_envelope` mirrors keys from dictionary payloads directly into the root level of the JSON response while preserving all envelope fields.

---

## 3. Safe Mutation UX: `--dry-run` and `--explain`

All commands that mutate workspace state (`job new`, `start`, `bootstrap`, `finish`, `handoff package`) support previewing actions without modifying disk:

### `--dry-run`
Simulates command execution. Evaluates preconditions, calculates outputs, and reports what actions would occur without writing to disk or acquiring locks.
```bash
freelance start JOB-001 --dry-run
```

### `--explain`
Provides a detailed step-by-step technical explanation of the operations that the command will perform (e.g., files created, locks acquired, subcommands invoked, git branches touched).
```bash
freelance job new --client "Acme" --description "Auth system" --explain
```


## Acceptance evidence

`freelance handoff JOB-001 --evidence-preview --json` returns
`data.acceptance_evidence` and `data.template` without creating handoff files,
starting technical checks or changing the job status. Copy only `data.template`
to a JSON file outside the project tree. A missing `scope_sha256` or `revision`
means the binding is unavailable. The template contains every current REQ/AC ID;
fill each row with `method` (`manual` or `ai-dev-report`), a shareable `reference`,
`reviewer`, and explicit `decision` (`accepted` / `rejected`). Blank rows are not
accepted. The scope version and SHA-256 come from the current approved scope
(snapshot resolver, excluding checklist completion and bookkeeping timestamps).
The revision is the current exact Git root's clean HEAD.

`freelance handoff JOB-001 --acceptance-evidence evidence.json --json` checks
matching job, version, scope SHA-256 and revision, unique known IDs, completion
and explicit reviewer decisions. Missing, rejected, malformed or stale evidence
blocks packaging (exit 3) even with `--force`. It is checked before technical
checks and again afterwards if initially valid. A blocked request does not
replace an earlier package; that earlier package is not revalidated. The report
and TEST_REPORT.md distinguish `RECORDED_ACCEPTED`, `REJECTED` and `UNVERIFIED`.
The default legacy handoff continues to work, but reports an unverified evidence
matrix. Closing a job with the legacy `finish` command is unchanged.

Evidence is a user-supplied claim; the program does not fetch reports, validate
external URLs or attest test contents, reviewer identity or client consent. The
Git check does not attest ignored files, runtime dependencies, transient changes
or byte-level archive identity. `--skip-technical` still skips technical tests.
Only include references safe for the client-facing report; no evidence file is
uploaded or raw input copied into the package.
