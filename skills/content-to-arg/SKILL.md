---
name: content-to-arg
description: "Convert any content (articles, papers, transcripts, debates, threads, meeting notes, essays, or raw notes) into a checked Dialectic Literate Markdown (`.arg.md`) argument file with automatic fallacy detection."
---

# Content to `.arg.md` (`content-to-arg`)

Turn any piece of content—an essay, op-ed, news article, academic paper, podcast/video transcript, Reddit/HN thread, Slack/PR design debate, meeting notes, policy proposal, or rough brain dump—into a deterministic, steelmanned **Dialectic** (`.arg.md`) file with automatic structural and informal fallacy detection.

## Setup & CLI Discovery

Locate the Dialectic engine from the repo root, `PATH`, or `DIALECTIC_HOME`:
- **Checker CLI:** `./dialectic` (or `dialectic` if installed via `pip install -e .`)
- **Fallacy & audit helper:** `python3 <skill-dir>/scripts/arg_tool.py {list | show <file> | search "<kw>" | fallacies <file_or_dir> [--strict] | audit [dir]}`
- **References (read on demand):**
  - Full `.arg.md` syntax (`Rule`, `Scheme`, `cases`, `assume ... contradiction`): [references/syntax-and-truth.md](./references/syntax-and-truth.md)
  - Automated fallacy codes & informal fallacy -> Dialectic repair mapping: [references/fallacies.md](./references/fallacies.md)

## Content-to-Argument Workflow

### 1. Read & Decompose the Source
Extract the underlying reasoning structure before writing a single line of `.arg.md`:
- **Main question / thesis:** What decision, claim, or conclusion is being argued?
- **Explicit premises & evidence:** Data points, quotes, observations, definitions, rules. Keep exact attributions; never invent numbers, authors, or URLs.
- **Hidden bridge warrants:** Unstated assumptions connecting a premise to the conclusion (e.g., "correlation implies causation", "past trends continue"). Tag these honestly as `assumption` or `contested` rather than hiding them.
- **Counterarguments & caveats:** Objections mentioned in the source, *plus* the strongest missing counterargument (steelman).
- **Open gaps:** Facts that cannot be verified from the source -> `- TODO: ...` or `_(assumption)_`.

### 2. Author the `.arg.md` File
Create a lowercase ASCII-safe `<slug>.arg.md` (preserving the source's prose language):
- Use `# Title`, `## Claims`, `## Arguments`, `## Counterarguments`, and optional `## Preferences`.
- Tag every premise honestly using `VALID_STATUSES`:
  - `axiom`: Definitions, math/formal invariants, hard constraints (cannot be undermined).
  - `empirical`: Measured facts/data — **must** include a real, specific `source:` (and optional `%` or `0.xx`).
  - `conceded`: Shared baseline accepted by both sides without formal citation.
  - `contested`: Disputed claim actively challenged by the other side.
  - `assumption`: Unverified premise (puts dependent args in `INCOMPLETE` and `dialectic holes`).
  - `hole`: Explicitly deferred claim.
  - `claim` *(or untagged)*: Target conclusion or intermediate claim to evaluate (add optional `- **Not:** ...`).
- Wire **every** supporting premise inside its `### Argument:` / `### Rebuttal: ... (against ...)` / `### Undercutter: ... (against ...)` block.
- For mutually exclusive options, declare `- **Contrary:** OptionA vs OptionB — <why both cannot hold>`.
- Emit `- **Prefer** ArgA over ArgB: <methodological reason>` **only** when the source or methodology gives a substantive reason. Otherwise leave the dispute `CONTESTED`.
- For complex content (expert citations, multi-step rules, exhaustive cases, reductio ad absurdum), use `Scheme: ExpertOpinion`, `Rule:`, `cases:`, or `assume ... contradiction` from [references/syntax-and-truth.md](./references/syntax-and-truth.md).

### 3. Content-Type Tips
- **Articles / essays / op-eds:** Separate factual reporting (`empirical` + article section/citation) from editorial value judgments (`contested` or `assumption`).
- **Academic papers:** Model hypotheses and limitations as `contested`/`assumption` or `Critical Questions`; cite exact table/section/figure in `source:`.
- **Transcripts / podcasts / videos:** Include timestamps or speaker names in `source:`; strip rhetoric and ad hominem attacks while noting speaker bias only as a `Critical Question` when it affects data reliability.
- **Threads / debates (HN, Reddit, PRs, Slack):** Group duplicate replies under distinct `### Argument:` / `### Rebuttal:` / `### Undercutter:` blocks; steelman each position fairly instead of quoting weak phrasing.
- **Personal notes / decisions:** Capture unknowns as `- TODO:` bullets so `dialectic holes` becomes an actionable research checklist.

### 4. Automatic Fallacy Detection
Run both checks on every generated or edited `.arg.md` file:
1. **Deterministic scan:** `python3 <skill-dir>/scripts/arg_tool.py fallacies <file>` checks circular support, petitio restatements, attacked/unjustified axioms, strict links over fallible premises, orphan premises, one-sided echo chambers, vague sources, arbitrary `Prefer`, undocumented `Contrary`, universal overclaims, and hollow victories.
2. **Semantic scan:** Check prose against [references/fallacies.md](./references/fallacies.md) for informal fallacies (Strawman, False Dilemma, *Post Hoc* / Correlation ≠ Causation, Hasty Generalization / Cherry-Picking, Slippery Slope, Appeal to Authority / Bandwagon, Ad Hominem, *Ad Ignorantiam*, Equivocation / Motte-and-Bailey, Survivorship Bias).
3. **Model, don't erase:** Fix your own authoring defects immediately. When a fallacy comes from the *source content itself*, preserve the claim fairly and expose the flaw using an `Undercutter`, `Rebuttal`, `contested`, or `assumption` tag.

### 5. Verify & Report
Always run:
```bash
dialectic check --strict-warnings <file>
python3 <skill-dir>/scripts/arg_tool.py fallacies <file>
```
Then report concisely:
1. File path and `=== TL;DR ===` verdicts (with confidence/status).
2. Open holes (`dialectic holes <file>`) and key `assumption` / `contested` premises.
3. `what_would_flip` summary (what new evidence or change would flip the verdict).
4. Any detected fallacies (`[Severity] Fallacy @ location -> why -> Dialectic repair`).

## Epistemic & Formatting Rules
1. **Zero invented sources:** Every `empirical` claim requires a real, specific `source:` (`W_MISSING_SOURCE` / `F_VAGUE_SOURCE`).
2. **No hollow victories:** Never force `Prefer` without justification; keep unresolved disputes `CONTESTED` and unverified gaps `assumption`/`- TODO:`.
3. **Verify every verdict:** Never guess checker outputs—always run `dialectic check --strict-warnings` and `arg_tool.py fallacies`.
4. **Formatting:** Spaces only (no tabs); never mix inline `(source: ...)` with bullet `- **Source:** ...` (`E_PARSE_DUPLICATE_FIELD`).
