# Dialectic `.arg.md` Syntax & Truth-Seeking Reference

Reference distilled from Dialectic `SPEC.md`, `parser.py`, `checker.py`, and `semantics.py`.

## 1. Claims, Premises, Contraries, and Statuses

```markdown
- **ShortId** *(empirical, 90%, source: Paper or Log #12)*: Positive statement text.
  - **Not:** Negated statement text (`!ShortId`).
- **BaselineId** *(conceded)*: Accepted baseline premise without external citation.
- **DisputedId** *(contested)*: Claim actively disputed by both sides.
- **UncheckedId** *(assumption)*: Unverified assumption (marks dependent args `INCOMPLETE`).
- **RuleOfThumb** *(axiom, source: Definition)*: Unassailable premise (`conf=1.0` default).
- **TargetDecision**: Conclusion claim to prove (status omitted or `claim`).
  - **Not:** Negation of `TargetDecision`.

- **Contrary:** OptionA vs OptionB — Mutually exclusive positive decisions.
```

### Valid Statuses (`VALID_STATUSES`)

| Status | Layer | Can win (`IN`)? | Needs `source:`? | Semantics & When to Use |
|---|---|---|---|---|
| `axiom` | Strict ($K_n$) | Yes (`STRICT_PROVEN` if only `[strict]` rules) | Optional | Unassailable definition or formal law; cannot be undermined. |
| `empirical` | Ordinary ($K_p$) | Yes (`DEFEASIBLY_JUSTIFIED`) | **Yes** (`W_MISSING_SOURCE` without it) | Measured data, observation, citation, survey, log. Can be undermined. |
| `conceded` | Ordinary ($K_p$) | Yes (`DEFEASIBLY_JUSTIFIED`) | Optional | Shared/accepted premise without formal source; still defeasible. |
| `contested` | Ordinary ($K_p$) | **No** (stays `CONTESTED`/`UNDECIDED` unless defended by a complete arg) | Optional | Disputed premise; Contested-Leaf Guard stops undefended args from defeating others. |
| `assumption` | Incomplete | **No** (`INCOMPLETE`, `conf=invalid`) | Optional | Unverified assumption; enters `dialectic holes`; cannot defeat complete args. |
| `hole` | Incomplete | **No** (`INCOMPLETE`) | Optional | Explicitly deferred claim; enters `Open Holes`. |
| `claim` *(or none)* | Goal/Target | Depends on proving arguments (`INCOMPLETE` if unargued) | No | Target conclusion or intermediate claim proven by rules/arguments. |

### Inline Badges & Metadata Bullets

- Inline badges accept `*(...)*`, `_(...)_`, or `(...)` with comma-separated tags in any order:
  - Status keyword (`empirical`, `conceded`, ...) or `status: ...`
  - Confidence (`85%`, `0.85`, `conf: 0.85`, `confidence: 85%`; must be in `[0.0, 1.0]`)
  - Citation (`source: ...`)
- Equivalent sub-bullets (4 or 2 spaces indent, NO tabs): `- **Statement:**`, `- **Not:**` (alias `- **Negation:**`), `- **Status:**`, `- **Source:**`, `- **Confidence:**`, `- **Contrary:**`.
- **Trap (`E_PARSE_DUPLICATE_FIELD`):** Never specify `status`, `confidence`, or `source` both inline `_(...)_` AND as a sub-bullet on the same claim.

## 2. Arguments, Rebuttals, Undercutters, Holes

```markdown
### Argument: ProCase -> `TargetDecision`
- `ShortId`
- `BaselineId`
- TODO: Verify missing edge case before finalizing

### Rebuttal: CounterCase -> !`TargetDecision` (against `ProCase`)
- `CounterPremise`

### Undercutter: LinkBreaker (against `CounterCase`)
- `ExceptionPremise`
```

- Arrows in headings: `->` (defeasible link, can be rebutted/undercut) vs `=>` (strict link; cannot be undercut -> `E_UNDERCUT_STRICT`).
- **Premise connection rule:** Every premise meant to support an argument MUST be listed in that argument's body (or passed in `- **By:** Rule(...) from ...`). A declared claim omitted from the `### Argument:` bullets does not contribute to its support, dependencies, or confidence.
- **Holes (`TODO:`):** `- TODO: <description>` inside an argument cleanly records a gap in `Open Holes` and prevents incomplete arguments from entering the defeat graph.

## 3. Preferences

```markdown
- **Prefer** ArgWinner over ArgLoser: Explicit epistemic or methodological reason.
```

- Resolves **Rebuttal** and **Undermine** conflicts (`Y > X` blocks `X` from defeating `Y`).
- **Important:** Preferences **cannot** block an **Undercutter** (`W_PREFERENCE_ON_UNDERCUT`); an active undercutter always defeats its target link.
- Avoid preference cycles (`E_PREFERENCE_CYCLE`) and positive support cycles (`E_SUPPORT_CYCLE`).

## 4. Rules, Walton Schemes, Case Splits, and RAA

### Named Rules & Walton Schemes

```markdown
### Rule: RuleName(x: Entity) [defeasible]
- **If:** PremA(x), PremB(x)
- **Then:** Result(x)
- **Unless:** Exception(x)
- **Summary:** Why {x} follows.

### Scheme: ExpertOpinion(e: Engineer, d: Domain, c: Prop) -> c
- **Premises:** HasExpertise(e, d), Asserts(e, c), InDomain(c, d)
- **Critical Questions:**
  - **BiasCheck** (BiasedSource(e)): Does {e} have a conflict of interest?
```

Use inside arguments via `- **By:** ExpertOpinion(alice, Security, PatchNow) from p1, p2, p3`.
For typed entities/enums: `- **Type:** Entity`, `- **Type Mode:** A | B`, `- **Entities (Entity):** alice, bob`.

### Case Splits (`cases`) & Proof by Contradiction (`assume`)

```markdown
### Argument: EitherWay -> SafeAction
- cases: RiskHigh
  - case hi: RiskHigh -> by MitigateRule from hi
  - case lo: !RiskHigh -> by NormalRule from lo

### Argument: ImpossibleState -> !FeatureOn
- assume h_on: FeatureOn
  - derive h_bad: !FeatureOn by ConflictRule from h_on
  - contradiction: h_on, h_bad
```

## 5. Markdown / Prettier Compatibility

- Plain prose paragraphs, `---` horizontal rules, Markdown tables, `<!-- comments -->`, `#` / `##` headings, and fenced code blocks are ignored as documentation unless they match directive headings (`### Argument:`, `### Rule:`, `### Scheme:`, `### Rebuttal:`, `### Undercutter:`, `## Namespace:`).
- Soft-wrapped bullet lines indented with spaces (as produced by Prettier / editor auto-format) are folded transparently by the parser; **never use tabs**.
- `dialectic check --strict-warnings <file>` promotes warnings (`W_MISSING_SOURCE`, `W_IMPLICIT_ASSUMPTION`, `W_PREFERENCE_ON_UNDERCUT`, `W_DEFEASIBLE_RAA`, `W_NEGATION_TEXT_CONFLICT`) to non-zero exit code `1`.
