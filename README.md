<img src="assets/icon.svg" width="64" height="64" alt="Dialectic icon">

# Dialectic (`argumentlang`)

A **Literate Markdown** language (`.arg.md`) and deterministic ASPIC+/Dung checker for structured, defeasible argumentation—readable and writable like ordinary Markdown while preserving full formal rigor.

## Quick Example (`debate.arg.md`)

```markdown
# Should Our Team Work Fully Remote?

## Claims

- **No commute** *(empirical, 92%, source: 2025 Employee Survey)*: Working remotely saves 5 hours/week.
- **Go remote**: The company should adopt a remote-first policy.
  - **Not:** The company should not adopt a remote-first policy.

### Argument: Productivity case -> `Go remote`
- `No commute`
- TODO: Collect 2-year retention benchmarks
```

## Quick Run (Zero Dependencies, Python 3.11+)

```bash
# Non-technical everyday policy debate
./dialectic check examples/00_everyday_remote_work.arg.md

# Classic strict vs. defeasible + rebuttal + undercutter example
./dialectic check examples/01_tweety_intro.arg.md

# Multi-file distributed systems debate (namespaces, schemes, cases, contradiction, holes)
./dialectic check examples/02_distributed_tradeoffs/synthesis.arg.md

# List open TODO holes and unverified assumptions
./dialectic holes examples/02_distributed_tradeoffs/synthesis.arg.md

# Trace dependencies, attackers, and minimal changes to flip a verdict
./dialectic trace examples/00_everyday_remote_work.arg.md "Go remote"

# Export the argumentation graph in Mermaid or Graphviz DOT
./dialectic graph examples/01_tweety_intro.arg.md --format mermaid

# Canonical .arg.md formatter and order-independent SHA-256 fingerprint
./dialectic fmt examples/00_everyday_remote_work.arg.md
./dialectic hash examples/02_distributed_tradeoffs/synthesis.arg.md
```

Optional editable install so `dialectic` is on your `PATH`:

```bash
pip install -e .
```

## Agent Skill: Turn Any Content into `.arg.md`

This repo ships a ready-to-use AI Agent Skill at [`skills/content-to-arg/`](skills/content-to-arg/) that turns **any type of content**—articles, papers, transcripts, debates, threads, meeting notes, or rough thoughts—into a verified, steelmanned `.arg.md` file with automatic fallacy detection.

### Install the Skill

Copy `skills/content-to-arg` into your agent's skills directory (for example, `~/.claude/skills/`, `~/.gemini/config/skills/`, or your project's `.agents/skills/`):

```bash
# Example (global install)
cp -r skills/content-to-arg ~/.agents/skills/content-to-arg

# Scan any .arg.md file or folder for structural & epistemic fallacies
python3 skills/content-to-arg/scripts/arg_tool.py fallacies examples/01_tweety_intro.arg.md
python3 skills/content-to-arg/scripts/arg_tool.py audit examples/02_distributed_tradeoffs/synthesis.arg.md
```

See:
- [`skills/content-to-arg/SKILL.md`](skills/content-to-arg/SKILL.md) — Workflow for turning any content into `.arg.md`.
- [`skills/content-to-arg/references/syntax-and-truth.md`](skills/content-to-arg/references/syntax-and-truth.md) — Compact syntax & epistemic status reference.
- [`skills/content-to-arg/references/fallacies.md`](skills/content-to-arg/references/fallacies.md) — Automated fallacy codes & informal fallacy repair guide.

## Documentation & Examples

- [**SPEC.md**](SPEC.md) — 5-minute quickstart, Literate Markdown grammar, static rules, formal ASPIC+/Dung semantics, verdict precedence, accuracy boundary, determinism guarantees, and JSON schema (`1.0.0`).
- [**DESIGN.md**](DESIGN.md) — Key engineering decisions, known limitations, and contributor guide.
- [**examples/00_everyday_remote_work.arg.md**](examples/00_everyday_remote_work.arg.md) — Everyday policy debate with zero coding syntax.
- [**examples/01_tweety_intro.arg.md**](examples/01_tweety_intro.arg.md) — Strict deduction, defeasible defaults, rebuttals, preferences, and undercutters.
- [**examples/02_distributed_tradeoffs/synthesis.arg.md**](examples/02_distributed_tradeoffs/synthesis.arg.md) — Multi-file engineering debate with namespaces, `ExpertOpinion` & `CostBenefit` schemes, critical questions, case splits, proof by contradiction, and unresolved holes.

## Running Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## License

[MIT](LICENSE)
