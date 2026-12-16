# ADR-0015: Salesforce CLI isolation, allow-list and tamper checks

- **Status:** Accepted
- **Date:** 2026-12-16

## Context
The product must run `sf` for agent validation, check-only deploys, agent tests and deployments, without ever executing
LLM-generated shell and without leaking tokens (CLAUDE.md §2). The CLI is a powerful, stateful tool that reads `~/.sf`.

## Decision
- **One place builds argv:** `integrations/salesforce/cli.py`. Each supported command has a builder with validated arguments
  (regexes for alias, api name, job id, API version, relative directory; bounded waits). There is no generic "run this string".
  Commands are executed with `shell=False`, a timeout, and a bounded, **redacted** output capture.
- **Per-job isolated workspace:** a fresh temp directory containing only the package files, with its own `HOME`/`USERPROFILE`
  (so CLI auth state never touches a developer's or another job's login), telemetry/auto-update/update-check disabled, deleted in a
  `finally` block. Paths inside packages are validated against traversal before being written.
- **Tokens never appear in argv, only in the environment** of the one login command (`sf org login access-token --no-prompt`,
  token via `SF_ACCESS_TOKEN`), and are not forwarded to later commands (the isolated HOME holds the session for the job's life).
  *The env-var name is from memory and UNVERIFIED against the installed CLI — confirm in M10.*
- **Tamper check before any org contact:** the worker re-reads the package from storage and recomputes the checksum
  (`read_verified_package` / `recompute_package`). A mismatch is `PACKAGE_TAMPERED` and the CLI is never started.
- **Live identity check before the CLI:** `runtime.establish` refreshes if needed and proves the credentials still belong to the
  connection's org id **and** environment type; otherwise `LIVE_ORG_MISMATCH` and nothing runs.
- The runner sits behind a `CliRunner` port; tests inject a `FakeCli` that records what the CLI could *see* (argv, env, cwd files).

## Consequences
- New CLI capabilities require a new builder plus tests asserting argv shape and secret handling.
- Flags used are those verified against `sf <cmd> --help` (2.152.14); anything else is listed as unverified in PROGRESS.md.
