"""Tests for determinism, repeat-run invariance, and shuffled declaration-order invariance."""

from __future__ import annotations

import json
import random
import unittest

from dialectic.formatter import canonical_project_hash
from dialectic.graph_export import export_dot, export_mermaid
from tests.helpers import eval_text


DECL_BLOCKS = [
    "> Type: Service",
    "> Entity api: Service",
    "[Up(s: Service)]: {s} is up.\n- status: empirical\n- source: mon\n- confidence: 0.95",
    "[Fast(s: Service)]: {s} is fast.\n- status: empirical\n- source: probe\n- confidence: 0.85",
    "[Deploy(s: Service)]: Deploy {s}.\n- not: Do not deploy {s}.",
    "[Freeze(s: Service)]: Freeze {s}.\n- status: empirical\n- source: ops\n- confidence: 0.9",
    "[Incident(s: Service)]: Active incident on {s}.\n- status: empirical\n- source: pager\n- confidence: 0.99",
    "### Rule: GoodToGo(s: Service) [defeasible]\n- if: Up(s), Fast(s)\n- then: Deploy(s)",
    "### Rule: FreezeBlocks(s: Service) [defeasible]\n- if: Freeze(s)\n- then: !Deploy(s)",
    "### Argument: ProDeploy\n- therefore: Deploy(api)\n- by: GoodToGo(api) from Up(api), Fast(api)",
    "### Rebuttal: ConDeploy (against ProDeploy)\n- therefore: !Deploy(api)\n- by: FreezeBlocks(api) from Freeze(api)",
    "### Undercutter: IncidentUndercut (against ConDeploy)\n- reason: Incident(api)",
    "> Prefer ConDeploy over ProDeploy: Safety freeze beats nominal metrics",
]


def _semantic_snapshot(src: str, sem: str) -> dict:
    res = eval_text(src, semantics=sem)  # type: ignore[arg-type]
    data = res.to_dict()
    return {
        "schema_version": data["schema_version"],
        "semantics": data["semantics"],
        "acceptance": data["acceptance"],
        "has_errors": data["has_errors"],
        "no_stable_extensions": data["no_stable_extensions"],
        "extensions": data["extensions"],
        "attacks": data["attacks"],
        "arguments": data["arguments"],
        "claims": {
            ck: {k: v for k, v in cval.items() if k != "sources"}
            for ck, cval in data["claims"].items()
        },
        "sources_no_loc": {
            ck: [(s["claim"], s["status"], s["source"]) for s in cval["sources"]]
            for ck, cval in data["claims"].items()
        },
        "mermaid": export_mermaid(res),
        "dot": export_dot(res),
        "hash": canonical_project_hash(res.checked),
    }


class TestDeterminism(unittest.TestCase):
    def test_repeat_runs_byte_identical(self) -> None:
        src = "\n\n".join(DECL_BLOCKS) + "\n"
        first_json = json.dumps(eval_text(src).to_dict(), sort_keys=True, indent=2)
        first_mermaid = export_mermaid(eval_text(src))
        first_dot = export_dot(eval_text(src))
        for _ in range(10):
            res = eval_text(src)
            self.assertEqual(json.dumps(res.to_dict(), sort_keys=True, indent=2), first_json)
            self.assertEqual(export_mermaid(res), first_mermaid)
            self.assertEqual(export_dot(res), first_dot)

    def test_shuffled_top_level_order_yields_identical_semantics_and_graphs(self) -> None:
        baseline_src = "\n\n".join(DECL_BLOCKS) + "\n"
        rng = random.Random(42)
        for sem in ("grounded", "preferred", "stable"):
            base_snap = _semantic_snapshot(baseline_src, sem)
            for _ in range(8):
                shuffled = list(DECL_BLOCKS)
                rng.shuffle(shuffled)
                shuf_src = "\n\n".join(shuffled) + "\n"
                shuf_snap = _semantic_snapshot(shuf_src, sem)
                self.assertEqual(shuf_snap, base_snap)


if __name__ == "__main__":
    unittest.main()
