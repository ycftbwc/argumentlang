# Dialectic Language & Checker Specification (`v0.1.0`, Schema `1.0.0`)

**Dialectic** (`.arg.md` files; `.arg` also accepted) is a **Literate Markdown** language and deterministic ASPIC+/Dung checker for structured, rigorous, defeasible argumentation. Files render cleanly in any Markdown viewer (GitHub, Obsidian, VS Code) with free prose paragraphs, dividers, tables, and code blocks, while preserving full formal reasoning power.

---

## 1. 5-Minute Quickstart (Pure Markdown)

Save the following as `debate.arg.md`:

```markdown
# Should We Autoscale the API Server?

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
```

Run the checker (requires Python 3.11+ with zero external dependencies):

```bash
./dialectic check debate.arg.md
./dialectic trace debate.arg.md "Scale up now"
./dialectic holes debate.arg.md
./dialectic graph debate.arg.md --format mermaid
./dialectic check debate.arg.md --format json
```

What happens:
1. `Scale on high load` builds a defeasible argument for `Scale up now` from `High load`.
2. `Drain window active` **undercuts** `Scale on high load` using `Maintenance drain`—disabling the scaling warrant without needing to prove `!Scale up now`.
3. `Scale up now` receives verdict `DEFEATED`, with a concise `=== TL;DR ===` summary at the end of `check`.

---

## 2. Accuracy Boundary (What Verdicts Do and Do Not Mean)

> **CRITICAL BOUNDARY**: Dialectic checks **logical and dialectical consequence** relative to the declared premises, rules, argument schemes, contraries, preferences, and chosen argumentation semantics.
>
> - `STRICT_PROVEN` means: *given the axioms and strict rules declared in the file(s), the conclusion follows deductively with no unverified leaves, holes, or defeasible steps.* It does **not** certify that declared `axiom`s are true in the physical world.
> - `DEFEASIBLY_JUSTIFIED` means: *relative to the declared knowledge base, attacks, and preferences, at least one complete supporting argument is `IN` under the selected Dung semantics.* It does **not** verify external `source:` URLs or guarantee no unmodeled counterevidence exists outside the file.
> - `confidence` values are **conservative ordinal bounds** (`min` along an argument chain, `max` across winning arguments), never calibrated Bayesian probabilities, and are explicitly flagged invalid whenever holes, assumptions, or unresolved conflicts affect the claim.

---

## 3. Literate Markdown Syntax & Grammar (`.arg.md`)

### Markdown Compatibility Rules
- **Everything stays visible in Markdown**: Claims are bold bullet items (`- **Id** *(status, 80%)*: statement`), not hidden reference links.
- **Free Markdown prose**: Narrative paragraphs, horizontal rules (`---`), Markdown tables, fenced code blocks (```` ```...``` ````), HTML comments (`<!-- ... -->`), and section headings (`#`, `##`) are preserved cleanly as documentation.
- **Formatting tolerance**: Bold `**...**`, italics `*...*`, and inline code `` `...` `` around names or field keys (e.g., `- **Therefore:**` vs `- therefore:`) are normalized transparently. Confidence accepts decimals (`0.85`) or percentages (`85%`).
- **Indentation**: Spaces only (no tabs).

### Building Blocks

1. **Claims & Premises**:
   ```markdown
   - **NoGod** *(contested)*: No omnipotent, omniscient, perfectly good creator exists.
     - **Not:** Such a being exists.

   - **Evil** *(empirical, 80%)*: The world contains vast amounts of suffering.
     - **Source:** Rowe (1979), Am. Phil. Q. 16

   - **Human(x: Entity):** {x} is human.
   - **Premise `Human(socrates)`** *(axiom, source: Definition)*
   ```
   *(Supported statuses: `axiom`, `empirical`, `conceded`, `contested`, `assumption`, `hole`, `claim`.)*

2. **Arguments, Rebuttals, Undercutters**:
   - Compact arrow heading (`->` = defeasible, `=>` = strict):
     ```markdown
     ### Argument: Productivity case -> `Go remote`
     - `No commute`
     - `Higher focus`
     - TODO: Collect 2-year retention benchmarks
     ```
   - Or explicit bullet keys (`- **Therefore:**`, `- **Strength:**`, `- **Because:**`, `- **By:**`, `- **Unless:**`, `- **Confidence:**`).
   - Rebuttals (`### Rebuttal: Name -> !Claim (against Target)`) and Undercutters (`### Undercutter: Name (against Target)`).

