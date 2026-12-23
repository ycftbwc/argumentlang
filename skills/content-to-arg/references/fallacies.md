# Fallacy Autodetection & Repair Guide (`.arg.md`)

Use both automated structural scanning (`arg_tool.py fallacies`) and semantic inspection below whenever converting content into, expanding, or auditing `.arg.md` files.

## 1. Automated Structural & Epistemic Fallacy Codes (`arg_tool.py fallacies`)

| Code | Severity | Fallacy / Defect | Exact `.arg.md` Repair |
|---|---|---|---|
| `F_CIRCULAR_SUPPORT` | `HIGH` | Circular reasoning / *Petitio Principii* (`E_SUPPORT_CYCLE` or claim concludes from itself) | Replace self-referential premise with independent evidence or intermediate `Rule` steps. |
| `F_PETITIO_LEXICAL` | `MEDIUM` | Begging the question via reworded restatement (single premise shares ≥80% content tokens with conclusion) | Supply a genuinely distinct empirical premise or bridge warrant (`conceded`/`empirical`) explaining *why*. |
| `F_AXIOM_ATTACKED` | `HIGH` | Unjustified dogmatism (`W_AXIOM_ATTACKED` — an `axiom` is actively challenged by a complete argument) | Downgrade the premise from `axiom` to `conceded` or `contested` so the dispute resolves dialectically. |
| `F_UNVERIFIED_AXIOM` | `LOW` | Contingency masquerading as `axiom` (no `source:` and no definitional phrasing on an `axiom`) | Use `axiom` only for definitions/hard constraints; cite definition or downgrade to `conceded`/`empirical`. |
| `F_STRICT_FALLIBLE_MIX` | `MEDIUM` | Overclaiming certainty (`=>` strict link resting on `empirical`/`conceded`/`contested` premises) | Change `=>` to defeasible `->` (unless intentionally modeling a hypothetical deductive claim). |
| `F_ORPHAN_PREMISE` | `MEDIUM` | Disconnected premise declared in Claims but never referenced in any Argument/Rebuttal/Undercutter/CQ | Wire `- PremiseId` into the relevant argument body (or remove if obsolete). |
| `F_ONE_SIDED_DEBATE` | `MEDIUM` | Confirmation bias / echo chamber (`DEFEASIBLY_JUSTIFIED` or `STRICT_PROVEN` with zero `Rebuttal`, `Undercutter`, or `Contrary` tests) | Steelman the strongest objection (`### Rebuttal:` or `### Undercutter:`) and test if the verdict survives. |
| `F_VAGUE_SOURCE` | `MEDIUM` | Unspecified authority (*Ad Verecundiam*, e.g. `source: Studies`, `Google`, `Experts`, `Research`) | Replace with author/year, report name, link, or concrete log ID; or downgrade to `assumption`. |
| `F_UNVERIFIED_EMPIRICAL` / `F_UNVERIFIED_SOURCE_TAG` | `MEDIUM`/`LOW` | `empirical` premise lacks `source:` (`W_MISSING_SOURCE`) or carries `[verify]`/`TODO` | Supply verified source citation or convert to `_(assumption)_`. |
| `F_VAGUE_PREFER` | `MEDIUM` | Arbitrary weighting (`Prefer A over B` has empty/trivial reason or targets an `Undercutter` via `W_PREFERENCE_ON_UNDERCUT`) | Write explicit methodological rationale comparing specificity/reliability, or drop `Prefer` so it stays `CONTESTED`. |
| `F_UNDOCUMENTED_CONTRARY` | `LOW` | Potential False Dilemma (`Contrary: A vs B` without explanatory statement why a 3rd option is excluded) | Add `— <why mutually exclusive>` or introduce explicit 3rd option / `Prefer`. |
| `F_OVERCONFIDENT_UNIVERSAL` | `LOW` | Hasty generalization (`all/every/always/never`) paired with `<90%` conf or weak/missing source | Narrow the quantifier (`most`, `typically`) or strengthen empirical backing. |
| `F_HOLLOW_VICTORY` | `INFO` | Claim won via one branch while sibling arguments for the same conclusion remain `INCOMPLETE` (`TODO`/`assumption`) | Flag caveat in TL;DR and resolve sibling holes before treating decision as settled. |

