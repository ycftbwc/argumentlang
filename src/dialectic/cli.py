"""Command-line interface for Dialectic."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

from dialectic import SCHEMA_VERSION
from dialectic.checker import CheckedProject, check_project
from dialectic.diagnostics import DialecticError, Severity
from dialectic.formatter import canonical_project_hash, format_program
from dialectic.graph_export import export_dot, export_mermaid
from dialectic.loader import LoadedProject, load_project
from dialectic.parser import parse_source
from dialectic.semantics import (
    AcceptanceMode,
    ClaimEvaluation,
    EvaluationResult,
    SemanticsKind,
    evaluate_project,
)


def _load_and_evaluate(
    file_path: str,
    semantics: SemanticsKind = "grounded",
    acceptance: AcceptanceMode = "skeptical",
) -> tuple[LoadedProject, CheckedProject, EvaluationResult]:
    proj = load_project(file_path)
    checked = check_project(proj)
    result = evaluate_project(checked, semantics=semantics, acceptance=acceptance)
    return proj, checked, result


def _render_check_text(result: EvaluationResult) -> str:
    lines: list[str] = []
    diags = result.all_diagnostics()
    src_map = result.checked.project.source_lines_by_file

    if diags:
        lines.append("=== Diagnostics ===")
        for d in diags:
            lines.append(d.format_text(src_map))
        lines.append("")

    if result.has_errors():
        lines.append("Check aborted due to errors.")
        return "\n".join(lines)

    lines.append(f"=== Evaluation ({result.semantics} / {result.acceptance}) ===")
    if result.no_stable_extensions:
        lines.append("NOTE: Zero stable extensions exist (e.g., odd attack cycle); claims default conservatively.")
    elif result.semantics != "grounded":
        lines.append(f"Extensions ({len(result.extensions)}):")
        for idx, ext in enumerate(result.extensions, 1):
            lines.append(f"  E{idx}: [{', '.join(ext)}]")

    lines.append("")
    lines.append("=== Claim Verdicts ===")
    for ck in sorted(result.claim_evaluations):
        ce = result.claim_evaluations[ck]
        conf_str = (
            f" | conf={ce.confidence:.2f}"
            if ce.confidence is not None and ce.confidence_valid
            else (" | conf=invalid" if ce.confidence_warning and ce.verdict == "INCOMPLETE" else "")
        )
        lines.append(f"- {ck} [{ce.verdict}] ({ce.structural_status}{conf_str})")
        lines.append(f"  \"{ce.claim.statement}\"")
        lines.append(f"  why: {ce.verdict_reason}")
        if ce.sources:
            src_list = [f"{s.claim_key} ({s.status}{': ' + s.source if s.source else ''})" for s in ce.sources]
            lines.append(f"  sources: {'; '.join(src_list)}")
        if ce.what_would_flip:
            lines.append(f"  flip: {ce.what_would_flip[0]}")

    holes = sorted(result.checked.holes, key=lambda h: h.sort_key())
    if holes:
        lines.append("")
        lines.append(f"=== Open Holes ({len(holes)}) ===")
        for h in holes:
            loc = h.span.format_prefix()
            lines.append(f"- {loc}: [{h.arg_fqn}] {h.description}")

    lines.append("")
    lines.extend(_render_tldr(result, holes))

    return "\n".join(lines)


def _render_tldr(result: EvaluationResult, holes: list) -> list[str]:
    """Build a short deterministic TL;DR summary from evaluated claim verdicts."""
    claims = result.claim_evaluations
    verdict_order = (
        "STRICT_PROVEN",
        "DEFEASIBLY_JUSTIFIED",
        "CONTESTED",
        "DEFEATED",
        "INCOMPLETE",
    )
    counts = {v: 0 for v in verdict_order}
    for ce in claims.values():
        counts[ce.verdict] = counts.get(ce.verdict, 0) + 1

    # Highlight main argued claims (targets with explicit Argument/Rebuttal, or non-premise claims)
    thesis_keys = [
        ck
        for ck in sorted(claims)
        if any(
            not result.inst_args[iid].is_implicit_premise
            for iid in claims[ck].supporting_args + claims[ck].incomplete_args
            if iid in result.inst_args
        )
        or ck not in result.checked.premises
    ]
    if not thesis_keys:
        thesis_keys = sorted(claims)

    lines: list[str] = ["=== TL;DR ==="]
    lines.append(
        f"Summary ({len(claims)} claims, {result.semantics}/{result.acceptance}): "
        f"{counts['STRICT_PROVEN']} strict proven, "
        f"{counts['DEFEASIBLY_JUSTIFIED']} justified, "
        f"{counts['CONTESTED']} contested, "
        f"{counts['DEFEATED']} defeated, "
        f"{counts['INCOMPLETE']} incomplete | "
        f"{len(holes)} open hole(s)"
    )

    if thesis_keys:
        lines.append("Key conclusions:")
        for ck in thesis_keys[:10]:
            ce = claims[ck]
            conf = f" (conf={ce.confidence:.2f})" if ce.confidence is not None and ce.confidence_valid else ""
            lines.append(f"  - {ck}: {ce.verdict}{conf} — \"{ce.claim.statement}\"")
        if len(thesis_keys) > 10:
            lines.append(f"  - ... (+{len(thesis_keys) - 10} more)")

    winners = [ck for ck in thesis_keys if claims[ck].verdict in ("STRICT_PROVEN", "DEFEASIBLY_JUSTIFIED")]
    undecided = [ck for ck in thesis_keys if claims[ck].verdict == "CONTESTED"]
    incomplete = [ck for ck in thesis_keys if claims[ck].verdict == "INCOMPLETE"]
    assump_count = sum(1 for p in result.checked.premises.values() if p.status == "assumption")

    if winners and not undecided and not incomplete:
        lines.append(f"Bottom line: Settled in favor of {', '.join(winners)}.")
    elif winners:
        lines.append(
            f"Bottom line: Justified for {', '.join(winners)}; still open/contested on {', '.join(undecided + incomplete)}."
        )
    elif undecided:
        lines.append(
            f"Bottom line: Undecided / contested ({', '.join(undecided)}) — "
            f"resolve {len(holes)} hole(s), {assump_count} assumption(s), or contested premises/preferences."
        )
    elif incomplete:
        lines.append(
            f"Bottom line: Incomplete ({', '.join(incomplete)}) — "
            f"resolve {len(holes)} hole(s) and {assump_count} assumption(s)."
        )
    else:
        lines.append("Bottom line: All main conclusions were defeated or unestablished.")

    return lines


def _render_holes_text(checked: CheckedProject) -> str:
    lines: list[str] = []
    holes = sorted(checked.holes, key=lambda h: h.sort_key())
    assumps = sorted(
        (k, p) for k, p in checked.premises.items() if p.status == "assumption"
    )
    contested = sorted(
        (k, p) for k, p in checked.premises.items() if p.status == "contested"
    )
    if not holes and not assumps and not contested:
        return "No open holes, unverified assumptions, or unargued contested premises."
    if holes:
        lines.append(f"Open holes ({len(holes)}):")
        for h in holes:
            claim_note = f" for {h.claim_key}" if h.claim_key else ""
            lines.append(f"  - {h.span.format_prefix()} [{h.arg_fqn}{claim_note}]: {h.description}")
    if assumps:
        lines.append(f"Unverified assumptions ({len(assumps)}):")
        for k, p in assumps:
            lines.append(f"  - {p.span.format_prefix()} {k}: \"{p.claim.statement}\"")
    if contested:
        lines.append(f"Declared contested premises ({len(contested)}):")
        for k, p in contested:
            lines.append(f"  - {p.span.format_prefix()} {k}: \"{p.claim.statement}\"")
    return "\n".join(lines)


def _render_trace_text(result: EvaluationResult, ce: ClaimEvaluation) -> str:
    lines: list[str] = [
        f"Claim: {ce.claim.key}",
        f"Statement: \"{ce.claim.statement}\"",
        f"Verdict: {ce.verdict} (structural: {ce.structural_status})",
        f"Reason: {ce.verdict_reason}",
    ]
    if ce.confidence is not None and ce.confidence_valid:
        lines.append(f"Confidence: {ce.confidence:.4f} (conservative minimum)")
    elif ce.confidence_warning:
        lines.append(f"Confidence: N/A ({ce.confidence_warning})")

    lines.append("")
    lines.append("Transitive Dependencies:")
    for dep_k, dep_vals in ce.dependencies.items():
        if dep_vals:
            lines.append(f"  {dep_k}: {', '.join(dep_vals)}")

    if ce.sources:
        lines.append("")
        lines.append("Sources:")
        for s in ce.sources:
            lines.append(f"  - {s.claim_key} [{s.status}] @ {s.span.format_prefix()}" + (f" — {s.source}" if s.source else ""))

    lines.append("")
    lines.append("Supporting Complete Arguments:")
    if not ce.supporting_args:
        lines.append("  (none)")
    for aid in ce.supporting_args:
        ia = result.inst_args[aid]
        st = result.arg_standings.get(aid, "NOT_EVALUATED")
        lines.append(f"  - {aid} [{st}, {'strict+firm' if ia.is_strict_firm else 'defeasible'}]")
        if not ia.is_implicit_premise and ia.base_arg_fqn in result.checked.args:
            carg = result.checked.args[ia.base_arg_fqn]
            for node in carg.steps_trace:
                lines.append(f"      step ({node.kind}): {node.detail}")

    if ce.incomplete_args:
        lines.append("")
        lines.append("Incomplete Arguments:")
        for aid in ce.incomplete_args:
            ia = result.inst_args[aid]
            reasons = [h.description for h in ia.all_holes] + [f"assumption:{a}" for a in ia.all_assumptions] + [f"unargued:{u}" for u in ia.all_unargued_leaves]
            lines.append(f"  - {aid} [INCOMPLETE]: {'; '.join(reasons)}")

    lines.append("")
    lines.append("Attackers:")
    if not ce.attackers:
        lines.append("  (none)")
    for att in ce.attackers:
        status_note = f"defeated by {att['defeated_by']}" if att["defeated"] else (
            f"blocked ({att['blocked_by_preference']})" if not att["defeats"] else "UNDEFEATED"
        )
        pref_note = f" [decisive: {att['decisive_preference']}]" if att["decisive_preference"] else ""
        lines.append(
            f"  - {att['attacker']} ({att['kind']} -> {att['target_subarg']}) [{att['attacker_standing']}] :: {status_note}{pref_note}"
        )
        lines.append(f"      {att['reason']}")

    if ce.untriggered_cqs:
        lines.append("")
        lines.append("Untriggered Critical Questions / Exceptions:")
        for cq in ce.untriggered_cqs:
            lines.append(f"  - [{cq['arg']} / {cq['scheme_or_rule']}] {cq['question_id']} ({cq['trigger_claim']}): {cq['question']}")

    lines.append("")
    lines.append("Minimal Change To Flip Verdict:")
    for f in ce.what_would_flip:
        lines.append(f"  - {f}")

    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="dialectic", description="Dialectic defeasible argumentation checker")
    sub = p.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser("check", help="Check a .arg.md (or .arg) file and evaluate verdicts")
    p_check.add_argument("file", help="Entry .arg.md file")
    p_check.add_argument("--semantics", choices=("grounded", "preferred", "stable"), default="grounded")
    p_check.add_argument("--acceptance", choices=("skeptical", "credulous"), default="skeptical")
    p_check.add_argument("--format", choices=("text", "json"), default="text")
    p_check.add_argument("--strict-warnings", action="store_true", help="Exit with code 1 if warnings exist")

    p_holes = sub.add_parser("holes", help="List all open holes and unverified assumptions")
    p_holes.add_argument("file", help="Entry .arg.md file")
    p_holes.add_argument("--format", choices=("text", "json"), default="text")

    p_trace = sub.add_parser("trace", help="Trace dependencies, attacks, and flip conditions for a claim")
    p_trace.add_argument("file", help="Entry .arg.md file")
    p_trace.add_argument("claim", help="Ground claim key, e.g. CanFly(tweety) or !Deploy")
    p_trace.add_argument("--semantics", choices=("grounded", "preferred", "stable"), default="grounded")
    p_trace.add_argument("--acceptance", choices=("skeptical", "credulous"), default="skeptical")
    p_trace.add_argument("--format", choices=("text", "json"), default="text")

    p_graph = sub.add_parser("graph", help="Export dialectical attack/support graph")
    p_graph.add_argument("file", help="Entry .arg.md file")
    p_graph.add_argument("--format", choices=("mermaid", "dot", "json"), default="mermaid")
    p_graph.add_argument("--semantics", choices=("grounded", "preferred", "stable"), default="grounded")
    p_graph.add_argument("--acceptance", choices=("skeptical", "credulous"), default="skeptical")

    p_fmt = sub.add_parser("fmt", help="Format a .arg.md file canonically")
    p_fmt.add_argument("file", help=".arg.md file to format")
    p_fmt.add_argument("--check", action="store_true", help="Exit 1 if file differs from canonical format")
    p_fmt.add_argument("--write", action="store_true", help="Overwrite file with canonical format")

    p_hash = sub.add_parser("hash", help="Compute canonical order-independent SHA-256 hash")
    p_hash.add_argument("file", help="Entry .arg.md file")
    p_hash.add_argument("--format", choices=("text", "json"), default="text")

    return p


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.command == "fmt":
            fpath = Path(args.file)
            if not fpath.is_file():
                print(f"{args.file}:1:1: error [E_FILE_NOT_FOUND]: File not found", file=sys.stderr)
                return 2
            raw = fpath.read_text(encoding="utf-8")
            prog = parse_source(raw, file=args.file)
            formatted = format_program(prog)
            if args.check:
                if raw != formatted:
                    print(f"{args.file}: needs formatting", file=sys.stderr)
                    return 1
                return 0
            if args.write:
                fpath.write_text(formatted, encoding="utf-8")
                return 0
            sys.stdout.write(formatted)
            return 0

        if args.command == "hash":
            proj = load_project(args.file)
            checked = check_project(proj)
            h = canonical_project_hash(checked)
            if args.format == "json":
                print(json.dumps({"schema_version": SCHEMA_VERSION, "entry": proj.entry_path, "hash": h}, sort_keys=True, indent=2))
            else:
                print(h)
            return 2 if checked.has_errors else 0

        sem: SemanticsKind = getattr(args, "semantics", "grounded")
        acc: AcceptanceMode = getattr(args, "acceptance", "skeptical")
        proj, checked, result = _load_and_evaluate(args.file, semantics=sem, acceptance=acc)

        if args.command == "check":
            if args.format == "json":
                print(json.dumps(result.to_dict(), sort_keys=True, indent=2))
            else:
                print(_render_check_text(result))
            if result.has_errors():
                return 2
            if args.strict_warnings and any(d.severity == Severity.WARNING for d in result.all_diagnostics()):
                return 1
            return 0

        if args.command == "holes":
            if args.format == "json":
                holes_data = {
                    "schema_version": SCHEMA_VERSION,
                    "entry": proj.entry_path,
                    "holes": [
                        {
                            "arg": h.arg_fqn,
                            "step": h.step_name,
                            "claim": h.claim_key,
                            "description": h.description,
                            "location": h.span.to_dict(),
                        }
                        for h in sorted(checked.holes, key=lambda x: x.sort_key())
                    ],
                    "assumptions": [
                        {
                            "claim": k,
                            "statement": p.claim.statement,
                            "location": p.span.to_dict(),
                        }
                        for k, p in sorted(checked.premises.items())
                        if p.status == "assumption"
                    ],
                    "contested_premises": [
                        {
                            "claim": k,
                            "statement": p.claim.statement,
                            "location": p.span.to_dict(),
                        }
                        for k, p in sorted(checked.premises.items())
                        if p.status == "contested"
                    ],
                }
                print(json.dumps(holes_data, sort_keys=True, indent=2))
            else:
                print(_render_holes_text(checked))
            return 2 if checked.has_errors else 0

        if args.command == "trace":
            ce = result.claim_evaluations.get(args.claim)
            if ce is None:
                avail = ", ".join(sorted(result.claim_evaluations))
                print(
                    f"Claim '{args.claim}' not found in evaluated claims.\nAvailable: {avail}",
                    file=sys.stderr,
                )
                return 2
            if args.format == "json":
                print(
                    json.dumps(
                        {
                            "schema_version": SCHEMA_VERSION,
                            "semantics": result.semantics,
                            "acceptance": result.acceptance,
                            "trace": ce.to_dict(),
                        },
                        sort_keys=True,
                        indent=2,
                    )
                )
            else:
                print(_render_trace_text(result, ce))
            return 2 if result.has_errors() else 0

        if args.command == "graph":
            if args.format == "mermaid":
                sys.stdout.write(export_mermaid(result))
            elif args.format == "dot":
                sys.stdout.write(export_dot(result))
            else:
                gdata = {
                    "schema_version": SCHEMA_VERSION,
                    "semantics": result.semantics,
                    "acceptance": result.acceptance,
                    "nodes": result.to_dict()["arguments"],
                    "attacks": result.to_dict()["attacks"],
                    "extensions": result.to_dict()["extensions"],
                }
                print(json.dumps(gdata, sort_keys=True, indent=2))
            return 2 if result.has_errors() else 0

    except DialecticError as exc:
        if getattr(args, "format", "text") == "json":
            print(
                json.dumps(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "has_errors": True,
                        "diagnostics": [exc.diagnostic.to_dict()],
                    },
                    sort_keys=True,
                    indent=2,
                )
            )
        else:
            print(exc.diagnostic.format_text(), file=sys.stderr)
        return 2

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
