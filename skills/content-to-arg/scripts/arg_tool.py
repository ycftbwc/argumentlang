#!/usr/bin/env python3
"""Portable helper CLI for inspecting, searching, fallacy-scanning, and auditing .arg.md files."""

from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path


def _bootstrap_dialectic(repo_override: str | None = None) -> None:
    """Ensure the `dialectic` Python package is importable without hardcoded paths."""
    try:
        import dialectic  # noqa: F401
        return
    except ImportError:
        pass

    candidates: list[Path] = []
    if repo_override:
        candidates.append(Path(repo_override).expanduser())
    env_home = os.environ.get("DIALECTIC_HOME")
    if env_home:
        candidates.append(Path(env_home).expanduser())
    # When invoked from inside the argumentlang repo: skills/content-to-arg/scripts/arg_tool.py
    candidates.append(Path(__file__).resolve().parents[3])
    candidates.append(Path.cwd())

    for root in candidates:
        src = root / "src"
        if (src / "dialectic").is_dir():
            sys.path.insert(0, str(src))
            return
        if (root / "dialectic").is_dir() and (root / "dialectic" / "__init__.py").is_file():
            sys.path.insert(0, str(root))
            return


# Early minimal parse for --repo before importing dialectic
def _peek_repo_flag(argv: list[str]) -> str | None:
    for i, tok in enumerate(argv):
        if tok == "--repo" and i + 1 < len(argv):
            return argv[i + 1]
        if tok.startswith("--repo="):
            return tok.split("=", 1)[1]
    return None


_bootstrap_dialectic(_peek_repo_flag(sys.argv[1:]))

try:
    from dialectic.ast_nodes import ArgDecl, ContraryDecl, NamespaceDecl
    from dialectic.checker import check_project
    from dialectic.diagnostics import DialecticError, Severity
    from dialectic.loader import load_project
    from dialectic.semantics import evaluate_project
except ImportError as exc:  # pragma: no cover
    print(
        "ERROR: Could not import 'dialectic'. Install it with `pip install -e .`, "
        "set DIALECTIC_HOME=/path/to/argumentlang, or pass --repo /path/to/argumentlang.",
        file=sys.stderr,
    )
    raise SystemExit(2) from exc

