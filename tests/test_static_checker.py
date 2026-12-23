"""Tests for static checking, cycle detection, type/scheme errors, negation checks, and hole propagation."""

from __future__ import annotations

import unittest

from dialectic.diagnostics import DialecticError
from tests.helpers import check_text, eval_text


def _codes(checked) -> list[str]:
    return [d.code for d in checked.diagnostics]


class TestStaticChecker(unittest.TestCase):
    def test_unresolved_refs_arity_type_interp_and_fuzzy_hint(self) -> None:
        src = """
> Type: Person
> Type: City
> Entity alice: Person
> Entity paris: City

[LivesIn(p: Person, c: City)]: {p} lives in {unknown_var}.
[LivesIn(paris, alice)]
- status: empirical

[KnownClaim]: Known claim.

### Argument: A
- therefore: KnownClam
- because:
  - alice
"""
        checked = check_text(src)
        codes = set(_codes(checked))
        self.assertIn("E_UNKNOWN_INTERP_VAR", codes)
        self.assertIn("E_TYPE_MISMATCH", codes)
        self.assertIn("W_MISSING_SOURCE", codes)
        self.assertIn("E_UNRESOLVED_CLAIM", codes)
        unresolved = [d for d in checked.diagnostics if d.code == "E_UNRESOLVED_CLAIM" and "KnownClam" in d.message]
        self.assertTrue(unresolved and unresolved[0].hint and "KnownClaim" in unresolved[0].hint)

    def test_arity_and_scheme_premise_mismatch(self) -> None:
        src = """
> Type: X
> Entity x1: X

[P(a: X)]: {a} has P.
[Q(a: X)]: {a} has Q.
[R(a: X)]: {a} has R.

Premise [P(x1)]
- status: axiom

Premise [Q(x1)]
- status: axiom

### Scheme: S(a: X) [defeasible]
- summary: S on {a}.
- premises:
  - P(a)
  - Q(a)
- conclusion: R(a)

### Argument: BadCount
- therefore: R(x1)
- by: S(x1) from P(x1)

### Argument: BadPrem
- therefore: R(x1)
- by: S(x1) from P(x1), P(x1)

### Argument: BadConc
- therefore: Q(x1)
- by: S(x1) from P(x1), Q(x1)
"""
        checked = check_text(src)
        codes = _codes(checked)
        self.assertGreaterEqual(codes.count("E_SCHEME_PREMISE_MISMATCH"), 2)
        self.assertIn("E_CONCLUSION_MISMATCH", codes)

    def test_duplicate_definition_and_import_cycle(self) -> None:
        src_dup = """
[X]: one
[X]: two
"""
        checked = check_text(src_dup)
        self.assertIn("E_DUPLICATE_DEF", _codes(checked))

        with self.assertRaises(DialecticError) as ctx:
            check_text(
                '> Import: "a.arg"',
                extra_files={"a.arg": '> Import: "b.arg"', "b.arg": '> Import: "a.arg"'},
            )
        self.assertEqual(ctx.exception.diagnostic.code, "E_IMPORT_CYCLE")
        self.assertIn("a.arg -> b.arg -> a.arg", ctx.exception.diagnostic.message)

    def test_support_cycle_exact_loop_reported(self) -> None:
        src = """
[A]: A holds.
[B]: B holds.
[C]: C holds.

### Rule: R_AB [strict]
- if: A
- then: B

### Rule: R_BC [strict]
- if: B
- then: C

### Rule: R_CA [strict]
- if: C
- then: A

### Argument: ArgA
- therefore: A
- by: R_CA from C

### Argument: ArgB
- therefore: B
- by: R_AB from A

### Argument: ArgC
- therefore: C
- by: R_BC from B
"""
        checked = check_text(src)
        cyc_diags = [d for d in checked.diagnostics if d.code == "E_SUPPORT_CYCLE"]
        self.assertEqual(len(cyc_diags), 1)
        self.assertIn("ArgA -> ArgC -> ArgB -> ArgA", cyc_diags[0].message)

    def test_preference_cycle_and_type_mismatch(self) -> None:
        src = """
[P]: P holds.
- status: empirical
- source: s

[Q]: Q holds.
- status: empirical
- source: s

### Rule: R1 [defeasible]
- if: P
- then: Q

### Rule: R2 [defeasible]
- if: P
- then: !Q

### Argument: A
- therefore: Q
- by: R1 from P

### Argument: B
- therefore: !Q
- by: R2 from P

### Argument: C
- therefore: Q
- by: R1 from P

> Prefer A over B: 1
> Prefer B over C: 2
> Prefer C over A: 3
> Prefer A over R1: mixed
"""
        checked = check_text(src)
        codes = _codes(checked)
        self.assertIn("E_PREFERENCE_CYCLE", codes)
        self.assertIn("E_PREFERENCE_TYPE_MISMATCH", codes)

    def test_strict_contradiction_detected(self) -> None:
        src = """
[A]: A holds.
- status: axiom

[B]: B holds.
- status: axiom

[C]: C holds.

### Rule: R1 [strict]
- if: A
- then: C

### Rule: R2 [strict]
- if: B
- then: !C

### Argument: P1
- therefore: C
- by: R1 from A

### Argument: P2
- therefore: !C
- by: R2 from B
"""
        checked = check_text(src)
        self.assertIn("E_STRICT_CONTRADICTION", _codes(checked))

    def test_negation_text_consistency_guards(self) -> None:
        bad = """
[Safe]: The service is safe
- not: The service is safe

[Safe2]: It is not true that the system is safe
- not: The system is definitely not safe

[Alt1]: Deploy service X
[Alt2]: Deploy service X
> Contrary: Alt1 vs Alt2
"""
        checked = check_text(bad)
        codes = _codes(checked)
        self.assertIn("E_NEGATION_TEXT_CONFLICT", codes)
        self.assertIn("W_NEGATION_TEXT_CONFLICT", codes)

        good = """
[Safe]: The service is safe
- not: The service is not safe

[SafeMorph]: The service is safe
- not: The service is unsafe
"""
        checked_good = check_text(good)
        self.assertNotIn("E_NEGATION_TEXT_CONFLICT", _codes(checked_good))
        self.assertNotIn("W_NEGATION_TEXT_CONFLICT", _codes(checked_good))

    def test_undercut_strict_rejected_and_defeasible_raa_warned(self) -> None:
        src = """
[P]: P holds.
- status: axiom

[Q]: Q holds.
[Exc]: Exception holds.
- status: empirical
- source: obs

### Rule: R [strict]
- if: P
- then: Q

### Argument: StrictArg
- therefore: Q
- by: R from P

### Undercutter: BadU (against StrictArg)
- reason: Exc

[X]: X holds.
[Y]: Y holds.

### Rule: DefR [defeasible]
- if: !X
- then: Y

### Rule: DefR2 [defeasible]
- if: !X
- then: !Y

### Argument: RaaDef
- therefore: X
- because:
  - assume h: !X
    - derive a: Y by DefR from h
    - derive b: !Y by DefR2 from h
    - contradiction: a, b
"""
        checked = check_text(src)
        codes = _codes(checked)
        self.assertIn("E_UNDERCUT_STRICT", codes)
        self.assertIn("W_DEFEASIBLE_RAA", codes)

    def test_holes_and_assumptions_propagate_transitively_and_cannot_be_assumed_away(self) -> None:
        src = """
[Step 1]: Step 1 holds.
[Step 2]: Step 2 holds.
[Final]: Final conclusion.

### Rule: R12 [strict]
- if: [Step 1]
- then: [Step 2]

### Rule: R2F [strict]
- if: [Step 2]
- then: [Final]

### Argument: A1
- therefore: [Step 1]
- because:
  - [TODO: Missing lab measurement]

### Argument: A2
- therefore: [Step 2]
- by: R12 from [Step 1]

### Argument: AF
- therefore: [Final]
- by: R2F from [Step 2]

[Solid empirical claim]: Solid empirical claim.
- status: empirical
- source: RCT #42
- confidence: 0.90

### Argument: CompleteSolid
- therefore: [Solid empirical claim]
- because:
  - [Solid empirical claim]

### Rebuttal: WeakStub (against CompleteSolid)
- therefore: ![Solid empirical claim]
- because:
  - [TODO: find counterstudy]
"""
        res = eval_text(src)
        self.assertEqual(res.claim_evaluations["Final"].verdict, "INCOMPLETE")
        self.assertFalse(res.claim_evaluations["Final"].confidence_valid)
        self.assertIn("Missing lab measurement", " ".join(res.claim_evaluations["Final"].dependencies["holes"]))

        # CompleteSolid MUST remain DEFEASIBLY_JUSTIFIED despite WeakStub having a hole
        self.assertEqual(res.claim_evaluations["Solid empirical claim"].verdict, "DEFEASIBLY_JUSTIFIED")
        self.assertEqual(res.claim_evaluations["!Solid empirical claim"].verdict, "DEFEATED")
        self.assertIn("WeakStub", " ".join(res.claim_evaluations["Solid empirical claim"].what_would_flip))

    def test_aliased_import_and_contested_premise_degradation(self) -> None:
        shared = """
> Type: Env
> Entity prod: Env
[DisputedBase(e: Env)]: Base claim on {e} is disputed.
- status: contested
"""
        main = """
> Import: "shared.arg" as S
[Derived]: Derived conclusion.

### Rule: R [strict]
- if: S.DisputedBase(S.prod)
- then: Derived

### Argument: A
- therefore: Derived
- by: R from S.DisputedBase(S.prod)
"""
        res = eval_text(main, extra_files={"shared.arg": shared})
        self.assertFalse(res.has_errors())
        self.assertEqual(res.claim_evaluations["S.DisputedBase(S.prod)"].verdict, "CONTESTED")
        self.assertEqual(res.claim_evaluations["Derived"].verdict, "CONTESTED")
        self.assertFalse(res.claim_evaluations["Derived"].confidence_valid)


if __name__ == "__main__":
    unittest.main()
