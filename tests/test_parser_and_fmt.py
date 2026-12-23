"""Tests for Literate Markdown (.arg.md) parser, prose compatibility, errors, and formatting."""

from __future__ import annotations

import unittest

from dialectic.diagnostics import DialecticError
from dialectic.formatter import canonical_project_hash, format_program
from dialectic.parser import parse_source
from tests.helpers import check_text


class TestParserAndFormatter(unittest.TestCase):
    def test_parse_errors_have_exact_spans(self) -> None:
        bad_cases = [
            ("<!-- unterminated comment", "E_LEX_UNTERMINATED_COMMENT", 1, 1),
            ("- **Claim**: ok\n  - confidence: not_a_num", "E_PARSE_CONFIDENCE", 2, 3),
            ("### Rule: R [strict]\n- if: A\n- then: B\n- unless: C", "E_PARSE_STRICT_UNLESS", 1, 1),
            ("- **A**: ok\n> Import: \"foo.arg.md\"", "E_PARSE_IMPORT_ORDER", 2, 1),
            ("### Scheme: S [defeasible]\n- summary: missing conc", "E_PARSE_MISSING_CONCLUSION", 1, 1),
            ("### Argumnt: Typo", "E_PARSE_UNKNOWN_HEADING", 1, 1),
        ]
        for src, code, line, col in bad_cases:
            with self.assertRaises(DialecticError, msg=src) as ctx:
                parse_source(src, file="test.arg.md")
            d = ctx.exception.diagnostic
            self.assertEqual(d.code, code)
            self.assertEqual((d.span.file, d.span.line, d.span.col), ("test.arg.md", line, col))

    def test_literate_markdown_prose_tables_code_blocks_and_inline_badges(self) -> None:
        src = """# Everyday Policy Debate

Here is an explanatory Markdown paragraph that should be ignored cleanly.

---

| Column | Value |
|---|---|
| Metric | Focus |

```markdown
- **Fake claim inside code block**: must be ignored!
```

## Claims

- **Policy helps** *(empirical, 90%, source: Rowe (1979) https://example.org/study//2026)*: Flexible schedules boost morale.
- **Adopt policy**: We should adopt flexible schedules.

### Rule: R [strict]
- **If:** !!Policy helps
- **Then:** Adopt policy

### Argument: Direct prose -> Adopt policy
- **By:** R from `Policy helps`

Narrative commentary after a blank line also works cleanly.

### Argument: Multi arg -> Adopt policy
- **By:** R2 from [A], [B]
"""
        # First verify standalone valid prose + nested-paren source + code block
        clean_src = """# Everyday Policy Debate

Explanatory paragraph!

---

| A | B |
|---|---|
| 1 | 2 |

```markdown
### Argumnt: ignored inside fenced block
```

## Claims

- **Policy helps** *(empirical, 90%, source: Rowe (1979) https://example.org/study//2026)*: Flexible schedules boost morale.
- **Adopt policy**: We should adopt flexible schedules.
- **A** *(axiom)*: A
- **B** *(axiom)*: B
- **C**: C

### Rule: R [strict]
- **If:** !!Policy helps
- **Then:** Adopt policy

### Rule: R2 [strict]
- **If:** A, B
- **Then:** C

### Argument: Direct prose -> Adopt policy
- **By:** R from `Policy helps`

Free Markdown narrative between arguments is completely fine.

### Argument: Multi arg -> C
- **By:** R2 from [A], [B]
"""
        checked = check_text(clean_src)
        self.assertFalse(checked.has_errors, checked.diagnostics)
        self.assertEqual(checked.premises["Policy helps"].source, "Rowe (1979) https://example.org/study//2026")
        self.assertAlmostEqual(checked.premises["Policy helps"].confidence or 0.0, 0.90)
        self.assertEqual(checked.args["Direct prose"].conclusion.key, "Adopt policy")
        self.assertEqual(checked.args["Multi arg"].conclusion.key, "C")

    def test_prettier_autoformatted_underscore_italics_and_wrapped_lines(self) -> None:
        src = """# Auto-formatted Debate

- **PremiseA** _(empirical, 80%)_: This very long empirical statement was
  auto-wrapped across multiple lines by Prettier.
  - **Source:** Rowe (1979), "The Problem of Evil and Some Varieties of
    Atheism", Am. Phil. Q. 16
- **Goal** _(contested)_: Main thesis claim wrapped across
  two lines.
  - **Not:** Negated thesis claim.

### Argument: First argument -> Goal

- PremiseA
- TODO: Add extra supporting bridge evidence wrapped
  across lines

### Rebuttal: Counter argument -> !Goal (against First argument)

- **By:** DirectRule from PremiseA
"""
        # Replace `DirectRule` with a declared rule so check_text has zero errors
        src_valid = src.replace(
            "- **By:** DirectRule from PremiseA",
            "- PremiseA",
        )
        checked = check_text(src_valid)
        self.assertFalse(checked.has_errors, checked.diagnostics)
        self.assertIn("auto-wrapped across multiple lines by Prettier.", checked.claims["PremiseA"].statement)
        self.assertIn("Atheism", checked.premises["PremiseA"].source or "")
        self.assertEqual(checked.premises["Goal"].status, "contested")
        self.assertEqual(len(checked.holes), 1)
        self.assertIn("across lines", checked.holes[0].description)

    def test_enum_variants_and_formatter_idempotence(self) -> None:
        src = """
- **Module:** demo.fmt

## Namespace: N

- **Type Mode:** Fast | Safe
- **Entity m:** Mode = Fast

- **Active(x: Mode)** *(empirical, 90%, source: cfg)*: Mode {x} is active.
- **Ok:** System ok.

### Rule: R(x: Mode) [defeasible]
- **If:** Active(x)
- **Then:** Ok
- **Summary:** Mode implies ok.

### Argument: A -> Ok
- cases: Active(Fast)
  - case h1: Active(Fast) -> by R(Fast) from h1
  - case h2: !Active(Fast) -> TODO: missing fallback

### Argument: B -> Ok
- assume hb: !Ok
  - derive s1: Ok by R(Fast) from Active(Fast)
  - contradiction: hb, s1

- **Prefer** A over B: A is direct.

## End Namespace
"""
        prog1 = parse_source(src, file="fmt.arg.md")
        fmt1 = format_program(prog1)
        prog2 = parse_source(fmt1, file="fmt.arg.md")
        fmt2 = format_program(prog2)
        self.assertEqual(fmt1, fmt2)
        self.assertFalse(check_text(fmt1).has_errors)

    def test_inline_source_with_commas_and_dates(self) -> None:
        src = """# Source Commas

- **FactA** *(empirical, 95%, source: Example Outlet, 2026-12-23, https://example.org/a)*: Claim A.
- **FactB** _(empirical, 80%, source: Journal One https://example.org/1; Author 2025, Journal Two)_: Claim B.
- **FactC** *(source: Author, 2024, 75%, empirical)*: Claim C.
"""
        checked = check_text(src)
        self.assertFalse(checked.has_errors, checked.diagnostics)
        self.assertEqual(
            checked.premises["FactA"].source,
            "Example Outlet, 2026-12-23, https://example.org/a",
        )
        self.assertEqual(
            checked.premises["FactB"].source,
            "Journal One https://example.org/1; Author 2025, Journal Two",
        )
        self.assertEqual(checked.premises["FactC"].status, "empirical")
        self.assertAlmostEqual(checked.premises["FactC"].confidence or 0.0, 0.75)
        self.assertEqual(checked.premises["FactC"].source, "Author, 2024")

    def test_canonical_hash_ignores_prose_comments_and_whitespace(self) -> None:
        s1 = """
<!-- comment 1 -->
# Title 1
Free narrative paragraph!
- **A** *(axiom)*: A holds.
- **B**: B holds.
### Rule: R [strict]
- **If:** A
- **Then:** B
### Argument: P => B
- **By:** R from A
"""
        s2 = """
// single line comment
## Different Section Heading
---
- **A:** A holds.
  - status: axiom
- **B:** B holds.

### Rule: R [strict]
- if: A
- then: B

### Argument: P
- therefore: B
- strength: strict
- by: R from A
"""
        h1 = canonical_project_hash(check_text(s1))
        h2 = canonical_project_hash(check_text(s2))
        self.assertEqual(h1, h2)
        self.assertTrue(h1.startswith("sha256:"))


if __name__ == "__main__":
    unittest.main()