WORD_RE = re.compile(r"[^\W_]+", re.UNICODE)
STOP_TOKENS: frozenset[str] = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "because", "by", "for", "from",
        "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "with",
        "ve", "veya", "ile", "bir", "bu", "su", "o", "da", "de", "ki", "mi", "mu",
        "mı", "mü", "icin", "için", "gibi", "daha", "cok", "çok", "en", "olan", "olarak",
        "ise", "ama", "fakat", "ancak", "lakin", "her", "tum", "tüm", "olanlar",
    }
)
VAGUE_SOURCES: frozenset[str] = frozenset(
    {
        "arastirma", "araştırma", "arastirmalar", "araştırmalar", "study", "studies",
        "research", "internet", "google", "web", "wiki", "wikipedia", "bilim",
        "science", "uzmanlar", "experts", "people", "insanlar", "source", "kaynak",
        "unknown", "bilinmiyor", "common sense", "genel kultur", "genel kültür",
    }
)
VERIFY_MARKERS: tuple[str, ...] = ("[doğrulanacak]", "[dogrulanacak]", "[verify]", "todo", "tbd", "???")
VERIFY_MARKER_RE = re.compile(
    r"\[doğrulanacak\]|\[dogrulanacak\]|\[verify\]|\btodo\b|\btbd\b|\?\?\?",
    re.IGNORECASE | re.UNICODE,
)
UNIVERSAL_RE = re.compile(
    r"\b(all|every|always|never|none|everyone|nobody|impossible|"
    r"tamamı|tamami|herkes|hiç\s*kimse|hic\s*kimse|hiçbir|hicbir|asla|"
    r"kesinlikle|mutlaka|imkansız|imkansiz|daima)\b",
    re.IGNORECASE | re.UNICODE,
)
DEF_HINT_RE = re.compile(
    r"\b(tanım|tanim|tanımı|tanimi|defin|definition|defined|axiomatic|aksiyom|"
    r"gereği|geregi|kural|rule|sinir|sınır|limit|must not|cannot|en fazla|en az)\b|=",
    re.IGNORECASE | re.UNICODE,
)
TRIVIAL_PREFER_RE = re.compile(
    r"^(todo|tbd|better|stronger|wins|prefer|preferred|daha iyi|daha guclu|daha güçlü|ustun|üstün|\.{1,3})[.!]?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class FallacyFinding:
    severity: str  # HIGH | MEDIUM | LOW | INFO
    code: str
    name: str
    location: str
    target: str
    message: str
    fix: str

    def sort_key(self) -> tuple[int, str, str, str]:
        rank = {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "INFO": 3}.get(self.severity, 9)
        return (rank, self.location, self.code, self.target)


def _iter_arg_files(target: str | None = None, base_dir: Path | None = None) -> tuple[Path, list[Path]]:
    """Resolve a target file, directory, or substring into (root_dir, sorted_files)."""
    root = (base_dir or Path.cwd()).resolve()
    if target is not None:
        cand = Path(target).expanduser()
        if cand.is_file():
            resolved = cand.resolve()
            return resolved.parent, [resolved]
        if cand.is_dir():
            root = cand.resolve()
            files = sorted(
                set(root.rglob("*.arg.md")) | set(root.rglob("*.arg")),
                key=lambda p: p.relative_to(root).as_posix(),
            )
            return root, files

    if not root.exists():
        return root, []
    files = sorted(
        set(root.rglob("*.arg.md")) | set(root.rglob("*.arg")),
        key=lambda p: p.relative_to(root).as_posix(),
    )
    if target is None:
        return root, files

    rel_cand = root / target
    if rel_cand.is_file():
        return root, [rel_cand.resolve()]
    t_low = target.lower()
    matched = [
        p
        for p in files
        if t_low in p.name.lower() or t_low in p.relative_to(root).as_posix().lower()
    ]
    return root, matched


def _extract_title(path: Path) -> str:
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            s = line.strip()
            if s.startswith("# "):
                return s[2:].strip()
    except OSError:
        pass
    return path.stem


def _evaluate_file(path: Path) -> tuple[dict, str | None]:
    try:
        proj = load_project(str(path))
        checked = check_project(proj)
        result = evaluate_project(checked, semantics="grounded", acceptance="skeptical")
        diags = result.all_diagnostics()
        errors = [d for d in diags if d.severity == Severity.ERROR]
        warnings = [d for d in diags if d.severity == Severity.WARNING]
        counts: dict[str, int] = {}
        for ce in result.claim_evaluations.values():
            counts[ce.verdict] = counts.get(ce.verdict, 0) + 1
        assumptions = sorted(k for k, p in checked.premises.items() if p.status == "assumption")
        contested = sorted(k for k, p in checked.premises.items() if p.status == "contested")
        return {
            "checked": checked,
            "result": result,
            "errors": errors,
            "warnings": warnings,
            "counts": counts,
            "holes": sorted(checked.holes, key=lambda h: h.sort_key()),
            "assumptions": assumptions,
            "contested": contested,
        }, None
    except (DialecticError, OSError) as exc:
        return {}, str(exc)


def _content_tokens(text: str) -> set[str]:
    return {
        t.lower()
        for t in WORD_RE.findall(text)
        if len(t) > 2 and t.lower() not in STOP_TOKENS
    }


def _collect_ast_decls(decls: tuple, prefix: str = "") -> tuple[dict[str, ArgDecl], list[ContraryDecl]]:
    args_map: dict[str, ArgDecl] = {}
    contraries: list[ContraryDecl] = []
    for d in decls:
        if isinstance(d, NamespaceDecl):
            sub_ns = f"{prefix}.{d.name}" if prefix else d.name
            sa, sc = _collect_ast_decls(d.decls, sub_ns)
            args_map.update(sa)
            contraries.extend(sc)
        elif isinstance(d, ArgDecl):
            fqn = f"{prefix}.{d.name}" if prefix else d.name
            args_map[fqn] = d
        elif isinstance(d, ContraryDecl):
            contraries.append(d)
    return args_map, contraries


def _detect_fallacies(data: dict) -> list[FallacyFinding]:
    """Run deterministic structural, epistemic, and dialectical fallacy checks."""
    checked = data["checked"]
    result = data["result"]
    findings: list[FallacyFinding] = []
    diags = result.all_diagnostics()
    entry_name = Path(checked.project.entry_path).name

    raw_args_map: dict[str, ArgDecl] = {}
    contrary_decls: list[ContraryDecl] = []
    for mod in checked.project.modules.values():
        base_ns = mod.alias or ""
        sa, sc = _collect_ast_decls(mod.program.decls, base_ns)
        raw_args_map.update(sa)
        contrary_decls.extend(sc)

    cq_trigger_keys: set[str] = set()
    for a in checked.args.values():
        for ds in a.defeasible_steps:
            for _tn, tgc, _tq in ds.triggers:
                cq_trigger_keys.add(tgc.key)

    diag_map = {
        "E_SUPPORT_CYCLE": ("HIGH", "F_CIRCULAR_SUPPORT", "Circular Reasoning / Petitio Principii",
                            "Break the support cycle with independent premises or non-circular derivations."),
        "E_PREFERENCE_CYCLE": ("HIGH", "F_PREFERENCE_CYCLE", "Circular Preference Order",
                               "Remove or reverse one Prefer rule to make priority strict/acyclic."),
        "W_AXIOM_ATTACKED": ("HIGH", "F_AXIOM_ATTACKED", "Dogmatic Axiom Attacked",
                             "Downgrade attacked axiom to 'conceded' or 'contested' so the dispute resolves openly."),
        "W_PREFERENCE_ON_UNDERCUT": ("MEDIUM", "F_PREFERENCE_MISUSE", "Preference Cannot Block Undercut",
                                     "Remove Prefer over the Undercutter or rebut the Undercutter's premises instead."),
        "W_UNUSED_PREFERENCE": ("LOW", "F_UNUSED_PREFERENCE", "Ineffective Preference",
                                "Check argument names or remove Prefer if arguments do not directly conflict."),
        "W_DEFEASIBLE_RAA": ("LOW", "F_DEFEASIBLE_RAA", "Defeasible Proof-by-Contradiction",
                             "Use strict rules inside assume/contradiction, or justify defeasibly without RAA."),
        "E_NEGATION_TEXT_CONFLICT": ("HIGH", "F_NEGATION_EQUIVOCATION", "Self-Contradictory Negation Text",
                                     "Rewrite '- **Not:**' to genuinely negate the positive claim."),
        "W_NEGATION_TEXT_CONFLICT": ("MEDIUM", "F_NEGATION_EQUIVOCATION", "Ambiguous Negation Polarity",
                                     "Verify positive statement and '- **Not:**' clearly oppose each other."),
    }
    for d in diags:
        if d.code in diag_map:
            sev, fcode, fname, fix = diag_map[d.code]
            findings.append(FallacyFinding(sev, fcode, fname, d.span.format_prefix(), d.code, d.message, fix))

    for afqn in sorted(checked.args):
        arg = checked.args[afqn]
        loc = arg.span.format_prefix()
        raw_decl = raw_args_map.get(afqn)
        if arg.conclusion is not None:
            ck = arg.conclusion.key
            is_undercut_shorthand = arg.role == "undercut" and arg.leaves == (ck,)
            is_cq_wrapper = ck in cq_trigger_keys and arg.leaves == (ck,) and ck in checked.premises
            if not is_undercut_shorthand and not is_cq_wrapper:
                if ck in arg.leaves or ck in arg.used_claims:
                    findings.append(
                        FallacyFinding(
                            "HIGH",
                            "F_CIRCULAR_SUPPORT",
                            "Begging the Question (Direct Self-Support)",
                            loc,
                            afqn,
                            f"Argument '{afqn}' concludes '{ck}' using '{ck}' itself as a premise/leaf.",
                            "Provide independent evidence instead of asserting the conclusion as its own premise.",
                        )
                    )
                elif len(arg.leaves) == 1 and not arg.used_args and not arg.defeasible_steps:
                    lk = arg.leaves[0]
                    prem = checked.premises.get(lk)
                    concl_gc = result.claim_evaluations.get(ck)
                    if prem and concl_gc:
                        ptoks = _content_tokens(prem.claim.statement)
                        ctoks = _content_tokens(concl_gc.claim.statement)
                        if len(ptoks) >= 3 and len(ctoks) >= 3:
                            overlap = len(ptoks & ctoks) / max(len(ptoks), len(ctoks))
                            if overlap >= 0.8:
                                findings.append(
                                    FallacyFinding(
                                        "MEDIUM",
                                        "F_PETITIO_LEXICAL",
                                        "Tautological Restatement (Petitio Principii)",
                                        loc,
                                        afqn,
                                        f"Sole premise '{lk}' and conclusion '{ck}' share {overlap:.0%} content words.",
                                        "Add a genuinely informative premise or bridge warrant explaining why the premise entails the conclusion.",
                                    )
                                )

        explicit_strict = raw_decl is not None and raw_decl.strength == "strict"
        if explicit_strict and arg.role != "undercut" and arg.leaves:
            fallible = [
                lk
                for lk in arg.leaves
                if lk in checked.premises and checked.premises[lk].status in ("empirical", "conceded", "contested")
            ]
            if fallible:
                findings.append(
                    FallacyFinding(
                        "MEDIUM",
                        "F_STRICT_FALLIBLE_MIX",
                        "Strict-Link Overreach (Deductive Claim From Fallible Premises)",
                        loc,
                        afqn,
                        f"Strict argument '=>' '{afqn}' rests on fallible premise(s): {', '.join(fallible)}.",
                        "Use defeasible '->' unless intentionally modeling a strict conditional deduction.",
                    )
                )

    used_everywhere: set[str] = set(cq_trigger_keys)
    for arg in checked.args.values():
        used_everywhere.update(arg.used_claims)
        used_everywhere.update(arg.leaves)
    for pk in sorted(checked.premises):
        prem = checked.premises[pk]
        if pk not in used_everywhere and pk not in checked.contraries:
            findings.append(
                FallacyFinding(
                    "MEDIUM",
                    "F_ORPHAN_PREMISE",
                    "Orphaned / Disconnected Premise",
                    prem.span.format_prefix(),
                    pk,
                    f"Premise '{pk}' ({prem.status}) is declared but not linked into any Argument/Rebuttal/Undercutter.",
                    "Reference it inside the intended Argument/Rebuttal/Undercutter bullets or remove if unused.",
                )
            )

    for pk in sorted(checked.premises):
        prem = checked.premises[pk]
        loc = prem.span.format_prefix()
        src = (prem.source or "").strip()
        src_low = src.lower()
        if prem.status == "empirical":
            if not src:
                findings.append(
                    FallacyFinding(
                        "MEDIUM",
                        "F_UNVERIFIED_EMPIRICAL",
                        "Uncited Empirical Claim (Evidence Gap)",
                        loc,
                        pk,
                        f"Empirical premise '{pk}' has no 'source:' citation.",
                        "Add a real 'source:' citation or downgrade to 'conceded'/'assumption'.",
                    )
                )
            elif src_low in VAGUE_SOURCES or (len(src.split()) == 1 and len(src) < 16 and not any(ch.isdigit() for ch in src)):
                findings.append(
                    FallacyFinding(
                        "MEDIUM",
                        "F_VAGUE_SOURCE",
                        "Appeal to Unspecified Authority (Vague Source)",
                        loc,
                        pk,
                        f"Empirical premise '{pk}' cites vague source '{src}'.",
                        "Replace with specific study/author/year, dataset, log ID, or mark 'assumption' until verified.",
                    )
                )
            elif VERIFY_MARKER_RE.search(src_low):
                findings.append(
                    FallacyFinding(
                        "LOW",
                        "F_UNVERIFIED_SOURCE_TAG",
                        "Unverified Citation Placeholder",
                        loc,
                        pk,
                        f"Source for '{pk}' still carries a verification marker ('{src}').",
                        "Verify exact figure/citation and remove placeholder tag.",
                    )
                )
        elif prem.status == "axiom" and not src and not DEF_HINT_RE.search(prem.claim.statement):
            findings.append(
                FallacyFinding(
                    "LOW",
                    "F_UNVERIFIED_AXIOM",
                    "Axiom Without Definitional Rationale",
                    loc,
                    pk,
                    f"Axiom '{pk}' has no 'source:' or definitional phrasing (axioms cannot be undermined).",
                    "Keep 'axiom' only for formal/definitional invariants; otherwise use 'conceded' or 'empirical'.",
                )
            )

        if prem.status in ("empirical", "conceded", "contested") and UNIVERSAL_RE.search(prem.claim.statement):
            weak_backing = (
                (prem.confidence is not None and prem.confidence < 0.90)
                or not src
                or src_low in VAGUE_SOURCES
                or bool(VERIFY_MARKER_RE.search(src_low))
            )
            if weak_backing:
                findings.append(
                    FallacyFinding(
                        "LOW",
                        "F_OVERCONFIDENT_UNIVERSAL",
                        "Hasty Generalization / Universal Quantifier Risk",
                        loc,
                        pk,
                        f"Claim '{pk}' uses absolute wording ('all/always/never/herkes/asla') with <90% or unverified backing.",
                        "Narrow wording to probabilistic/typical scope (e.g. 'most', 'typically') or strengthen evidence.",
                    )
                )

    has_counter_mechanism = any(
        a.role in ("rebut", "undercut") for a in checked.args.values()
    ) or bool(result.attack_edges) or any(
        p.status == "contested" for p in checked.premises.values()
    ) or any(bool(a.defeasible_steps and any(ds.triggers for ds in a.defeasible_steps)) for a in checked.args.values())

    winning_theses = [
        ck
        for ck, ce in sorted(result.claim_evaluations.items())
        if ce.verdict in ("STRICT_PROVEN", "DEFEASIBLY_JUSTIFIED")
        and (
            ck not in checked.premises
            or any(
                not result.inst_args[iid].is_implicit_premise
                for iid in ce.supporting_args
                if iid in result.inst_args
            )
        )
    ]
    if winning_theses and not has_counter_mechanism:
        first_loc = f"{entry_name}:1:1"
        findings.append(
            FallacyFinding(
                "MEDIUM",
                "F_ONE_SIDED_DEBATE",
                "One-Sided Framing / Confirmation Bias",
                first_loc,
                ", ".join(winning_theses),
                f"Conclusion(s) [{', '.join(winning_theses)}] face zero Rebuttals, Undercutters, or Contested/CQ challenges.",
                "Steelman the strongest counterargument ('### Rebuttal:' or '### Undercutter:') to stress-test the thesis.",
            )
        )

    for pr in checked.prefers:
        reason = (pr.justification or "").strip()
        if not reason or len(reason) < 12 or TRIVIAL_PREFER_RE.match(reason):
            findings.append(
                FallacyFinding(
                    "MEDIUM",
                    "F_VAGUE_PREFER",
                    "Unjustified Preference (Question-Begging Weighting)",
                    pr.span.format_prefix(),
                    f"{pr.higher} > {pr.lower}",
                    f"Preference '{pr.higher} > {pr.lower}' lacks a substantive methodological reason ('{reason}').",
                    "Explain why the preferred argument is more specific/reliable, or drop Prefer to leave CONTESTED.",
                )
            )

    for d in contrary_decls:
        if not (d.statement or "").strip():
            findings.append(
                FallacyFinding(
                    "LOW",
                    "F_UNDOCUMENTED_CONTRARY",
                    "Undocumented Contrary (Potential False Dilemma)",
                    d.span.format_prefix(),
                    f"{d.left.name} vs {d.right.name}",
                    f"Contrary '{d.left.name} vs {d.right.name}' gives no reason why both cannot hold or a 3rd option is excluded.",
                    "Add '— <reason>' after the Contrary pair or verify no middle-ground claim exists.",
                )
            )

    for ck, ce in sorted(result.claim_evaluations.items()):
        if ce.verdict == "DEFEASIBLY_JUSTIFIED" and ce.incomplete_args:
            findings.append(
                FallacyFinding(
                    "INFO",
                    "F_HOLLOW_VICTORY",
                    "Settled With Incomplete Sibling Branch",
                    f"{entry_name}:1:1",
                    ck,
                    f"Claim '{ck}' is justified, but sibling branch(es) {list(ce.incomplete_args)} still depend on open TODOs/assumptions.",
                    "Resolve or prune incomplete sibling branches before treating the topic as fully vetted.",
                )
            )

    findings.sort(key=lambda f: f.sort_key())
    return findings


def cmd_list(args: argparse.Namespace) -> int:
    root, files = _iter_arg_files(args.target)
    if not files:
        print(f"No .arg.md / .arg files found in {root}")
        return 0
    print(f"Directory: {root} ({len(files)} file(s))\n")
    for p in files:
        rel = p.relative_to(root).as_posix() if root in p.parents else p.name
        title = _extract_title(p)
        data, err = _evaluate_file(p)
        if err:
            print(f"- {rel} — \"{title}\"")
            print(f"  STATUS: ERROR — {err}")
            continue
        checked = data["checked"]
        result = data["result"]
        counts = data["counts"]
        errs = len(data["errors"])
        warns = len(data["warnings"])
        fallacies = _detect_fallacies(data)
        hm_count = sum(1 for f in fallacies if f.severity in ("HIGH", "MEDIUM"))
        status_tag = "OK" if (errs == 0 and warns == 0) else f"{errs}E/{warns}W"
        print(f"- {rel} [{status_tag}] — \"{title}\"")
        print(
            f"  Claims ({len(result.claim_evaluations)}): "
            f"strict={counts.get('STRICT_PROVEN', 0)}, "
            f"justified={counts.get('DEFEASIBLY_JUSTIFIED', 0)}, "
            f"contested={counts.get('CONTESTED', 0)}, "
            f"defeated={counts.get('DEFEATED', 0)}, "
            f"incomplete={counts.get('INCOMPLETE', 0)} | "
            f"holes={len(data['holes'])}, assumptions={len(data['assumptions'])}, "
            f"fallacies={len(fallacies)} ({hm_count} high/med)"
        )
        theses = [
            ck
            for ck in sorted(result.claim_evaluations)
            if ck not in checked.premises
            or any(
                not result.inst_args[iid].is_implicit_premise
                for iid in result.claim_evaluations[ck].supporting_args
                + result.claim_evaluations[ck].incomplete_args
                if iid in result.inst_args
            )
        ]
        if theses:
            preview = ", ".join(
                f"{ck}={result.claim_evaluations[ck].verdict}" for ck in theses[:5]
            )
            if len(theses) > 5:
                preview += f", +{len(theses) - 5} more"
            print(f"  Main claims: {preview}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    root, matches = _iter_arg_files(args.target)
    if not matches:
        print(f"No matching file in {root} for '{args.target}'", file=sys.stderr)
        return 2
    if len(matches) > 1:
        print(f"Ambiguous target '{args.target}'; matches:", file=sys.stderr)
        for m in matches:
            print(f"  - {m.relative_to(root).as_posix()}", file=sys.stderr)
        return 2

    path = matches[0]
    title = _extract_title(path)
    line_count = len(path.read_text(encoding="utf-8").splitlines())
    data, err = _evaluate_file(path)
    print(f"File: {path} ({line_count} lines)")
    print(f"Title: {title}")
    if err:
        print(f"ERROR: {err}")
        return 2

    checked = data["checked"]
    result = data["result"]
    print(f"Diagnostics: {len(data['errors'])} error(s), {len(data['warnings'])} warning(s)")
    for d in data["errors"] + data["warnings"]:
        print(f"  [{d.severity.value}] {d.code} @ {d.span.format_prefix()}: {d.message}")

    print("\nClaims & Premises:")
    for ck in sorted(result.claim_evaluations):
        ce = result.claim_evaluations[ck]
        prem = checked.premises.get(ck)
        if prem:
            conf_s = f", conf={prem.confidence:.2f}" if prem.confidence is not None else ""
            src_s = f", source={prem.source}" if prem.source else ""
            role_s = f"{prem.status}{conf_s}{src_s}"
            line_no = prem.span.line
        else:
            role_s = "target/claim"
            csym = checked.claims.get(ce.claim.fqn)
            line_no = csym.span.line if csym else "?"
        print(f"  - {ck} [{ce.verdict}] ({role_s}) @ line {line_no}: \"{ce.claim.statement}\"")

    if checked.args:
        print("\nArguments / Rebuttals / Undercutters:")
        for afqn in sorted(checked.args):
            a = checked.args[afqn]
            concl = a.conclusion.key if a.conclusion else (a.target_arg or "?")
            print(
                f"  - {afqn} [{a.role}, {a.structural_status}] -> {concl} @ line {a.span.line} "
                f"(leaves={list(a.used_claims)}, used_args={list(a.used_args)})"
            )

    if data["holes"] or data["assumptions"] or data["contested"]:
        print("\nOpen Items:")
        for h in data["holes"]:
            print(f"  - hole @ line {h.span.line} [{h.arg_fqn}]: {h.description}")
        for ak in data["assumptions"]:
            print(f"  - assumption: {ak}")
        for ck in data["contested"]:
            print(f"  - contested: {ck}")

    fallacies = _detect_fallacies(data)
    print(f"\nAutodetected Fallacies / Reasoning Risks ({len(fallacies)}):")
    if not fallacies:
        print("  (none)")
    for f in fallacies:
        print(f"  - [{f.severity}] {f.code} ({f.name}) @ {f.location}: {f.message}")
        print(f"    fix: {f.fix}")

    return 0


def cmd_search(args: argparse.Namespace) -> int:
    q = args.query.lower()
    root, files = _iter_arg_files(args.target)
    hits = 0
    for p in files:
        rel = p.relative_to(root).as_posix() if root in p.parents else p.name
        try:
            lines = p.read_text(encoding="utf-8").splitlines()
        except OSError:
            continue
        file_hits: list[tuple[int, str]] = []
        for idx, line in enumerate(lines, 1):
            if q in line.lower():
                file_hits.append((idx, line.strip()))
        if file_hits or q in rel.lower():
            print(f"{rel}:")
            if not file_hits:
                print("  (filename match)")
            for idx, txt in file_hits[:20]:
                print(f"  L{idx}: {txt}")
            if len(file_hits) > 20:
                print(f"  ... (+{len(file_hits) - 20} more lines)")
            hits += max(1, len(file_hits))
    if hits == 0:
        print(f"No matches for '{args.query}' in {root}")
    return 0


def cmd_fallacies(args: argparse.Namespace) -> int:
    root, files = _iter_arg_files(args.target)
    if args.target and not files:
        print(f"No matching .arg.md / .arg file(s) for '{args.target}'", file=sys.stderr)
        return 2
    if not files:
        print(f"No .arg.md / .arg files found in {root}")
        return 0

    total = 0
    high_med = 0
    for p in files:
        rel = p.relative_to(root).as_posix() if root in p.parents else p.name
        data, err = _evaluate_file(p)
        if err:
            print(f"=== {rel} (ERROR: {err}) ===\n")
            high_med += 1
            continue
        findings = _detect_fallacies(data)
        total += len(findings)
        hm = sum(1 for f in findings if f.severity in ("HIGH", "MEDIUM"))
        high_med += hm
        print(f"=== {rel} ({len(findings)} finding(s), {hm} high/medium) ===")
        if not findings:
            print("  No structural or epistemic fallacies autodetected.\n")
            continue
        for f in findings:
            print(f"  - [{f.severity}] {f.code} ({f.name}) @ {f.location}")
            print(f"    issue: {f.message}")
            print(f"    fix:   {f.fix}")
        print()

    if args.strict and high_med > 0:
        return 1
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    root, files = _iter_arg_files(args.target)
    if not files:
        print(f"No .arg.md / .arg files found in {root}")
        return 0
    total_err = 0
    total_warn = 0
    total_holes = 0
    total_fallacies = 0
    total_hm_fallacies = 0
    failed = False
    for p in files:
        rel = p.relative_to(root).as_posix() if root in p.parents else p.name
        data, err = _evaluate_file(p)
        if err:
            print(f"FAIL {rel}: {err}")
            failed = True
            total_err += 1
            continue
        errs = data["errors"]
        warns = data["warnings"]
        holes = data["holes"]
        findings = _detect_fallacies(data)
        hm = sum(1 for f in findings if f.severity in ("HIGH", "MEDIUM"))
        total_err += len(errs)
        total_warn += len(warns)
        total_holes += len(holes)
        total_fallacies += len(findings)
        total_hm_fallacies += hm
        if errs or warns or (args.strict_fallacies and hm > 0):
            failed = True
            print(
                f"FAIL {rel}: {len(errs)} error(s), {len(warns)} warning(s), "
                f"{len(holes)} hole(s), {len(findings)} fallacy risk(s)"
            )
            src_map = data["checked"].project.source_lines_by_file
            for d in errs + warns:
                print("  " + d.format_text(src_map))
        else:
            print(
                f"PASS {rel}: 0 errors, 0 warnings | "
                f"{len(holes)} hole(s), {len(data['assumptions'])} assumption(s), "
                f"{len(findings)} fallacy risk(s) ({hm} high/med)"
            )
        for f in findings:
            if f.severity in ("HIGH", "MEDIUM"):
                print(f"  [{f.severity}] {f.code} @ {f.location}: {f.message}")
    print(
        f"\nAudit summary: {len(files)} file(s), "
        f"{total_err} error(s), {total_warn} warning(s), {total_holes} open hole(s), "
        f"{total_fallacies} fallacy risk(s) ({total_hm_fallacies} high/med)"
    )
    return 1 if failed else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="arg_tool.py",
        description="Inspect, search, fallacy-scan, and audit Dialectic .arg.md files.",
    )
    parser.add_argument(
        "--repo",
        default=None,
        help="Path to the argumentlang repo (optional if installed or DIALECTIC_HOME is set)",
    )
    sub = parser.add_subparsers(dest="cmd")

    p_list = sub.add_parser("list", help="List .arg.md files with verdict and fallacy counts")
    p_list.add_argument("target", nargs="?", default=None, help="Optional file or directory (default: cwd)")

    p_show = sub.add_parser("show", help="Show claims, arguments, holes, and fallacies in one file")
    p_show.add_argument("target", help="Path, filename, or substring")

    p_search = sub.add_parser("search", help="Search text across .arg.md files")
    p_search.add_argument("query", help="Case-insensitive substring to search")
    p_search.add_argument("target", nargs="?", default=None, help="Optional directory (default: cwd)")

    p_fal = sub.add_parser("fallacies", help="Autodetect structural & epistemic fallacies")
    p_fal.add_argument("target", nargs="?", default=None, help="Optional file or directory (default: cwd)")
    p_fal.add_argument("--strict", action="store_true", help="Exit non-zero if HIGH/MEDIUM fallacies exist")

    p_aud = sub.add_parser("audit", help="Strict-check .arg.md files and report fallacy risks")
    p_aud.add_argument("target", nargs="?", default=None, help="Optional file or directory (default: cwd)")
    p_aud.add_argument("--strict-fallacies", action="store_true", help="Fail audit if HIGH/MEDIUM fallacies exist")

    args = parser.parse_args()
    cmd = args.cmd or "list"
    if cmd == "list":
        return cmd_list(args)
    if cmd == "show":
        return cmd_show(args)
    if cmd == "search":
        return cmd_search(args)
    if cmd == "fallacies":
        return cmd_fallacies(args)
    if cmd == "audit":
        return cmd_audit(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
