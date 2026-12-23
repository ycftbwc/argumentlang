"""Canonical argumentation-theory tests and brute-force reference cross-checks."""

from __future__ import annotations

import itertools
import random
import unittest

from dialectic.semantics import evaluate_dung
from tests.helpers import eval_text


def brute_force_dung(
    nodes: tuple[str, ...],
    defeats: tuple[tuple[str, str], ...],
) -> dict[str, set[tuple[str, ...]]]:
    """Independent reference enumerator over all subsets 2^N for small graphs."""
    node_set = set(nodes)
    attackers = {u: {a for a, t in defeats if t == u} for u in nodes}
    targets = {u: {t for a, t in defeats if a == u} for u in nodes}

    def is_conflict_free(s: set[str]) -> bool:
        return all((a, b) not in defeats for a in s for b in s)

    def defends(s: set[str], x: str) -> bool:
        for b in attackers[x]:
            if not any(c in s for c in attackers[b]):
                return False
        return True

    def is_admissible(s: set[str]) -> bool:
        return is_conflict_free(s) and all(defends(s, x) for x in s)

    def characteristic_f(s: set[str]) -> set[str]:
        return {x for x in node_set if defends(s, x)}

    def is_complete(s: set[str]) -> bool:
        return is_admissible(s) and characteristic_f(s) == s

    all_subsets = [
        set(comb)
        for r in range(len(nodes) + 1)
        for comb in itertools.combinations(sorted(nodes), r)
    ]

    completes = [s for s in all_subsets if is_complete(s)]
    g = set()
    while True:
        nxt = characteristic_f(g)
        if nxt == g:
            break
        g = nxt

    preferred = [
        s for s in completes if not any(s < other for other in completes)
    ]
    stable = [
        s
        for s in all_subsets
        if is_conflict_free(s) and (s | {t for u in s for t in targets[u]}) == node_set
    ]

    return {
        "grounded": {tuple(sorted(g))},
        "preferred": {tuple(sorted(s)) for s in preferred},
        "stable": {tuple(sorted(s)) for s in stable},
    }


