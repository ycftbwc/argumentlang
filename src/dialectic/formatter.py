"""Canonical Literate Markdown (.arg.md) formatter and order-independent SHA-256 project hash."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from dialectic.ast_nodes import (
    ArgDecl,
    ArgStmt,
    ByContradictionStmt,
    CasesStmt,
    ClaimDecl,
    ClaimMeta,
    ClaimRef,
    ConcludeStmt,
    ContradictStmt,
    ContraryDecl,
    HaveStmt,
    HoleStmt,
    IdentExpr,
    JustAssumption,
    JustDirect,
    JustHole,
    JustRef,
    JustRule,
    Justification,
    LetDecl,
    LiteralExpr,
    NamespaceDecl,
    Param,
    PreferDecl,
    PremiseDecl,
    Program,
    RuleDecl,
    SchemeDecl,
    TermExpr,
    TopDecl,
    TypeDecl,
    UseStmt,
)
from dialectic.checker import CheckedProject


def _fmt_term(t: TermExpr) -> str:
    if isinstance(t, LiteralExpr):
        if t.kind == "String":
            escaped = str(t.value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")
            return f'"{escaped}"'
        if t.kind == "Bool":
            return "true" if t.value else "false"
        return str(t.value)
    if isinstance(t, IdentExpr):
        return t.name
    if isinstance(t, ClaimRef):
        return _fmt_claim_ref(t)
    return str(t)


def _fmt_claim_ref(c: ClaimRef) -> str:
    bang = "!" if c.negated else ""
    args_str = f"({', '.join(_fmt_term(a) for a in c.args)})" if c.args else ""
    if " " in c.name:
        return f"{bang}`{c.name}{args_str}`"
    return f"{bang}{c.name}{args_str}"


def _fmt_name(name: str) -> str:
    return f"`{name}`" if " " in name else name


def _fmt_params(params: tuple[Param, ...]) -> str:
    if not params:
        return ""
    return f"({', '.join(f'{p.name}: {p.type_name}' for p in params)})"


def _fmt_meta_inline_and_sub(meta: ClaimMeta, indent: str, include_statement: bool) -> tuple[str, list[str]]:
    badges: list[str] = []
    if meta.status is not None:
        badges.append(meta.status)
    if meta.confidence is not None:
        badges.append(f"{meta.confidence:.2f}" if meta.confidence != int(meta.confidence) else str(meta.confidence))
    badge_str = f" *({', '.join(badges)})*" if badges else ""

    sub: list[str] = []
    if include_statement and meta.statement is not None:
        sub.append(f"{indent}- **Statement:** {meta.statement}")
    if meta.negation is not None:
        sub.append(f"{indent}- **Not:** {meta.negation}")
    if meta.source is not None:
        sub.append(f"{indent}- **Source:** {meta.source}")
    if meta.contrary is not None:
        sub.append(f"{indent}- **Contrary:** {_fmt_claim_ref(meta.contrary)}")
    return badge_str, sub


def _fmt_just_rhs(j: Justification) -> str:
    if isinstance(j, JustHole):
        return f"TODO: {j.description}"
    if isinstance(j, JustAssumption):
        return "assumption"
    if isinstance(j, JustRef):
        return f"from {j.target}"
    if isinstance(j, JustDirect):
        return ", ".join(r if isinstance(r, str) else _fmt_claim_ref(r) for r in j.from_refs)
    assert isinstance(j, JustRule)
    args = f"({', '.join(_fmt_term(a) for a in j.args)})" if j.args else ""
    if j.from_refs:
        refs = ", ".join(r if isinstance(r, str) else _fmt_claim_ref(r) for r in j.from_refs)
        return f"{j.name}{args} from {refs}"
    return f"{j.name}{args}"


def _fmt_arg_stmts(stmts: tuple[ArgStmt, ...], indent: str) -> list[str]:
    out: list[str] = []
    for st in stmts:
        if isinstance(st, UseStmt):
            target = _fmt_claim_ref(st.claim_ref) if st.claim_ref is not None else _fmt_name(st.target_name or "")
            if st.alias:
                out.append(f"{indent}- {st.alias}: {target}")
            else:
                out.append(f"{indent}- {target}")
        elif isinstance(st, HaveStmt):
            if st.justification is not None and not isinstance(st.justification, JustDirect):
                out.append(f"{indent}- step {st.name}: {_fmt_claim_ref(st.claim)} by {_fmt_just_rhs(st.justification)}")
            elif isinstance(st.justification, JustDirect):
                out.append(f"{indent}- step {st.name}: {_fmt_claim_ref(st.claim)}")
                for r in st.justification.from_refs:
                    out.append(f"{indent}  - {r if isinstance(r, str) else _fmt_claim_ref(r)}")
            else:
                out.append(f"{indent}- step {st.name}: {_fmt_claim_ref(st.claim)}")
                out.extend(_fmt_arg_stmts(st.sub_steps, indent + "  "))
        elif isinstance(st, HoleStmt):
            out.append(f"{indent}- TODO: {st.description}")
        elif isinstance(st, ContradictStmt):
            out.append(f"{indent}- contradiction: {st.left}, {st.right}")
        elif isinstance(st, ConcludeStmt):
            if st.justification is not None:
                out.append(f"{indent}- by: {_fmt_just_rhs(st.justification)}")
            else:
                out.append(f"{indent}- conclude: {st.ref}")
        elif isinstance(st, ByContradictionStmt):
            out.append(f"{indent}- assume {st.binding}: {_fmt_claim_ref(st.assumed)}")
            out.extend(_fmt_arg_stmts(st.steps, indent + "  "))
        elif isinstance(st, CasesStmt):
            if st.subject_claim is not None:
                out.append(f"{indent}- cases: {_fmt_claim_ref(st.subject_claim)}")
            else:
                clist = ", ".join(_fmt_claim_ref(c) for c in st.multi_claims)
                exh = (
                    _fmt_claim_ref(st.exhaustiveness)
                    if isinstance(st.exhaustiveness, ClaimRef)
                    else (st.exhaustiveness or "")
                )
                out.append(f"{indent}- cases: [{clist}] by {exh}")
            for br in st.branches:
                out.append(f"{indent}  - case {br.binding}: {_fmt_claim_ref(br.condition)}")
                out.extend(_fmt_arg_stmts(br.steps, indent + "    "))
    return out


def _fmt_top_decls(decls: tuple[TopDecl, ...], lines: list[str]) -> None:
    for i, d in enumerate(decls):
        if i > 0 and lines and lines[-1] != "":
            lines.append("")
        if isinstance(d, NamespaceDecl):
            if d.name:
                lines.append(f"## Namespace: {d.name}")
                lines.append("")
                _fmt_top_decls(d.decls, lines)
                lines.append("")
                lines.append("## End Namespace")
            else:
                _fmt_top_decls(d.decls, lines)
        elif isinstance(d, TypeDecl):
            if d.variants:
                lines.append(f"- **Type {d.name}:** {' | '.join(d.variants)}")
            else:
                lines.append(f"- **Type:** {d.name}")
        elif isinstance(d, LetDecl):
            val = f" = {_fmt_term(d.value)}" if d.value is not None else ""
            lines.append(f"- **Entity {d.name}:** {d.type_name}{val}")
        elif isinstance(d, ClaimDecl):
            badges, sub = _fmt_meta_inline_and_sub(d.meta, "  ", include_statement=(d.meta.statement is not None))
            hdr = f"- **{d.name}{_fmt_params(d.params)}**{badges}"
            if not d.implicit_statement and d.statement is not None and d.meta.statement is None:
                hdr += f": {d.statement}"
            lines.append(hdr)
            lines.extend(sub)
        elif isinstance(d, PremiseDecl):
            badges, sub = _fmt_meta_inline_and_sub(d.meta, "  ", include_statement=True)
            args_str = f"({', '.join(_fmt_term(a) for a in d.claim.args)})" if d.claim.args else ""
            lines.append(f"- **Premise `{d.claim.name}{args_str}`**{badges}")
            lines.extend(sub)
        elif isinstance(d, ContraryDecl):
            st = f" — {d.statement}" if d.statement else ""
            lines.append(f"- **Contrary:** {_fmt_claim_ref(d.left)} vs {_fmt_claim_ref(d.right)}{st}")
        elif isinstance(d, RuleDecl):
            lines.append(f"### Rule: {d.name}{_fmt_params(d.params)} [{d.kind}]")
            if d.premises:
                lines.append(f"- **If:** {', '.join(_fmt_claim_ref(p) for p in d.premises)}")
            lines.append(f"- **Then:** {_fmt_claim_ref(d.conclusion)}")
            if d.statement is not None:
                lines.append(f"- **Summary:** {d.statement}")
            if d.unless:
                lines.append(f"- **Unless:** {', '.join(_fmt_claim_ref(u) for u in d.unless)}")
            if d.confidence is not None:
                lines.append(f"- **Confidence:** {d.confidence}")
        elif isinstance(d, SchemeDecl):
            conc_arrow = f" -> {_fmt_claim_ref(d.conclusion)}" if d.conclusion is not None else ""
            lines.append(f"### Scheme: {d.name}{_fmt_params(d.params)}{conc_arrow} [{d.kind}]")
            if d.statement is not None:
                lines.append(f"- **Summary:** {d.statement}")
            if d.confidence is not None:
                lines.append(f"- **Confidence:** {d.confidence}")
            if d.premises:
                lines.append(f"- **Premises:** {', '.join(_fmt_claim_ref(p) for p in d.premises)}")
            if d.critical_questions:
                lines.append("- **Critical Questions:**")
                for cq in d.critical_questions:
                    q = cq.question or "Exception applies?"
                    lines.append(f"  - **{cq.name}** ({_fmt_claim_ref(cq.trigger)}): {q}")
        elif isinstance(d, ArgDecl):
            kind_lbl = {"arg": "Argument", "rebut": "Rebuttal", "undercut": "Undercutter"}[d.role]
            against = f" (against {_fmt_name(d.target_ref)})" if d.target_ref else ""
            arrow = "=>" if d.strength == "strict" else "->"
            conc_part = f" {arrow} {_fmt_claim_ref(d.conclusion)}" if d.conclusion is not None else ""
            lines.append(f"### {kind_lbl}: {d.name}{against}{conc_part}")
            if d.statement is not None:
                lines.append(f"- **Summary:** {d.statement}")
            if d.unless:
                lines.append(f"- **Unless:** {', '.join(_fmt_claim_ref(u) for u in d.unless)}")
            if d.confidence is not None:
                lines.append(f"- **Confidence:** {d.confidence}")
            if isinstance(d.inline_just, JustDirect):
                for r in d.inline_just.from_refs:
                    lines.append(f"- {r if isinstance(r, str) else _fmt_claim_ref(r)}")
            elif d.inline_just is not None:
                lines.append(f"- **By:** {_fmt_just_rhs(d.inline_just)}")
            elif d.steps:
                lines.extend(_fmt_arg_stmts(d.steps, ""))
        elif isinstance(d, PreferDecl):
            lines.append(f"- **Prefer** {_fmt_name(d.higher)} over {_fmt_name(d.lower)}: {d.justification}")


def format_program(program: Program) -> str:
    """Format a parsed Dialectic Program into canonical Literate Markdown (.arg.md)."""
    lines: list[str] = []
    if program.module_name:
        lines.append(f"- **Module:** {program.module_name}")
    if program.imports:
        if lines:
            lines.append("")
        for imp in program.imports:
            alias = f" as {imp.alias}" if imp.alias else ""
            lines.append(f"- **Import:** {imp.path}{alias}")
    if program.decls:
        if lines:
            lines.append("")
        _fmt_top_decls(program.decls, lines)
    return "\n".join(lines).rstrip() + "\n"


def canonical_project_hash(checked: CheckedProject) -> str:
    """Compute a deterministic SHA-256 hash of normalized order-independent semantics."""

    def norm_trace(node: Any) -> dict[str, Any]:
        return {
            "kind": node.kind,
            "name": node.name,
            "claim_key": node.claim_key,
            "detail": node.detail,
            "strict": node.is_rule_strict,
            "children": [norm_trace(c) for c in node.children],
        }

    payload: dict[str, Any] = {
        "types": [
            {"fqn": fqn, "variants": list(t.variants)}
            for fqn, t in sorted(checked.types.items())
        ],
        "lets": [
            {
                "fqn": fqn,
                "type": l.type_name,
                "value": l.value.format_value() if l.value else None,
            }
            for fqn, l in sorted(checked.lets.items())
        ],
        "claims": [
            {
                "fqn": fqn,
                "params": [[p.name, p.type_name] for p in c.params],
                "statement": c.statement,
                "negation": c.meta.negation,
                "status": c.meta.status,
                "source": c.meta.source,
                "confidence": c.meta.confidence,
            }
            for fqn, c in sorted(checked.claims.items())
        ],
        "premises": [
            {
                "claim": k,
                "status": p.status,
                "source": p.source,
                "confidence": p.confidence,
            }
            for k, p in sorted(checked.premises.items())
        ],
        "contraries": [
            [k, sorted(vs)] for k, vs in sorted(checked.contraries.items())
        ],
        "rules": [
            {
                "fqn": fqn,
                "kind": r.kind,
                "params": [[p.name, p.type_name] for p in r.params],
                "premises": [_fmt_claim_ref(p) for p in r.premises],
                "conclusion": _fmt_claim_ref(r.conclusion),
                "unless": [_fmt_claim_ref(u) for u in r.unless],
                "confidence": r.confidence,
            }
            for fqn, r in sorted(checked.rules.items())
        ],
        "schemes": [
            {
                "fqn": fqn,
                "kind": s.kind,
                "params": [[p.name, p.type_name] for p in s.params],
                "premises": [_fmt_claim_ref(p) for p in s.premises],
                "conclusion": _fmt_claim_ref(s.conclusion),
                "confidence": s.confidence,
                "cqs": [[cq.name, _fmt_claim_ref(cq.trigger), cq.question] for cq in s.critical_questions],
            }
            for fqn, s in sorted(checked.schemes.items())
        ],
        "args": [
            {
                "fqn": fqn,
                "role": a.role,
                "target_arg": a.target_arg,
                "target_step": a.target_step,
                "conclusion": a.conclusion.key if a.conclusion else None,
                "leaves": list(a.leaves),
                "used_claims": list(a.used_claims),
                "used_args": list(a.used_args),
                "holes": [[h.step_name, h.claim_key, h.description] for h in a.holes],
                "trace": [norm_trace(t) for t in a.steps_trace],
            }
            for fqn, a in sorted(checked.args.items())
        ],
        "prefers": sorted(
            [
                {
                    "higher": p.higher,
                    "lower": p.lower,
                    "level": p.level,
                    "justification": p.justification,
                }
                for p in checked.prefers
            ],
            key=lambda d: (d["level"], d["higher"], d["lower"], d["justification"]),
        ),
    }

    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(encoded).hexdigest()}"
