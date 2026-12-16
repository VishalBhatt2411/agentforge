"""The ONLY place that builds and runs Salesforce CLI commands (CLAUDE.md §2).

* argv is assembled here from *validated* values — never from LLM output, never through a shell.
* Each job gets an isolated workspace and an isolated ``HOME`` so credentials never touch a shared CLI keychain/config.
* The access token reaches the CLI only through the environment, never argv, and is dropped when the workspace is deleted.
* Flags used here were checked against ``sf <command> --help`` of CLI 2.152.14 (see docs/ARCHITECTURE.md §8).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, Protocol

from agentforge.core.config import get_settings
from agentforge.core.logging import redact
from agentforge.integrations.salesforce.hosts import validate_instance_url

TestLevel = Literal["NoTestRun", "RunLocalTests"]

_ALIAS = re.compile(r"^af_[0-9a-f]{12}$")
_API_NAME = re.compile(r"^[A-Za-z](?:[A-Za-z0-9]|_(?!_))*[A-Za-z0-9]$|^[A-Za-z]$")
_JOB_ID = re.compile(r"^[A-Za-z0-9]{15,18}$")
_VERSION = re.compile(r"^\d{2}\.0$")
_REL_DIR = re.compile(r"^[A-Za-z0-9_\-]+(?:/[A-Za-z0-9_\-]+)*$")
MAX_OUTPUT_CHARS = 200_000


class CliError(Exception):
    """The CLI could not be run safely or produced unusable output."""


@dataclass(frozen=True)
class CliResult:
    returncode: int
    stdout: str
    stderr: str
    timed_out: bool = False


class CliRunner(Protocol):
    def run(self, argv: list[str], *, cwd: Path, env: dict[str, str], timeout: float) -> CliResult: ...


class SubprocessRunner:
    def run(self, argv: list[str], *, cwd: Path, env: dict[str, str], timeout: float) -> CliResult:
        try:
            proc = subprocess.run(
                argv,
                cwd=cwd,
                env=env,
                capture_output=True,
                text=True,
                timeout=timeout,
                shell=False,
                check=False,
                encoding="utf-8",
                errors="replace",
            )
        except subprocess.TimeoutExpired as exc:
            return CliResult(-1, _text(exc.stdout), _text(exc.stderr), timed_out=True)
        except FileNotFoundError as exc:
            raise CliError("The Salesforce CLI (sf) is not installed or not on PATH.") from exc
        return CliResult(proc.returncode, proc.stdout[:MAX_OUTPUT_CHARS], proc.stderr[:MAX_OUTPUT_CHARS])


def _text(value: str | bytes | None) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else (value or "")


_runner: CliRunner | None = None


def set_runner(runner: CliRunner | None) -> None:
    """Test seam."""
    global _runner  # noqa: PLW0603
    _runner = runner


def get_runner() -> CliRunner:
    return _runner or SubprocessRunner()


# ───────────────────────── argv builders (allow-list) ─────────────────────────


def new_alias() -> str:
    return f"af_{uuid.uuid4().hex[:12]}"


def _alias(value: str) -> str:
    if not _ALIAS.fullmatch(value):
        raise CliError("invalid org alias")
    return value


def _api_name(value: str) -> str:
    if not _API_NAME.fullmatch(value) or len(value) > 80:
        raise CliError("invalid API name")
    return value


def _version(value: str) -> str:
    if not _VERSION.fullmatch(value):
        raise CliError("invalid API version")
    return value


def _job_id(value: str) -> str:
    if not _JOB_ID.fullmatch(value):
        raise CliError("invalid job id")
    return value


def _sf() -> list[str]:
    return [get_settings().sf_cli_path]


def login_access_token(*, instance_url: str, alias: str) -> list[str]:
    """Token is supplied via the ``SF_ACCESS_TOKEN`` environment variable (never argv)."""
    return [
        *_sf(),
        "org",
        "login",
        "access-token",
        "--instance-url",
        validate_instance_url(instance_url),
        "--alias",
        _alias(alias),
        "--no-prompt",
        "--json",
    ]


def agent_validate_bundle(*, alias: str, api_name: str, api_version: str) -> list[str]:
    return [
        *_sf(),
        "agent",
        "validate",
        "authoring-bundle",
        "--target-org",
        _alias(alias),
        "--api-name",
        _api_name(api_name),
        "--api-version",
        _version(api_version),
        "--json",
    ]


def deploy_validate(
    *, alias: str, source_dir: str, api_version: str, test_level: TestLevel, wait_minutes: int
) -> list[str]:
    if not _REL_DIR.fullmatch(source_dir) or not 1 <= wait_minutes <= 240:
        raise CliError("invalid deploy arguments")
    return [
        *_sf(),
        "project",
        "deploy",
        "validate",
        "--target-org",
        _alias(alias),
        "--source-dir",
        source_dir,
        "--api-version",
        _version(api_version),
        "--test-level",
        test_level,
        "--wait",
        str(wait_minutes),
        "--json",
    ]


def deploy_start(
    *,
    alias: str,
    source_dir: str,
    api_version: str,
    test_level: TestLevel,
    async_run: bool = True,
    wait_minutes: int = 30,
) -> list[str]:
    """Direct (non-production) deploy. ``--async`` returns the remote job id immediately so it can be persisted
    before anything long-running happens (crash-safe reconciliation)."""
    if not _REL_DIR.fullmatch(source_dir) or not 1 <= wait_minutes <= 240:
        raise CliError("invalid deploy arguments")
    return [
        *_sf(),
        "project",
        "deploy",
        "start",
        "--target-org",
        _alias(alias),
        "--source-dir",
        source_dir,
        "--api-version",
        _version(api_version),
        "--test-level",
        test_level,
        *(["--async"] if async_run else ["--wait", str(wait_minutes)]),
        "--json",
    ]


def deploy_quick(
    *, alias: str, job_id: str, api_version: str, wait_minutes: int = 30, async_run: bool = False
) -> list[str]:
    if not 1 <= wait_minutes <= 240:
        raise CliError("invalid wait")
    return [
        *_sf(),
        "project",
        "deploy",
        "quick",
        "--target-org",
        _alias(alias),
        "--job-id",
        _job_id(job_id),
        "--api-version",
        _version(api_version),
        *(["--async"] if async_run else ["--wait", str(wait_minutes)]),
        "--json",
    ]


def deploy_report(*, alias: str, job_id: str, wait_minutes: int | None = None) -> list[str]:
    if wait_minutes is not None and not 1 <= wait_minutes <= 240:
        raise CliError("invalid wait")
    return [
        *_sf(),
        "project",
        "deploy",
        "report",
        "--target-org",
        _alias(alias),
        "--job-id",
        _job_id(job_id),
        *(["--wait", str(wait_minutes)] if wait_minutes else []),
        "--json",
    ]


def agent_test_create(*, alias: str, api_name: str, spec_file: str, api_version: str) -> list[str]:
    if not re.fullmatch(r"[A-Za-z0-9_\-]+\.ya?ml", spec_file):
        raise CliError("invalid spec file name")
    return [
        *_sf(),
        "agent",
        "test",
        "create",
        "--target-org",
        _alias(alias),
        "--api-name",
        _api_name(api_name),
        "--spec",
        spec_file,
        "--api-version",
        _version(api_version),
        "--force-overwrite",
        "--json",
    ]


def agent_test_run(*, alias: str, api_name: str, api_version: str, wait_minutes: int) -> list[str]:
    if not 1 <= wait_minutes <= 120:
        raise CliError("invalid wait")
    return [
        *_sf(),
        "agent",
        "test",
        "run",
        "--target-org",
        _alias(alias),
        "--api-name",
        _api_name(api_name),
        "--api-version",
        _version(api_version),
        "--wait",
        str(wait_minutes),
        "--result-format",
        "json",
        "--json",
    ]


def cli_version() -> list[str]:
    return [*_sf(), "--version"]


# ───────────────────────── workspace & execution ─────────────────────────


@dataclass
class Workspace:
    root: Path
    home: Path
    project: Path
    alias: str = field(default_factory=new_alias)

    def env(self, *, access_token: str | None = None) -> dict[str, str]:
        base = {
            k: v
            for k, v in os.environ.items()
            if k.upper() in {"PATH", "SYSTEMROOT", "COMSPEC", "PATHEXT", "TEMP", "TMP", "LANG"}
        }
        base.update(
            {
                "HOME": str(self.home),
                "USERPROFILE": str(self.home),
                "XDG_CONFIG_HOME": str(self.home / ".config"),
                "SF_DISABLE_TELEMETRY": "true",
                "SF_AUTOUPDATE_DISABLE": "true",
                "SF_SKIP_NEW_VERSION_CHECK": "true",
                "SF_NO_PROMPT": "true",
                "NO_COLOR": "1",
                "SF_JSON_TO_STDOUT": "true",
            }
        )
        if access_token:
            base["SF_ACCESS_TOKEN"] = access_token
        return base


@contextmanager
def workspace(files: dict[str, bytes], *, extra: dict[str, bytes] | None = None) -> Iterator[Workspace]:
    """Materialise a package in a throw-away directory with an isolated HOME; always deleted on exit."""
    base = get_settings().cli_workspace_root
    root = Path(tempfile.mkdtemp(prefix="afws-", dir=base if base else None))
    try:
        home, project = root / "home", root / "project"
        home.mkdir()
        project.mkdir()
        for rel, data in {**files, **(extra or {})}.items():
            target = (project / rel).resolve()
            if project.resolve() not in target.parents:
                raise CliError(f"unsafe path in package: {rel}")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
        yield Workspace(root=root, home=home, project=project)
    finally:
        shutil.rmtree(root, ignore_errors=True)


@dataclass(frozen=True)
class CliOutcome:
    ok: bool
    status: int
    result: dict[str, Any]
    message: str
    raw_tail: str
    ambiguous: bool = False  # the command may have taken effect remotely although we got no usable answer


def run_json(
    ws: Workspace, argv: list[str], *, access_token: str | None = None, timeout: float | None = None
) -> CliOutcome:
    """Run one allow-listed command and parse its ``--json`` envelope. Output is redacted and truncated."""
    res = get_runner().run(
        argv,
        cwd=ws.project,
        env=ws.env(access_token=access_token),
        timeout=timeout or get_settings().sf_cli_timeout_seconds,
    )
    out, err = redact(res.stdout), redact(res.stderr)
    if res.timed_out:
        return CliOutcome(False, -1, {}, "The Salesforce CLI timed out.", (out + err)[-2000:], ambiguous=True)
    try:
        doc = json.loads(out)
    except ValueError:
        return CliOutcome(
            False,
            res.returncode or 1,
            {},
            "The Salesforce CLI returned unparseable output.",
            (out + err)[-2000:],
            ambiguous=True,
        )
    status = int(doc.get("status", res.returncode))
    result = doc.get("result") if isinstance(doc.get("result"), dict) else {}
    message = str(doc.get("message") or "")[:2000]
    return CliOutcome(status == 0 and res.returncode == 0, status, result, message, (out + err)[-2000:])