class TestCanonicalSemantics(unittest.TestCase):
    def test_simple_chain_and_reinstatement(self) -> None:
        src = """
[P]: P holds.
- status: empirical
- source: s1
- confidence: 0.9

[Q]: Q holds.
- status: empirical
- source: s2
- confidence: 0.8

[R]: R holds.
- status: empirical
- source: s3
- confidence: 0.7

[A]: A holds.
[B]: B holds.
[C]: C holds.

### Rule: RA [defeasible]
- if: P
- then: A

### Rule: RB [defeasible]
- if: Q
- then: B

### Rule: RC [defeasible]
- if: R
- then: C

### Argument: ArgC
- therefore: C
- by: RC from R

### Argument: ArgB
- therefore: B
- by: RB from Q

### Argument: ArgA
- therefore: A
- by: RA from P

### Undercutter: U_B (against ArgC)
- therefore: B
- because: ArgB

### Undercutter: U_A (against U_B)
- therefore: A
- because: ArgA
"""
        for sem in ("grounded", "preferred", "stable"):
            res = eval_text(src, semantics=sem)  # type: ignore[arg-type]
            self.assertEqual(res.arg_standings["ArgA"], "IN")
            self.assertEqual(res.arg_standings["U_A"], "IN")
            self.assertEqual(res.arg_standings["U_B"], "OUT")
            self.assertEqual(res.arg_standings["ArgC"], "IN")
            self.assertEqual(res.claim_evaluations["C"].verdict, "DEFEASIBLY_JUSTIFIED")
            self.assertAlmostEqual(res.claim_evaluations["C"].confidence or 0.0, 0.7)

    def test_nixon_diamond_and_floating_conclusion(self) -> None:
        src = """
[Quaker]: Nixon is a Quaker.
- status: empirical
- source: bio
- confidence: 0.9

[Republican]: Nixon is a Republican.
- status: empirical
- source: bio
- confidence: 0.9

[Pacifist]: Nixon is a pacifist.
[ContestedOutcome]: Debate occurs.

### Rule: Q_Pac [defeasible]
- if: Quaker
- then: Pacifist

### Rule: R_Hawk [defeasible]
- if: Republican
- then: !Pacifist

### Rule: PosDeb [defeasible]
- if: Pacifist
- then: ContestedOutcome

### Rule: NegDeb [defeasible]
- if: !Pacifist
- then: ContestedOutcome

### Argument: ArgQ
- therefore: Pacifist
- by: Q_Pac from Quaker

### Argument: ArgR
- therefore: !Pacifist
- by: R_Hawk from Republican

### Argument: ArgC1
- therefore: ContestedOutcome
- by: PosDeb from ArgQ

### Argument: ArgC2
- therefore: ContestedOutcome
- by: NegDeb from ArgR
"""
        res_g = eval_text(src, semantics="grounded")
        self.assertEqual(res_g.claim_evaluations["Pacifist"].verdict, "CONTESTED")
        self.assertEqual(res_g.claim_evaluations["!Pacifist"].verdict, "CONTESTED")
        self.assertEqual(res_g.claim_evaluations["ContestedOutcome"].verdict, "CONTESTED")

        res_p_skep = eval_text(src, semantics="preferred", acceptance="skeptical")
        self.assertEqual(len(res_p_skep.extensions), 2)
        self.assertEqual(res_p_skep.claim_evaluations["Pacifist"].verdict, "CONTESTED")
        self.assertEqual(res_p_skep.claim_evaluations["ContestedOutcome"].verdict, "DEFEASIBLY_JUSTIFIED")

        res_p_cred = eval_text(src, semantics="preferred", acceptance="credulous")
        self.assertEqual(res_p_cred.claim_evaluations["Pacifist"].verdict, "DEFEASIBLY_JUSTIFIED")
        self.assertEqual(res_p_cred.claim_evaluations["!Pacifist"].verdict, "DEFEASIBLY_JUSTIFIED")

    def test_even_and_odd_attack_cycles(self) -> None:
        nodes4 = ("A", "B", "C", "D")
        edges4 = (("A", "B"), ("B", "C"), ("C", "D"), ("D", "A"))
        exts_g, st_g, _ = evaluate_dung(nodes4, edges4, "grounded", "skeptical")
        self.assertEqual(exts_g, ((),))
        self.assertTrue(all(v == "UNDECIDED" for v in st_g.values()))

        exts_p, st_p, _ = evaluate_dung(nodes4, edges4, "preferred", "skeptical")
        self.assertEqual(set(exts_p), {("A", "C"), ("B", "D")})
        self.assertTrue(all(v == "UNDECIDED" for v in st_p.values()))

        exts_s, _, no_stab4 = evaluate_dung(nodes4, edges4, "stable", "skeptical")
        self.assertFalse(no_stab4)
        self.assertEqual(set(exts_s), {("A", "C"), ("B", "D")})

        nodes3 = ("A", "B", "C")
        edges3 = (("A", "B"), ("B", "C"), ("C", "A"))
        exts_p3, st_p3, _ = evaluate_dung(nodes3, edges3, "preferred", "skeptical")
        self.assertEqual(exts_p3, ((),))
        self.assertTrue(all(v == "UNDECIDED" for v in st_p3.values()))

        exts_s3, st_s3, no_stab3 = evaluate_dung(nodes3, edges3, "stable", "skeptical")
        self.assertTrue(no_stab3)
        self.assertEqual(exts_s3, ())
        self.assertTrue(all(v == "UNDECIDED" for v in st_s3.values()))

    def test_odd_cycle_in_source_language(self) -> None:
        src = """
[A]: A holds.
- status: empirical
- source: s1

[B]: B holds.
- status: empirical
- source: s2

[C]: C holds.
- status: empirical
- source: s3

[OA]: OA holds.
[OB]: OB holds.
[OC]: OC holds.

### Rule: RA [defeasible]
- if: A
- then: OA

### Rule: RB [defeasible]
- if: B
- then: OB

### Rule: RC [defeasible]
- if: C
- then: OC

### Argument: ArgA
- therefore: OA
- by: RA from A

### Argument: ArgB
- therefore: OB
- by: RB from B

### Argument: ArgC
- therefore: OC
- by: RC from C

### Undercutter: U_AB (against ArgB)
- therefore: OA
- because: ArgA

### Undercutter: U_BC (against ArgC)
- therefore: OB
- because: ArgB

### Undercutter: U_CA (against ArgA)
- therefore: OC
- because: ArgC
"""
        res_s = eval_text(src, semantics="stable")
        self.assertTrue(res_s.no_stable_extensions)
        self.assertEqual(res_s.extensions, ())
        self.assertEqual(res_s.claim_evaluations["OA"].verdict, "CONTESTED")

    def test_preference_and_undercutter_priority_rules(self) -> None:
        src = """
[E1]: E1 holds.
- status: empirical
- source: s1
- confidence: 0.9

[E2]: E2 holds.
- status: empirical
- source: s2
- confidence: 0.9

[E3]: E3 holds.
- status: empirical
- source: s3
- confidence: 0.9

[C]: C holds.

### Rule: R1 [defeasible]
- if: E1
- then: C

### Rule: R2 [defeasible]
- if: E2
- then: !C

### Argument: A1
- therefore: C
- by: R1 from E1

### Argument: A2
- therefore: !C
- by: R2 from E2

> Prefer A1 over A2: A1 preferred

### Undercutter: U1 (against A1)
- reason: E3

> Prefer A1 over U1: Invalid attempt to override undercutter
"""
        res = eval_text(src)
        codes = [d.code for d in res.all_diagnostics()]
        self.assertIn("W_PREFERENCE_ON_UNDERCUT", codes)
        self.assertEqual(res.arg_standings["U1"], "IN")
        self.assertEqual(res.arg_standings["A1"], "OUT")
        self.assertEqual(res.arg_standings["A2"], "IN")
        self.assertEqual(res.claim_evaluations["!C"].verdict, "DEFEASIBLY_JUSTIFIED")
        self.assertEqual(res.claim_evaluations["C"].verdict, "DEFEATED")

    def test_strict_dominates_defeasible_and_strict_proven_conditions(self) -> None:
        src = """
[Ax]: Axiom holds.
- status: axiom

[Emp]: Empirical holds.
- status: empirical
- source: paper

[Target]: Target conclusion.

### Rule: SR [strict]
- if: Ax
- then: Target

### Rule: DR [defeasible]
- if: Emp
- then: !Target

### Argument: StrictA
- therefore: Target
- by: SR from Ax

### Argument: DefB
- therefore: !Target
- by: DR from Emp
"""
        res = eval_text(src)
        codes = [d.code for d in res.all_diagnostics()]
        self.assertIn("W_AXIOM_ATTACKED", codes)
        self.assertEqual(res.claim_evaluations["Target"].verdict, "STRICT_PROVEN")
        self.assertEqual(res.claim_evaluations["!Target"].verdict, "DEFEATED")

    def test_scheme_cq_undercut_and_reinstatement(self) -> None:
        src = """
> Type: Expert
> Entity alice: Expert

[Exp(e: Expert)]: {e} is expert.
[Says(e: Expert, p: Prop)]: {e} says {p}.
[Bias(e: Expert)]: {e} is biased.
[Discredit(e: Expert)]: Bias charge against {e} is refuted.
[Safe]: System is safe.

Premise [Exp(alice)]
- status: empirical
- source: CV
- confidence: 0.9

Premise [Says(alice, Safe)]
- status: empirical
- source: Talk
- confidence: 0.9

Premise [Bias(alice)]
- status: empirical
- source: Rumor
- confidence: 0.4

Premise [Discredit(alice)]
- status: empirical
- source: Independent audit
- confidence: 0.95

### Scheme: ExpOp(e: Expert, p: Prop) [defeasible]
- summary: Expert {e}
- premises:
  - Exp(e)
  - Says(e, p)
- conclusion: p
- critical questions:
  - NoBias: Bias(e) — Is {e} biased?

### Rule: RefuteBias(e: Expert) [defeasible]
- if: Discredit(e)
- then: !Bias(e)

### Argument: AliceSafe
- therefore: Safe
- by: ExpOp(alice, Safe) from Exp(alice), Says(alice, Safe)

### Argument: BiasArg
- therefore: Bias(alice)
- because: Bias(alice)

### Rebuttal: ClearBias (against BiasArg)
- therefore: !Bias(alice)
- by: RefuteBias(alice) from Discredit(alice)

> Prefer ClearBias over BiasArg: Audit outweighs rumor
"""
        res = eval_text(src)
        self.assertEqual(res.arg_standings["ClearBias"], "IN")
        self.assertEqual(res.arg_standings["BiasArg"], "OUT")
        self.assertEqual(res.arg_standings["AliceSafe"], "IN")
        self.assertEqual(res.claim_evaluations["Safe"].verdict, "DEFEASIBLY_JUSTIFIED")

    def test_contested_attacker_leaves_target_undecided_not_defeated(self) -> None:
        src = """
[Evidence]: Solid observation.
- status: empirical
- source: Study
- confidence: 0.9

[Exception]: Disputed counter-explanation.
- status: contested

[Thesis]: Main conclusion.

### Argument: MainArg
- therefore: [Thesis]
- because:
  - [Evidence]

### Undercutter: DisputedAttack (against MainArg)
- reason: [Exception]
"""
        for sem in ("grounded", "preferred", "stable"):
            res = eval_text(src, semantics=sem)  # type: ignore[arg-type]
            self.assertEqual(res.arg_standings["DisputedAttack"], "UNDECIDED")
            self.assertEqual(res.arg_standings["MainArg"], "UNDECIDED")
            self.assertEqual(res.claim_evaluations["Thesis"].verdict, "CONTESTED")

    def test_brute_force_cross_check_random_graphs(self) -> None:
        rng = random.Random(20261124)
        for trial in range(35):
            n = rng.randint(1, 8)
            nodes = tuple(f"N{i}" for i in range(n))
            edge_prob = rng.uniform(0.15, 0.55)
            defeats = tuple(
                sorted(
                    (nodes[i], nodes[j])
                    for i in range(n)
                    for j in range(n)
                    if rng.random() < edge_prob
                )
            )
            ref = brute_force_dung(nodes, defeats)

            for sem in ("grounded", "preferred", "stable"):
                exts, standings, no_stab = evaluate_dung(nodes, defeats, sem, "skeptical")  # type: ignore[arg-type]
                self.assertEqual(set(exts), ref[sem], f"Mismatch on trial={trial}, sem={sem}, defeats={defeats}")
                if sem == "stable":
                    self.assertEqual(no_stab, len(ref["stable"]) == 0)
                if exts:
                    for ext in exts:
                        es = set(ext)
                        for a in es:
                            for b in es:
                                self.assertNotIn((a, b), defeats)
                            for att_a, att_t in defeats:
                                if att_t == a:
                                    self.assertTrue(any((c, att_a) in defeats for c in es))
                    for u in nodes:
                        in_all = all(u in set(e) for e in exts)
                        if in_all:
                            self.assertEqual(standings[u], "IN")


if __name__ == "__main__":
    unittest.main()
