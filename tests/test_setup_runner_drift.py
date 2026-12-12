"""Drift guard: ci.yml inlines the script of the setup-runner composite action.

A reusable workflow cannot call a composite action of this repository by a
local path (it resolves against the caller), so ci.yml carries its own copy of
the step. Callers use the action for their own jobs. Both must install the same
tools under the same condition.
"""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
ACTION = ROOT / ".github" / "actions" / "setup-runner" / "action.yml"
STEP = "- name: Prepare the self-hosted runner"


def _steps(path: Path) -> list[tuple[str, list[str]]]:
    """Return (if-condition, script lines) for every copy of the step in a file."""
    lines = path.read_text(encoding="utf-8").splitlines()
    found: list[tuple[str, list[str]]] = []
    for start, line in enumerate(lines):
        if line.strip() != STEP:
            continue
        indent = len(line) - len(line.lstrip()) + 2
        condition = ""
        body: list[str] = []
        in_run = False
        for follower in lines[start + 1 :]:
            if follower.strip() and len(follower) - len(follower.lstrip()) < indent:
                break
            stripped = follower.strip()
            if in_run:
                body.append(follower[indent + 2 :])
            elif stripped.startswith("if: "):
                condition = stripped[4:]
            elif stripped == "run: |":
                in_run = True
        while body and body[-1] == "":
            body.pop()
        found.append((condition, body))
    return found


class SetupRunnerDriftTest(unittest.TestCase):
    def test_ci_workflow_copies_match_the_action(self) -> None:
        action = _steps(ACTION)
        self.assertEqual(len(action), 1)
        condition, script = action[0]
        self.assertEqual(condition, "runner.environment == 'self-hosted' && startsWith(runner.name, 'mindburn-ci-')")
        self.assertIn("sudo apt-get update --quiet", script)
        inlined = _steps(WORKFLOW)
        # make check and release readiness need the tools; the scan and the gate do not.
        # The workflow knows the requested runner; the action can only see the runner's name.
        self.assertEqual(len(inlined), 2)
        for copy in inlined:
            self.assertEqual(copy, (
                "contains(fromJSON('[\"mindburn-ci\",\"mindburn-ci-arm64\",\"mindburn-ci-amd64\"]'), inputs.check-runner)",
                script,
            ))

    def test_the_step_follows_runner_validation_in_make_check(self) -> None:
        check = WORKFLOW.read_text(encoding="utf-8").split("  check:\n", 1)[1].split("\n  release-readiness:\n", 1)[0]
        names = [line.strip()[len("- name: ") :] for line in check.splitlines() if line.startswith("      - name: ")]
        self.assertEqual(names[:3], ["Validate check runner", "Prepare the self-hosted runner", "Check out the repository"])


if __name__ == "__main__":
    unittest.main()
