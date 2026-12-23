"""End-to-end tests for .arg.md examples, SPEC.md quickstart, and CLI commands."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = [sys.executable, str(ROOT / "dialectic")]


def run_cli(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*CLI, *args],
        cwd=ROOT,
        text=True,
        capture_output=True,
        check=False,
    )


class TestExamplesAndCLI(unittest.TestCase):
    def test_everyday_remote_work_example(self) -> None:
        proc = run_cli("check", "examples/00_everyday_remote_work.arg.md", "--strict-warnings", "--format", "json")
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        data = json.loads(proc.stdout)
        self.assertFalse(data["has_errors"])
        claims = data["claims"]
        self.assertEqual(claims["Go remote"]["verdict"], "DEFEASIBLY_JUSTIFIED")
        self.assertAlmostEqual(claims["Go remote"]["confidence"], 0.85)
        self.assertEqual(claims["!Go remote"]["verdict"], "DEFEATED")
        self.assertEqual(claims["Two-year retention holds"]["verdict"], "INCOMPLETE")
        self.assertEqual(len(data["holes"]), 1)

    def test_tweety_intro_example(self) -> None:
        proc = run_cli("check", "examples/01_tweety_intro.arg.md", "--strict-warnings", "--format", "json")
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        data = json.loads(proc.stdout)
        self.assertEqual(data["schema_version"], "1.0.0")
        self.assertFalse(data["has_errors"])
        claims = data["claims"]
        self.assertEqual(claims["Mortal(socrates)"]["verdict"], "STRICT_PROVEN")
        self.assertEqual(claims["!CanFly(polly)"]["verdict"], "DEFEASIBLY_JUSTIFIED")
        self.assertEqual(claims["CanFly(polly)"]["verdict"], "DEFEATED")
        self.assertEqual(claims["CanFly(tweety)"]["verdict"], "DEFEATED")
        self.assertEqual(claims["SoakedFeathers(tweety)"]["verdict"], "DEFEASIBLY_JUSTIFIED")

    def test_distributed_tradeoffs_multifile_example(self) -> None:
        proc = run_cli(
            "check",
            "examples/02_distributed_tradeoffs/synthesis.arg.md",
            "--strict-warnings",
            "--format",
            "json",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
        data = json.loads(proc.stdout)
        self.assertFalse(data["has_errors"])
        claims = data["claims"]
        self.assertEqual(claims["Core.ChooseStrongConsistency(checkout)"]["verdict"], "DEFEASIBLY_JUSTIFIED")
        self.assertEqual(claims["Core.ChooseEventualConsistency(checkout)"]["verdict"], "DEFEATED")
        self.assertEqual(claims["!Core.TotalAvailability(checkout)"]["verdict"], "DEFEASIBLY_JUSTIFIED")
        self.assertEqual(claims["Core.NeedsConsensusOrCache(checkout)"]["verdict"], "DEFEASIBLY_JUSTIFIED")
        self.assertEqual(claims["Core.LowP99Latency(checkout)"]["verdict"], "DEFEATED")
        self.assertEqual(claims["Synthesis.DeployConsensusNow"]["verdict"], "INCOMPLETE")
        self.assertFalse(claims["Synthesis.DeployConsensusNow"]["confidence_valid"])
        self.assertGreaterEqual(len(data["holes"]), 1)

    def test_arg_tool_fallacies_and_audit(self) -> None:
        tool = ROOT / "skills" / "content-to-arg" / "scripts" / "arg_tool.py"
        for rel in (
            "examples/00_everyday_remote_work.arg.md",
            "examples/01_tweety_intro.arg.md",
            "examples/02_distributed_tradeoffs/synthesis.arg.md",
        ):
            proc = subprocess.run(
                [sys.executable, str(tool), "audit", rel],
                cwd=ROOT,
                text=True,
                capture_output=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            self.assertIn("PASS", proc.stdout)
            self.assertIn("Audit summary:", proc.stdout)

        fal = subprocess.run(
            [sys.executable, str(tool), "fallacies", "examples/01_tweety_intro.arg.md", "--strict"],
            cwd=ROOT,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(fal.returncode, 0, fal.stderr + fal.stdout)
        self.assertIn("No structural or epistemic fallacies autodetected", fal.stdout)

    def test_all_cli_subcommands(self) -> None:
        h = run_cli("holes", "examples/02_distributed_tradeoffs/synthesis.arg.md", "--format", "json")
        self.assertEqual(h.returncode, 0)
        hdata = json.loads(h.stdout)
        self.assertEqual(len(hdata["holes"]), 1)
        self.assertEqual(len(hdata["assumptions"]), 1)

        t = run_cli("trace", "examples/00_everyday_remote_work.arg.md", "Go remote")
        self.assertEqual(t.returncode, 0)
        self.assertIn("DEFEASIBLY_JUSTIFIED", t.stdout)
        self.assertIn("Productivity case", t.stdout)

        chk_txt = run_cli("check", "examples/00_everyday_remote_work.arg.md")
        self.assertEqual(chk_txt.returncode, 0)
        self.assertIn("=== TL;DR ===", chk_txt.stdout)
        self.assertIn("Bottom line:", chk_txt.stdout)

        t_bad = run_cli("trace", "examples/01_tweety_intro.arg.md", "NonExistent")
        self.assertEqual(t_bad.returncode, 2)

        gm = run_cli("graph", "examples/00_everyday_remote_work.arg.md", "--format", "mermaid")
        self.assertEqual(gm.returncode, 0)
        self.assertIn("flowchart TD", gm.stdout)

        gd = run_cli("graph", "examples/01_tweety_intro.arg.md", "--format", "dot")
        self.assertEqual(gd.returncode, 0)
        self.assertIn("digraph dialectic", gd.stdout)

        hs = run_cli("hash", "examples/01_tweety_intro.arg.md")
        self.assertEqual(hs.returncode, 0)
        self.assertTrue(hs.stdout.strip().startswith("sha256:"))

        fm = run_cli("fmt", "examples/00_everyday_remote_work.arg.md")
        self.assertEqual(fm.returncode, 0)
        self.assertIn("### Argument: Productivity case", fm.stdout)

    def test_spec_quickstart_snippet_runs_cleanly(self) -> None:
        quickstart = """# Should We Autoscale the API Server?