Also surfaced directly from Dialectic core diagnostics: `W_UNUSED_PREFERENCE`, `W_NEGATION_TEXT_CONFLICT`, `E_NEGATION_TEXT_CONFLICT`, `W_DEFEASIBLE_RAA`, `E_PREFERENCE_CYCLE`.

## 2. Semantic & Informal Fallacy Checklist (Agent Review)

Scan prose statements, premise-to-conclusion leaps, and counterarguments for patterns AST rules cannot see:

| Informal Fallacy | What to Look For | How to Model or Fix in `.arg.md` |
|---|---|---|
| **Strawman** | `Rebuttal` / `- **Not:**` attacks a distorted, extreme version of the opponent's claim. | Rewrite the target `Not:` or `Rebuttal` to attack the strongest formulation; add an `Undercutter` targeting the mischaracterization. |
| **False Dilemma** | Argument forces binary `A` vs `B` (`Contrary`) when `C` ("hybrid", "neither", "both") exists. | Remove false `Contrary`, declare third option `C`, or undercut the elimination step with `C`. |
| **Post Hoc / Correlation ≠ Causation** | "`A` happened before `B` (or correlates with `B`), therefore `A` causes `B`." | Split premise and causal bridge warrant, then add `### Undercutter: ConfounderOrCoincidence (against CausalArg)` or tag causal bridge `_(contested)_`. |
| **Hasty Generalization / Cherry-Picking** | Broad conclusion drawn from 1–2 anecdotes or selective subset of cases. | Add sample-size `Undercutter` (or `Scheme` `Critical Question: SampleRepresentative`) and lower confidence. |
| **Slippery Slope** | Unjustified chain `A -> B -> C -> Disaster` treated as inevitable without probabilities. | Break into explicit multi-step chain; tag unverified middle transitions with `- TODO:` or `_(assumption)_`. |
| **Appeal to Authority / Bandwagon** | "Famous person / majority says `X`, so `X` is true" ignoring domain fit or bias. | Model via `Scheme: ExpertOpinion` with `Critical Questions` (`BiasCheck`, `SpecialistSplit`). |
| **Ad Hominem / Tu Quoque** | Attacking speaker's motive/character/hypocrisy instead of premise truth or inference validity. | Separate speaker credibility (`BiasedSource` -> only valid as CQ trigger if bias affects data reliability) from ad hominem irrelevance; add `Undercutter` noting premise truth stands independently. |
| **Argument from Ignorance (*Ad Ignorantiam*)** | "`!X` isn't proven yet, therefore `X` is true" (or vice versa) without explicit burden-of-proof justification. | Mark implicit burden rule `_(assumption)_` instead of treating absence of evidence as verified `empirical` proof. |
| **Equivocation / Motte-and-Bailey** | Same word or `ClaimId` shifts between strict/modest sense in premise and grand/ambitious sense in conclusion. | Split into two distinct claims (`WeakSense`, `StrongSense`) and expose missing bridge premise with `- TODO:`. |
| **Survivorship Bias** | Inferring general success/safety while ignoring failures that dropped out of sample. | Add `### Undercutter: SurvivorshipSelection (against Arg)` citing denominator omission. |

## 3. Reporting Format

When fallacies are detected, report clearly:
1. **Fallacy Name** (`Code` if automated) and exact `file:line` or `Argument` name.
2. **Why It Fails Dialectically** (1 concise sentence).
3. **Recommended Fix / Model** — fix clear authoring defects before finishing, or add an explicit `Undercutter` / `Rebuttal` / `contested` tag when faithfully modeling source content.
