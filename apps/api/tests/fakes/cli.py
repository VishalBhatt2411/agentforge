"""A fake ``sf`` binary behind the CliRunner port. Records *what the CLI could see* at call time."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from agentforge.integrations.salesforce.cli import CliResult

FAKE_JOB_ID = "0AfFAKE000000001AAA"


def command_of(argv: list[str]) -> str:
    """The sub-command words before the first flag (``--version`` for the version probe)."""
    words: list[str] = []
    for a in argv[1:]:
        if a.startswith("-"):
            break
        words.append(a)
    return " ".join(words) or argv[1]


@dataclass
class Call:
    argv: list[str]
    cwd: Path
    cwd_files: list[str]
    env: dict[str, str]
    spec_yaml: str | None = None


@dataclass
class FakeCli:
    login_ok: bool = True
    agent_validate_ok: bool = True
    deploy_validate_ok: bool = True
    deploy_quick_ok: bool = True
    test_create_ok: bool = True
    test_results: dict[str, Any] | str | None = None  # None -> all pass; str -> raw (unparseable) stdout
    leak_token_in_output: str | None = None
    calls: list[Call] = field(default_factory=list)
    on_call: Any = None  # optional hook(argv) -> CliResult | None

    def run(self, argv: list[str], *, cwd: Path, env: dict[str, str], timeout: float) -> CliResult:
        files = (
            sorted(p.relative_to(cwd).as_posix() for p in cwd.rglob("*") if p.is_file())
            if cwd.exists()
            else []
        )
        spec = next(iter(cwd.glob("agentforge-tests.yaml")), None)
        self.calls.append(
            Call(list(argv), cwd, files, dict(env), spec.read_text(encoding="utf-8") if spec else None)
        )
        if self.on_call and (hooked := self.on_call(argv)) is not None:
            return hooked
        cmd = command_of(argv)
        if argv[1:] == ["--version"]:
            return CliResult(0, "@salesforce/cli/2.152.14 fake-os node-v22.0.0\n", "")
        if cmd.startswith("org login access-token"):
            return self._json(
                0 if self.login_ok else 1,
                {"username": "fake"} if self.login_ok else {},
                "" if self.login_ok else "Invalid access token",
            )
        if cmd.startswith("agent validate authoring-bundle"):
            return self._json(
                0 if self.agent_validate_ok else 1,
                {"success": True} if self.agent_validate_ok else {},
                "" if self.agent_validate_ok else "Agent Script: unexpected token at line 3",
            )
        if cmd.startswith("project deploy validate"):
            if self.deploy_validate_ok:
                return self._json(
                    0,
                    {
                        "id": FAKE_JOB_ID,
                        "status": "Succeeded",
                        "numberComponentsTotal": 2,
                        "numberComponentsDeployed": 2,
                        "numberComponentErrors": 0,
                    },
                )
            return self._json(
                1,
                {
                    "status": "Failed",
                    "numberComponentErrors": 1,
                    "details": {
                        "componentFailures": [
                            {
                                "fullName": "Sales_Copilot",
                                "componentType": "AiAuthoringBundle",
                                "problem": "Invalid topic reference",
                            }
                        ]
                    },
                },
                "Deploy failed",
            )
        if cmd.startswith("project deploy quick"):
            if self.deploy_quick_ok:
                return self._json(
                    0,
                    {
                        "id": "0AfQUICK00000001AAA",
                        "status": "Succeeded",
                        "numberComponentsTotal": 2,
                        "numberComponentsDeployed": 2,
                        "numberComponentErrors": 0,
                        "details": {
                            "componentSuccesses": [
                                {"fullName": "Sales_Copilot", "componentType": "AiAuthoringBundle"}
                            ]
                        },
                    },
                )
            return self._json(1, {"status": "Failed"}, "Quick deploy failed")
        if cmd.startswith("agent test create"):
            return self._json(
                0 if self.test_create_ok else 1,
                {"path": "x"} if self.test_create_ok else {},
                "" if self.test_create_ok else "create failed",
            )
        if cmd.startswith("agent test run"):
            if isinstance(self.test_results, str):
                return CliResult(0, self.test_results, "")
            body = self.test_results or {
                "runId": "4KBFAKE000000001",
                "status": "COMPLETED",
                "testCases": [
                    {
                        "testNumber": 1,
                        "status": "COMPLETED",
                        "inputs": {"utterance": "hi"},
                        "testResults": [{"name": "topic_sequence_match", "result": "PASS"}],
                    }
                ],
            }
            return self._json(0, body)
        return self._json(1, {}, f"unexpected command: {cmd}")

    def _json(self, status: int, result: dict[str, Any], message: str = "") -> CliResult:
        doc: dict[str, Any] = {"status": status, "result": result}
        if message:
            doc["message"] = message + (
                f" token={self.leak_token_in_output}" if self.leak_token_in_output else ""
            )
        return CliResult(0 if status == 0 else 1, json.dumps(doc), "")

    def commands(self) -> list[str]:
        return [command_of(c.argv) for c in self.calls]


_ = os