This file evaluates whether to trigger immediate autoscaling.

## Claims

- **High load** *(empirical, 94%, source: Prometheus cpu_usage_5m = 91%)*: API server CPU is above 80%.
- **Maintenance drain** *(empirical, 99%, source: Ops calendar #204)*: API server is in a scheduled drain window.
- **Scale up now**: We should autoscale the API server immediately.
  - **Not:** We should not autoscale the API server immediately.

## Debate

### Argument: Scale on high load -> `Scale up now`
- `High load`

### Undercutter: Drain window active (against `Scale on high load`)
- `Maintenance drain`
"""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "debate.arg.md"
            p.write_text(quickstart, encoding="utf-8")
            proc = run_cli("check", str(p), "--strict-warnings", "--format", "json")
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            data = json.loads(proc.stdout)
            self.assertEqual(data["claims"]["Scale up now"]["verdict"], "DEFEATED")

    def test_multi_premise_undercutter_and_multiple_todos(self) -> None:
        doc = """# Multi-Premise Undercutter & Multiple TODOs

## Claims

- **P1** *(conceded)*: First supporting premise.
- **P2** *(conceded)*: Second supporting premise.
- **U1** *(conceded)*: First exception premise.
- **U2** *(conceded)*: Second exception premise.
- **Target**: Conclusion claim.

### Argument: MainArg -> `Target`
- `P1`
- `P2`
- TODO: First gap to verify
- TODO: Second gap to verify

### Undercutter: BreakMain (against `MainArg`)
- `U1`
- `U2`
"""
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "multi.arg.md"
            p.write_text(doc, encoding="utf-8")
            proc = run_cli("check", str(p), "--strict-warnings", "--format", "json")
            self.assertEqual(proc.returncode, 0, proc.stderr + proc.stdout)
            data = json.loads(proc.stdout)
            self.assertFalse(data["has_errors"])
            self.assertEqual(len(data["holes"]), 2)
            self.assertEqual(data["claims"]["Target"]["verdict"], "INCOMPLETE")


if __name__ == "__main__":
    unittest.main()