3. **Structured Reasoning (`step`, `cases`, `assume ... contradiction`)**:
   ```markdown
   ### Argument: CAP theorem -> !TotalAvailability(checkout)
   - h_lin: Linearizable(checkout)
   - h_part: PartitionTolerant(checkout)
   - assume h_avail: TotalAvailability(checkout)
     - derive h_contra: !TotalAvailability(checkout) by CapRule(checkout) from h_lin, h_part
     - contradiction: h_avail, h_contra

   ### Argument: Either way -> NeedsCoordination(checkout)
   - cases: HighReadRatio(checkout)
     - case h1: HighReadRatio(checkout) -> by ReadRule(checkout) from h1
     - case h2: !HighReadRatio(checkout) -> by WriteRule(checkout) from h2
   ```

4. **Rules & Walton Argument Schemes**:
   ```markdown
   ### Rule: BirdsFly(x: Entity) [defeasible]
   - **If:** Bird(x)
   - **Then:** CanFly(x)
   - **Unless:** Penguin(x)

   ### Scheme: ExpertOpinion(e: Engineer, d: Domain, c: Prop) -> c
   - **Premises:** HasExpertise(e, d), Asserts(e, c), InDomain(c, d)
   - **Critical Questions:**
     - **BiasCheck** (BiasedSource(e)): Does {e} have a conflict of interest?
   ```
   *(Rules also support inline arrow syntax: `### Rule: BirdsFly(x: Entity): Bird(x) ~> CanFly(x)`.)*

5. **Preferences, Contraries, Types, Imports & Namespaces** (accepted as `- **Key:**` bullets or `> Key:` blockquotes):
   ```markdown
   - **Import:** core.arg.md as Core
   - **Type:** Service
   - **Type Mode:** Fast | Safe
   - **Entity checkout:** Service
   - **Entities (Entity):** socrates, polly, tweety
   - **Contrary:** ChooseStrong vs ChooseEventual — Mutually exclusive modes.
   - **Prefer** ArgA over ArgB: Explicit methodological justification.
   ## Namespace: MySection
   ...
   ## End Namespace
   ```

---

## 4. Static Rules & Validation

1. **Module & Import Resolution**: Relative paths resolve from the importing file (`.arg.md` or `.arg`). Diamond imports are deduplicated by `(resolved_path, alias)`. Circular imports produce `E_IMPORT_CYCLE` with the exact loop.
2. **Namespaces & Uniqueness**: Declarations under `## Namespace: N` and aliased imports `Import: "..." as N` receive dot-qualified names `N.Symbol`. Duplicate FQNs produce `E_DUPLICATE_DEF` linking both spans.
3. **Types & Parameters**: Built-in types (`Int`, `Float`, `Bool`, `String`, `Prop`) plus user `Type`s and enums. Every instantiation checks arity (`E_ARITY_MISMATCH`) and parameter types (`E_TYPE_MISMATCH`). Unresolved symbols emit `"Did you mean ...?"` hints when close matches exist.
4. **Scheme & Rule Application**: `- **By:** Name(args) from ...` verifies premise count, claim equality (`E_SCHEME_PREMISE_MISMATCH`), and conclusion equality (`E_CONCLUSION_MISMATCH`).
5. **Epistemic Hygiene**: Missing statements (`E_MISSING_STATEMENT`), unknown `{var}` interpolation (`E_UNKNOWN_INTERP_VAR`), out-of-range confidence (`E_INVALID_CONFIDENCE`), missing empirical sources (`W_MISSING_SOURCE`), negation/contrary text conflicts (`E_NEGATION_TEXT_CONFLICT` / `W_NEGATION_TEXT_CONFLICT`), undercutting strict steps (`E_UNDERCUT_STRICT`), and defeasible RAA warnings (`W_DEFEASIBLE_RAA`).
6. **Cycle & Contradiction Checks**: Positive support dependency cycles (`E_SUPPORT_CYCLE`), preference priority cycles (`E_PREFERENCE_CYCLE`), and contradictory axioms or strict+firm conclusions (`E_STRICT_CONTRADICTION`).
7. **Structural Validity vs. Dialectical Standing**: Independent `structural_status` (`VALID`, `INCOMPLETE`, `INVALID`) and `dialectical_standing` (`IN`, `OUT`, `UNDECIDED`, `NOT_EVALUATED`).

---

## 5. Formal Defeasible Argumentation Semantics

Dialectic implements a deterministic **ASPIC+ instantiation** mapped to **Dung Abstract Argumentation Frameworks**:

