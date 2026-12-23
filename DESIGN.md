# Dialectic Design Notes

## 1. Key Design Decisions & Rationale

### Literate Markdown (`.arg.md`) Over Hidden Link Definitions or Code Braces
- **Choice**: `.arg.md` files use visible Markdown bullets (`- **Id** *(status, 80%, source: ...)*: statement`), compact arrow headings (`### Argument: Name -> Target`, `=>` for strict), direct reason bullets (`- Premise`, `- TODO: ...`), and allow free narrative Markdown prose, tables, dividers, and fenced code blocks.
- **Why**: CommonMark treats `[Id]: statement` at column 0 as an invisible link reference definition. Switching to bold bullet declarations and arrow headings makes `.arg.md` files render cleanly in GitHub, Obsidian, and VS Code while remaining effortless for non-technical writers and preserving 100% of formal features (`Type`, `Rule`, `Scheme`, `Critical Questions`, `cases`, `assume`/`contradiction`, `Namespace`, `Import`).

### Python 3.11+ Standard Library Only (`src/dialectic/`)
- **Choice**: Zero third-party runtime dependencies, frozen AST dataclasses, indentation-aware Literate Markdown parser, and pure stdlib evaluation.
- **Why**: Instant startup, zero package setup friction, and total isolation from external services or nondeterminism.

### Non-Firm Arguments Are Directly Rebuttable (Consistency Without Manual Transposition)
- **Choice**: Strict+firm arguments (only `strict` inferences + only `axiom` leaves) cannot be rebutted, while any fallible argument (containing a defeasible inference or ordinary premise anywhere in its chain) is rebuttable on its conclusion.
- **Why**: Real-world authors do not write manual transposed rules `!C => !B` alongside `B => C`. Allowing rebuttals on fallible conclusions preserves ASPIC+ direct consistency (never proving both $C$ and $\neg C$) without boilerplate.

### Incomplete & Contested Guards Prevent False Defeats
- **Choice**: Arguments containing unresolved `TODO` / `hole` items, `assumption`s, or unargued leaves are excluded from $\mathcal{R}$ so incomplete stubs cannot defeat complete arguments. Similarly, `contested_nodes` inside `evaluate_dung()` ensure arguments resting on `status: contested` premises remain `UNDECIDED` and cannot push attacked targets into `OUT`.
- **Why**: Upholds "Soundness over optimism" and protects against epistemic gaming across `grounded`, `preferred`, and `stable` semantics.

---

## 2. Known Limitations & Intentionally Out-of-Scope Features

1. **No Open-Domain First-Order Quantification ($\forall / \exists$)**: Rules and schemes are instantiated explicitly on ground terms rather than resolved via automated theorem proving.
2. **Bounded Sub-Argument Expansion**: Cartesian expansion of alternative sub-arguments for a shared intermediate claim is capped at 64 combinations per argument.
3. **Comment & Narrative Prose Stripping in `dialectic fmt`**: `fmt` formats from the AST into canonical `.arg.md`, which drops free prose paragraphs, comments, fenced code blocks, and non-declaration `#` section headings.
4. **Heuristic Negation Text Check**: Comparing `statement` vs `not`/`Contrary` text checks exact normalization and negation-word parity; subtle lexical antonyms are allowed without false positives.
5. **No Arithmetic/SMT Solving**: `Int` and `Float` are typed domain values, not algebraic inequality constraints.

---

## 3. Extending Dialectic Safely

- **Adding a New Dung Semantics (e.g., `semi-stable` or `ideal`)**:
  - Extend `SemanticsKind` in `src/dialectic/semantics.py` and `--semantics` in `src/dialectic/cli.py`, filter `complete_labelings` deterministically, and cross-check against `brute_force_dung` in `tests/test_semantics_canon.py`.
- **Adding a New Markdown Bullet or Directive**:
  - Add AST node in `src/dialectic/ast_nodes.py`, parse in `src/dialectic/parser.py`, check in `src/dialectic/checker.py`, and format in `src/dialectic/formatter.py` + `canonical_project_hash`.
- **Invariants to Never Violate**:
  1. Never iterate over `set` or unsorted dict keys when producing output, IDs, or hashes—always `sorted(...)`.
  2. Never upgrade a claim with a transitive `hole`, `assumption`, `contested` leaf, or `defeasible` step to `STRICT_PROVEN`.
  3. Always verify with `PYTHONPATH=src python3 -m unittest discover -s tests -v`.