- **Knowledge Base Partition**: `axiom` ($K_n$, strict/unassailable), `empirical`/`conceded`/`contested` ($K_p$, fallible ordinary premises), and `hole`/`assumption`/unargued `claim` (incomplete leaves).
- **Completeness & Anti-Gaming**: Only complete arguments (zero transitive `hole`s, `assumption`s, or unargued leaves) enter the defeat graph $\mathcal{R}$, so incomplete stubs cannot defeat complete arguments. Holes and assumptions propagate transitively.
- **Attacks & Defeats**:
  1. **Undercut** (explicit `Undercutter` or triggered `unless` / scheme `Critical Questions`): **always defeats** regardless of preferences.
  2. **Rebut** (against non-`is_strict_firm` sub-argument conclusions): succeeds iff $\neg(Y' \succ X)$.
  3. **Undermine** (against ordinary $K_p$ premises): succeeds iff $\neg(\text{target}(Y, p) \succ X)$.
- **Preference Order ($\succ$)**: Strict+firm dominates fallible > transitive explicit argument preferences > transitive last-link rule/scheme preferences.
- **Contested-Leaf Guard**: Complete arguments using an undefended `status: contested` premise cannot enter `IN` (`UNDECIDED`), preventing unresolved disputes from defeating other arguments into `OUT`.
- **Dung Semantics**: `grounded` (default, unique fixed point), `preferred` (maximal complete labelings via SCC-ordered propagation), `stable` (complete labelings with non-contested `UNDEC` empty; reports `no_stable_extensions` if none exist). Supports `skeptical` (default, including **floating conclusions**) and `credulous` acceptance.

---

## 6. Claim Verdicts & Exact Precedence

1. **`STRICT_PROVEN`**: $\exists a \in \text{Complete}(c)$ `IN` with `a.is_strict_firm == true`, not tagged `contested`/`assumption`, zero static errors.
2. **`DEFEASIBLY_JUSTIFIED`**: Not `STRICT_PROVEN`, and under `skeptical`/`credulous` acceptance $\exists a \in \text{Complete}(c)$ accepted without contested-leaf clamp.
3. **`CONTESTED`**: Not justified above, and $\exists a \in \text{Complete}(c)$ `UNDECIDED`, or declared `contested` (not `OUT`), or a contrary claim is `CONTESTED`.
4. **`DEFEATED`**: None of the above, and either all complete args for $c$ are `OUT` or a contrary claim is `STRICT_PROVEN`/`DEFEASIBLY_JUSTIFIED`.
5. **`INCOMPLETE`**: None of the above (depends on `TODO`/holes, assumptions, or lacks support).

---

## 7. Determinism, `TL;DR`, & JSON Schema (`schema_version: "1.0.0"`)

The kernel has zero randomness, zero timestamps, zero network calls, and canonical sorting across all outputs. Reordering independent top-level declarations preserves `dialectic hash`, `dialectic graph`, and semantic verdicts byte-for-byte. `dialectic check` concludes with a deterministic `=== TL;DR ===` section summarizing verdict counts, main argued conclusions, and remaining blockers. `dialectic fmt` emits canonical `.arg.md` Markdown (stripping free prose/comments).

`dialectic check --format json` outputs:
```json
{
  "schema_version": "1.0.0",
  "entry": "synthesis.arg.md",
  "semantics": "grounded",
  "acceptance": "skeptical",
  "has_errors": false,
  "no_stable_extensions": false,
  "diagnostics": [{ "severity", "code", "message", "span", "hint", "related" }],
  "holes": [{ "arg", "step", "claim", "description", "location" }],
  "arguments": { "<inst_id>": { "id", "base_arg", "role", "conclusion", "structural_status", "dialectical_standing", "is_complete", "is_rule_strict", "is_firm", "is_strict_firm", "confidence", "confidence_valid", "sub_arguments", "leaves", "holes" } },
  "extensions": [["..."]],
  "attacks": [{ "attacker", "target", "target_subarg", "kind", "defeats", "blocked_by_preference", "decisive_preference", "reason" }],
  "claims": { "<claim_key>": { "claim", "statement", "structural_status", "verdict", "verdict_reason", "supporting_args", "incomplete_args", "attackers", "dependencies", "sources", "confidence", "confidence_valid", "confidence_warning", "untriggered_critical_questions", "what_would_flip" } }
}
```

---

## 8. CLI Reference

| Command | Purpose | Key Options |
|---|---|---|
| `dialectic check <file>` | Parse, check, evaluate verdicts & TL;DR | `--semantics grounded\|preferred\|stable`, `--acceptance skeptical\|credulous`, `--format text\|json`, `--strict-warnings` |
| `dialectic holes <file>` | List open holes, assumptions, contested premises | `--format text\|json` |
| `dialectic trace <file> <claim>` | Trace support, dependencies, attacks, and flip steps | `--semantics`, `--acceptance`, `--format text\|json` |
| `dialectic graph <file>` | Export attack/support graph | `--format mermaid\|dot\|json`, `--semantics`, `--acceptance` |
| `dialectic fmt <file>` | Canonical `.arg.md` formatter | `--check`, `--write` |
| `dialectic hash <file>` | Order-independent SHA-256 semantic fingerprint | `--format text\|json` |

Exit codes: `0` = success, `1` = `--strict-warnings` or `fmt --check` mismatch, `2` = syntax/static/file errors.
