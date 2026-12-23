"""Static analysis, type checking, dependency tracking, and cycle detection for Dialectic."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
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
    RuleDecl,
    RuleKind,
    SchemeDecl,
    StatusKind,
    TermExpr,
    TopDecl,
    TypeDecl,
    UseStmt,
)
from dialectic.diagnostics import Diagnostic, Severity, Span, SYNTHETIC_SPAN
from dialectic.loader import LoadedProject

BUILTIN_TYPES: frozenset[str] = frozenset({"Int", "Float", "Bool", "String", "Prop"})

INTERP_RE = re.compile(r"\{([A-Za-z_][A-Za-z0-9_]*)\}")
WORD_RE = re.compile(r"[A-Za-z0-9']+")
NEG_WORDS: frozenset[str] = frozenset(
    {
        "not",
        "no",
        "never",
        "none",
        "neither",
        "nor",
        "cannot",
        "cant",
        "isnt",
        "arent",
        "wasnt",
        "werent",
        "wont",
        "wouldnt",
        "shouldnt",
        "couldnt",
        "dont",
        "doesnt",
        "didnt",
        "hasnt",
        "havent",
        "hadnt",
        "false",
        "unlikely",
        "impossible",
        "fail",
        "fails",
        "failed",
        "without",
        "lack",
        "lacks",
    }
)


def join_ns(prefix: str, name: str) -> str:
    return f"{prefix}.{name}" if prefix else name


def _normalize_text(text: str) -> str:
    lowered = text.lower().strip()
    lowered = re.sub(r"^(it is not the case that|it is not true that|not true that)\s*[:,-]?\s*", "", lowered)
    tokens = WORD_RE.findall(lowered)
    return " ".join(tokens)


STOP_WORDS: frozenset[str] = frozenset(
    {
        "a",
        "an",
        "the",
        "is",
        "are",
        "was",
        "were",
        "be",
        "been",
        "that",
        "this",
        "it",
        "case",
        "true",
        "definitely",
        "certainly",
        "really",
        "actually",
        "very",
    }
)


def _polarity_signature(text: str) -> tuple[int, tuple[str, ...]]:
    tokens = [t.replace("'", "") for t in WORD_RE.findall(text.lower())]
    neg_count = 0
    content: list[str] = []
    for tok in tokens:
        if tok in NEG_WORDS:
            neg_count += 1
        elif tok.startswith(("un", "non", "dis", "im", "ir")) and len(tok) > 5:
            neg_count += 1
            content.append(tok)
        elif tok not in STOP_WORDS:
            content.append(tok)
    return neg_count % 2, tuple(sorted(set(content)))


@dataclass(frozen=True)
class GroundValue:
    type_name: str
    value: Any  # int, float, bool, str, or GroundClaim

    def format_value(self) -> str:
        if self.type_name == "String":
            return f'"{self.value}"'
        if self.type_name == "Bool":
            return "true" if self.value else "false"
        if isinstance(self.value, GroundClaim):
            return self.value.key
        return str(self.value)

    def format_interp(self) -> str:
        if isinstance(self.value, GroundClaim):
            return self.value.statement
        if isinstance(self.value, str) and self.type_name not in BUILTIN_TYPES and "." in self.value:
            return self.value.split(".")[-1]
        return str(self.value)


@dataclass(frozen=True)
class GroundClaim:
    fqn: str
    args: tuple[GroundValue, ...]
    negated: bool
    atom_key: str
    key: str
    statement: str

    def negate(self, custom_statement: str | None = None) -> GroundClaim:
        new_neg = not self.negated
        new_key = f"!{self.atom_key}" if new_neg else self.atom_key
        stmt = custom_statement if custom_statement is not None else (
            f"It is not the case that: {self.statement}" if new_neg else self.statement
        )
        return GroundClaim(
            fqn=self.fqn,
            args=self.args,
            negated=new_neg,
            atom_key=self.atom_key,
            key=new_key,
            statement=stmt,
        )


@dataclass(frozen=True)
class TypeSymbol:
    fqn: str
    variants: tuple[str, ...]
    span: Span


@dataclass(frozen=True)
class LetSymbol:
    fqn: str
    type_name: str
    value: GroundValue | None
    span: Span


@dataclass(frozen=True)
class ClaimSymbol:
    fqn: str
    ns: str
    params: tuple[Param, ...]
    statement: str
    meta: ClaimMeta
    span: Span


@dataclass(frozen=True)
class RuleSymbol:
    fqn: str
    ns: str
    kind: RuleKind
    params: tuple[Param, ...]
    premises: tuple[ClaimRef, ...]
    conclusion: ClaimRef
    statement: str | None
    unless: tuple[ClaimRef, ...]
    confidence: float | None
    span: Span


@dataclass(frozen=True)
class SchemeCQ:
    name: str
    trigger: ClaimRef
    question: str | None
    span: Span


@dataclass(frozen=True)
class SchemeSymbol:
    fqn: str
    ns: str
    kind: RuleKind
    params: tuple[Param, ...]
    premises: tuple[ClaimRef, ...]
    conclusion: ClaimRef
    statement: str | None
    confidence: float | None
    critical_questions: tuple[SchemeCQ, ...]
    span: Span


@dataclass(frozen=True)
class PremiseRecord:
    claim: GroundClaim
    status: StatusKind
    source: str | None
    confidence: float | None
    span: Span


@dataclass(frozen=True)
class HoleRecord:
    arg_fqn: str
    step_name: str | None
    claim_key: str | None
    description: str
    span: Span

    def sort_key(self) -> tuple[str, str, str, str]:
        return (self.arg_fqn, self.step_name or "", self.claim_key or "", self.description)


@dataclass(frozen=True)
class DefeasibleStepRecord:
    step_id: str
    rule_or_scheme_fqn: str
    is_scheme: bool
    args: tuple[GroundValue, ...]
    confidence: float | None
    triggers: tuple[tuple[str, GroundClaim, str | None], ...]  # (cq_or_unless_name, trigger_claim, text)
    span: Span


@dataclass(frozen=True)
class StepTraceNode:
    kind: str  # use | have | cases | by_contradiction | contradict | hole | conclude
    name: str | None
    claim_key: str | None
    detail: str
    is_rule_strict: bool
    children: tuple[StepTraceNode, ...] = ()


@dataclass
class CheckedArg:
    fqn: str
    ns: str
    role: str  # arg | rebut | undercut
    target_arg: str | None
    target_step: str | None
    conclusion: GroundClaim | None
    structural_status: str  # VALID | INCOMPLETE | INVALID
    is_rule_strict: bool
    leaves: tuple[str, ...]  # canonical GroundClaim.key of non-arg leaves
    used_claims: tuple[str, ...]  # claims referenced via `use` or `from`
    used_args: tuple[str, ...]  # top-level args referenced explicitly
    defeasible_steps: tuple[DefeasibleStepRecord, ...]
    holes: tuple[HoleRecord, ...]
    inline_assumptions: tuple[str, ...]  # undischarged `by assumption` steps
    step_names: frozenset[str]
    steps_trace: tuple[StepTraceNode, ...]
    statement: str | None
    span: Span


@dataclass(frozen=True)
class CheckedPrefer:
    higher: str
    lower: str
    level: str  # arg | rule
    justification: str
    span: Span


@dataclass
class CheckedProject:
    project: LoadedProject
    diagnostics: list[Diagnostic]
    types: dict[str, TypeSymbol]
    lets: dict[str, LetSymbol]
    claims: dict[str, ClaimSymbol]
    rules: dict[str, RuleSymbol]
    schemes: dict[str, SchemeSymbol]
    premises: dict[str, PremiseRecord]  # keyed by GroundClaim.key
    evaluated_claims: dict[str, GroundClaim]  # keyed by GroundClaim.key (positive atom or explicit claim)
    contraries: dict[str, set[str]]  # symmetric canonical claim keys
    args: dict[str, CheckedArg]
    prefers: list[CheckedPrefer]
    holes: list[HoleRecord]
    has_errors: bool
    referenced_decls: set[str]


class Checker:
    """Two-pass symbol registrar + type/structural checker."""

    def __init__(self, project: LoadedProject) -> None:
        self.project = project
        self.diagnostics: list[Diagnostic] = []
        self.types: dict[str, TypeSymbol] = {}
        self.lets: dict[str, LetSymbol] = {}
        self.claims: dict[str, ClaimSymbol] = {}
        self.rules: dict[str, RuleSymbol] = {}
        self.schemes: dict[str, SchemeSymbol] = {}
        self.raw_args: dict[str, tuple[ArgDecl, str]] = {}
        self.raw_premises: list[tuple[PremiseDecl, str]] = []
        self.raw_contraries: list[tuple[ContraryDecl, str]] = []
        self.raw_prefers: list[tuple[PreferDecl, str]] = []
        self.decl_owners: dict[str, tuple[str, Span]] = {}

        self.premises: dict[str, PremiseRecord] = {}
        self.evaluated_claims: dict[str, GroundClaim] = {}
        self.contraries: dict[str, set[str]] = {}
        self.args: dict[str, CheckedArg] = {}
        self.prefers: list[CheckedPrefer] = []
        self.holes: list[HoleRecord] = []
        self.referenced_decls: set[str] = set()

    def emit(
        self,
        severity: Severity,
        code: str,
        message: str,
        span: Span,
        hint: str | None = None,
        related: tuple[tuple[str, Span], ...] = (),
    ) -> None:
        self.diagnostics.append(
            Diagnostic(
                severity=severity,
                code=code,
                message=message,
                span=span,
                hint=hint,
                related=related,
            )
        )

    def _register_unique(self, fqn: str, kind: str, span: Span) -> bool:
        if fqn in self.decl_owners:
            prev_kind, prev_span = self.decl_owners[fqn]
            self.emit(
                Severity.ERROR,
                "E_DUPLICATE_DEF",
                f"Duplicate definition of '{fqn}' ({kind}); previously defined as {prev_kind}",
                span,
                related=((f"previous definition of '{fqn}'", prev_span),),
            )
            return False
        self.decl_owners[fqn] = (kind, span)
        return True

    def _resolve_in_ns(self, name: str, ns: str, table: dict[str, Any]) -> str | None:
        parts = ns.split(".") if ns else []
        for k in range(len(parts), -1, -1):
            prefix = ".".join(parts[:k])
            cand = join_ns(prefix, name)
            if cand in table:
                return cand
        if name in table:
            return name
        return None

    def _resolve_type(self, name: str, ns: str, span: Span) -> str | None:
        if name in BUILTIN_TYPES:
            return name
        res = self._resolve_in_ns(name, ns, self.types)
        if res is None:
            self.emit(Severity.ERROR, "E_UNRESOLVED_TYPE", f"Unknown type '{name}'", span)
        else:
            self.referenced_decls.add(res)
        return res

    def check(self) -> CheckedProject:
        # Pass 1: register all top-level symbols deterministically
        for mod_key in self.project.load_order:
            mod = self.project.modules[mod_key]
            base_ns = mod.alias or ""
            self._collect_decls(mod.program.decls, base_ns)

        # Pass 2: validate types, claims, rules, schemes
        for fqn in sorted(self.lets):
            self._check_let(fqn)
        for fqn in sorted(self.claims):
            self._check_claim_decl(fqn)
        for fqn in sorted(self.rules):
            self._check_rule_decl(fqn)
        for fqn in sorted(self.schemes):
            self._check_scheme_decl(fqn)

        # Pass 3: resolve ground premises & contraries
        self._process_claim_default_premises()
        for prem_decl, ns in self.raw_premises:
            self._process_premise(prem_decl, ns)
        for cont_decl, ns in self.raw_contraries:
            self._process_contrary(cont_decl, ns)

        # Pass 4: check all arguments
        for fqn in sorted(self.raw_args):
            decl, ns = self.raw_args[fqn]
            checked = self._check_arg(fqn, decl, ns)
            self.args[fqn] = checked
            self.holes.extend(checked.holes)

        # Pass 5: check preference declarations & cycles
        self._process_prefers()

        # Pass 6: validate undercutter/rebut targets, support cycles, strict contradictions, unused warnings
        self._validate_arg_targets()
        self._check_support_cycles()
        self._check_strict_contradictions()
        self._check_unused_decls()

        self.diagnostics.sort(key=lambda d: d.sort_key())
        self.holes.sort(key=lambda h: h.sort_key())
        has_errors = any(d.severity == Severity.ERROR for d in self.diagnostics)

        return CheckedProject(
            project=self.project,
            diagnostics=self.diagnostics,
            types=self.types,
            lets=self.lets,
            claims=self.claims,
            rules=self.rules,
            schemes=self.schemes,
            premises=self.premises,
            evaluated_claims=self.evaluated_claims,
            contraries=self.contraries,
            args=self.args,
            prefers=self.prefers,
            holes=self.holes,
            has_errors=has_errors,
            referenced_decls=self.referenced_decls,
        )

    def _collect_decls(self, decls: tuple[TopDecl, ...], ns: str) -> None:
        for d in decls:
            if isinstance(d, NamespaceDecl):
                self._collect_decls(d.decls, join_ns(ns, d.name))
            elif isinstance(d, TypeDecl):
                fqn = join_ns(ns, d.name)
                if fqn in BUILTIN_TYPES:
                    self.emit(Severity.ERROR, "E_RESERVED_TYPE", f"Cannot redefine builtin type '{fqn}'", d.span)
                    continue
                if self._register_unique(fqn, "type", d.span):
                    self.types[fqn] = TypeSymbol(fqn=fqn, variants=d.variants, span=d.span)
                    for v in d.variants:
                        vfqn = join_ns(ns, v)
                        if self._register_unique(vfqn, "enum variant", d.span):
                            self.lets[vfqn] = LetSymbol(
                                fqn=vfqn,
                                type_name=fqn,
                                value=GroundValue(fqn, v),
                                span=d.span,
                            )
            elif isinstance(d, LetDecl):
                fqn = join_ns(ns, d.name)
                if self._register_unique(fqn, "let", d.span):
                    self.lets[fqn] = LetSymbol(fqn=fqn, type_name=d.type_name, value=None, span=d.span)
                    # Save raw decl via attribute or second map
                    self._raw_lets[fqn] = (d, ns)
            elif isinstance(d, ClaimDecl):
                fqn = join_ns(ns, d.name)
                if d.implicit_statement and fqn in self.decl_owners:
                    # Shorthand `[ExistingClaim]` with metadata refines existing claim as a premise
                    self.raw_premises.append((PremiseDecl(ClaimRef(d.name, (), False, d.span), d.meta, d.span), ns))
                    continue
                if self._register_unique(fqn, "claim", d.span):
                    self.claims[fqn] = ClaimSymbol(
                        fqn=fqn,
                        ns=ns,
                        params=d.params,
                        statement=d.statement or "",
                        meta=d.meta,
                        span=d.span,
                    )
                    self._raw_claims[fqn] = d
            elif isinstance(d, PremiseDecl):
                self.raw_premises.append((d, ns))
            elif isinstance(d, ContraryDecl):
                self.raw_contraries.append((d, ns))
            elif isinstance(d, RuleDecl):
                fqn = join_ns(ns, d.name)
                if self._register_unique(fqn, "rule", d.span):
                    self.rules[fqn] = RuleSymbol(
                        fqn=fqn,
                        ns=ns,
                        kind=d.kind,
                        params=d.params,
                        premises=d.premises,
                        conclusion=d.conclusion,
                        statement=d.statement,
                        unless=d.unless,
                        confidence=d.confidence,
                        span=d.span,
                    )
            elif isinstance(d, SchemeDecl):
                fqn = join_ns(ns, d.name)
                if self._register_unique(fqn, "scheme", d.span):
                    self.schemes[fqn] = SchemeSymbol(
                        fqn=fqn,
                        ns=ns,
                        kind=d.kind,
                        params=d.params,
                        premises=d.premises,
                        conclusion=d.conclusion,
                        statement=d.statement,
                        confidence=d.confidence,
                        critical_questions=tuple(
                            SchemeCQ(cq.name, cq.trigger, cq.question, cq.span)
                            for cq in d.critical_questions
                        ),
                        span=d.span,
                    )
            elif isinstance(d, ArgDecl):
                fqn = join_ns(ns, d.name)
                if self._register_unique(fqn, "arg", d.span):
                    self.raw_args[fqn] = (d, ns)
            elif isinstance(d, PreferDecl):
                self.raw_prefers.append((d, ns))

    # Lazily initialized helper dicts in __init__? Let's keep them clean:
    @property
    def _raw_lets(self) -> dict[str, tuple[LetDecl, str]]:
        if not hasattr(self, "_raw_lets_map"):
            self._raw_lets_map: dict[str, tuple[LetDecl, str]] = {}
        return self._raw_lets_map

    @property
    def _raw_claims(self) -> dict[str, ClaimDecl]:
        if not hasattr(self, "_raw_claims_map"):
            self._raw_claims_map: dict[str, ClaimDecl] = {}
        return self._raw_claims_map

    def _check_params(self, params: tuple[Param, ...], ns: str) -> tuple[Param, ...]:
        seen: set[str] = set()
        resolved: list[Param] = []
        for p in params:
            if p.name in seen:
                self.emit(Severity.ERROR, "E_DUPLICATE_PARAM", f"Duplicate parameter '{p.name}'", p.span)
            seen.add(p.name)
            rtype = self._resolve_type(p.type_name, ns, p.span) or p.type_name
            resolved.append(Param(p.name, rtype, p.span))
        return tuple(resolved)

    def _check_interpolation(self, text: str, params: tuple[Param, ...], span: Span, label: str) -> None:
        param_names = {p.name for p in params}
        for match in INTERP_RE.finditer(text):
            var = match.group(1)
            if var not in param_names:
                self.emit(
                    Severity.ERROR,
                    "E_UNKNOWN_INTERP_VAR",
                    f"Interpolation placeholder '{{{var}}}' in {label} does not match any parameter",
                    span,
                    hint=f"Available parameters: {', '.join(sorted(param_names)) or 'none'}",
                )

    def _check_let(self, fqn: str) -> None:
        if fqn not in self._raw_lets:
            return
        decl, ns = self._raw_lets[fqn]
        rtype = self._resolve_type(decl.type_name, ns, decl.span)
        val: GroundValue | None = None
        if decl.value is not None and rtype is not None:
            val = self._eval_ground_term(decl.value, rtype, ns, {})
        elif rtype is not None:
            val = GroundValue(rtype, fqn)
        self.lets[fqn] = LetSymbol(fqn=fqn, type_name=rtype or decl.type_name, value=val, span=decl.span)

    def _check_claim_decl(self, fqn: str) -> None:
        sym = self.claims[fqn]
        raw = self._raw_claims[fqn]
        resolved_params = self._check_params(sym.params, sym.ns)

        if raw.statement is None:
            self.emit(
                Severity.ERROR,
                "E_MISSING_STATEMENT",
                f"Claim '{fqn}' is missing a mandatory natural-language statement",
                sym.span,
                hint='Add a statement string, e.g. claim Name "Human-readable statement"',
            )
            stmt = fqn
        else:
            stmt = raw.statement
            self._check_interpolation(stmt, resolved_params, sym.span, f"claim '{fqn}'")

        meta = sym.meta
        if meta.negation is not None:
            self._check_interpolation(meta.negation, resolved_params, sym.span, f"negation of '{fqn}'")
            self._check_negation_text_pair(stmt, meta.negation, sym.span, fqn)

        if meta.confidence is not None and not (0.0 <= meta.confidence <= 1.0):
            self.emit(
                Severity.ERROR,
                "E_INVALID_CONFIDENCE",
                f"Confidence {meta.confidence} on claim '{fqn}' must be in [0.0, 1.0]",
                sym.span,
            )

        if meta.status == "empirical" and not meta.source:
            self.emit(
                Severity.WARNING,
                "W_MISSING_SOURCE",
                f"Empirical claim '{fqn}' has no 'source:' citation",
                sym.span,
                hint='Add source: "..." to make provenance traceable',
            )

        if meta.status == "hole":
            self.holes.append(
                HoleRecord(
                    arg_fqn="<claim>",
                    step_name=None,
                    claim_key=fqn,
                    description=f"Claim '{fqn}' marked as unresolved hole",
                    span=sym.span,
                )
            )

        self.claims[fqn] = ClaimSymbol(
            fqn=fqn,
            ns=sym.ns,
            params=resolved_params,
            statement=stmt,
            meta=meta,
            span=sym.span,
        )

    def _check_negation_text_pair(self, pos: str, neg: str, span: Span, label: str) -> None:
        norm_p = _normalize_text(pos)
        norm_n = _normalize_text(neg)
        if norm_p == norm_n and norm_p:
            self.emit(
                Severity.ERROR,
                "E_NEGATION_TEXT_CONFLICT",
                f"Declared negation text of {label} is identical to its positive statement",
                span,
                hint="Negation text must express the opposite claim rather than repeating the positive statement",
            )
            return
        pol_p, words_p = _polarity_signature(pos)
        pol_n, words_n = _polarity_signature(neg)
        if pol_p == pol_n and words_p == words_n and words_p:
            self.emit(
                Severity.WARNING,
                "W_NEGATION_TEXT_CONFLICT",
                f"Declared negation of {label} has the same polarity and vocabulary as its positive statement",
                span,
            )

    def _check_rule_decl(self, fqn: str) -> None:
        sym = self.rules[fqn]
        rparams = self._check_params(sym.params, sym.ns)
        param_env = {p.name: p.type_name for p in rparams}
        if sym.statement:
            self._check_interpolation(sym.statement, rparams, sym.span, f"rule '{fqn}'")
        if sym.confidence is not None and not (0.0 <= sym.confidence <= 1.0):
            self.emit(Severity.ERROR, "E_INVALID_CONFIDENCE", f"Confidence on rule '{fqn}' must be in [0.0, 1.0]", sym.span)
        for pref in sym.premises:
            self._typecheck_claim_pattern(pref, sym.ns, param_env)
        self._typecheck_claim_pattern(sym.conclusion, sym.ns, param_env)
        for u in sym.unless:
            self._typecheck_claim_pattern(u, sym.ns, param_env)
        self.rules[fqn] = RuleSymbol(
            fqn=fqn,
            ns=sym.ns,
            kind=sym.kind,
            params=rparams,
            premises=sym.premises,
            conclusion=sym.conclusion,
            statement=sym.statement,
            unless=sym.unless,
            confidence=sym.confidence,
            span=sym.span,
        )

    def _check_scheme_decl(self, fqn: str) -> None:
        sym = self.schemes[fqn]
        rparams = self._check_params(sym.params, sym.ns)
        param_env = {p.name: p.type_name for p in rparams}
        if sym.statement:
            self._check_interpolation(sym.statement, rparams, sym.span, f"scheme '{fqn}'")
        if sym.confidence is not None and not (0.0 <= sym.confidence <= 1.0):
            self.emit(Severity.ERROR, "E_INVALID_CONFIDENCE", f"Confidence on scheme '{fqn}' must be in [0.0, 1.0]", sym.span)
        for pref in sym.premises:
            self._typecheck_claim_pattern(pref, sym.ns, param_env)
        self._typecheck_claim_pattern(sym.conclusion, sym.ns, param_env)
        for cq in sym.critical_questions:
            if sym.kind == "strict":
                self.emit(
                    Severity.ERROR,
                    "E_STRICT_CQ",
                    f"Strict scheme '{fqn}' cannot declare critical questions (use 'kind: defeasible')",
                    cq.span,
                )
            self._typecheck_claim_pattern(cq.trigger, sym.ns, param_env)
            if cq.question:
                self._check_interpolation(cq.question, rparams, cq.span, f"critical question '{cq.name}'")
        self.schemes[fqn] = SchemeSymbol(
            fqn=fqn,
            ns=sym.ns,
            kind=sym.kind,
            params=rparams,
            premises=sym.premises,
            conclusion=sym.conclusion,
            statement=sym.statement,
            confidence=sym.confidence,
            critical_questions=sym.critical_questions,
            span=sym.span,
        )

    def _typecheck_claim_pattern(self, cref: ClaimRef, ns: str, param_env: dict[str, str]) -> bool:
        if cref.name in param_env:
            if param_env[cref.name] != "Prop":
                self.emit(
                    Severity.ERROR,
                    "E_TYPE_MISMATCH",
                    f"Parameter '{cref.name}' has type '{param_env[cref.name]}', expected 'Prop' in claim position",
                    cref.span,
                )
                return False
            if cref.args:
                self.emit(Severity.ERROR, "E_ARITY_MISMATCH", f"Prop parameter '{cref.name}' takes no arguments", cref.span)
                return False
            return True

        cfqn = self._resolve_in_ns(cref.name, ns, self.claims)
        if cfqn is None:
            self.emit(Severity.ERROR, "E_UNRESOLVED_CLAIM", f"Unknown claim '{cref.name}'", cref.span)
            return False
        self.referenced_decls.add(cfqn)
        csym = self.claims[cfqn]
        if len(cref.args) != len(csym.params):
            self.emit(
                Severity.ERROR,
                "E_ARITY_MISMATCH",
                f"Claim '{cfqn}' expects {len(csym.params)} argument(s), got {len(cref.args)}",
                cref.span,
            )
            return False
        ok = True
        for arg_expr, p in zip(cref.args, csym.params):
            if not self._typecheck_term_pattern(arg_expr, p.type_name, ns, param_env):
                ok = False
        return ok

    def _typecheck_term_pattern(self, expr: TermExpr, expected_type: str, ns: str, param_env: dict[str, str]) -> bool:
        if isinstance(expr, LiteralExpr):
            if expr.kind != expected_type:
                self.emit(
                    Severity.ERROR,
                    "E_TYPE_MISMATCH",
                    f"Expected type '{expected_type}', got literal of type '{expr.kind}'",
                    expr.span,
                )
                return False
            return True
        if isinstance(expr, IdentExpr):
            if expr.name in param_env:
                actual = param_env[expr.name]
                if actual != expected_type:
                    self.emit(
                        Severity.ERROR,
                        "E_TYPE_MISMATCH",
                        f"Parameter '{expr.name}' has type '{actual}', expected '{expected_type}'",
                        expr.span,
                    )
                    return False
                return True
            if expected_type == "Prop":
                cfqn = self._resolve_in_ns(expr.name, ns, self.claims)
                if cfqn is not None:
                    self.referenced_decls.add(cfqn)
                    if len(self.claims[cfqn].params) != 0:
                        self.emit(
                            Severity.ERROR,
                            "E_ARITY_MISMATCH",
                            f"Claim '{cfqn}' requires {len(self.claims[cfqn].params)} arguments when passed as Prop",
                            expr.span,
                        )
                        return False
                    return True
            lfqn = self._resolve_in_ns(expr.name, ns, self.lets)
            if lfqn is not None:
                self.referenced_decls.add(lfqn)
                actual = self.lets[lfqn].type_name
                if actual != expected_type:
                    self.emit(
                        Severity.ERROR,
                        "E_TYPE_MISMATCH",
                        f"Constant '{lfqn}' has type '{actual}', expected '{expected_type}'",
                        expr.span,
                    )
                    return False
                return True
            self.emit(Severity.ERROR, "E_UNRESOLVED_SYMBOL", f"Unresolved identifier '{expr.name}'", expr.span)
            return False
        if isinstance(expr, ClaimRef):
            if expected_type != "Prop":
                self.emit(
                    Severity.ERROR,
                    "E_TYPE_MISMATCH",
                    f"Claim expression cannot be passed to parameter of type '{expected_type}'",
                    expr.span,
                )
                return False
            return self._typecheck_claim_pattern(expr, ns, param_env)
        return False

    def _eval_ground_term(
        self, expr: TermExpr, expected_type: str | None, ns: str, subst: dict[str, GroundValue]
    ) -> GroundValue | None:
        if isinstance(expr, LiteralExpr):
            if expected_type and expr.kind != expected_type:
                self.emit(
                    Severity.ERROR,
                    "E_TYPE_MISMATCH",
                    f"Expected '{expected_type}', got '{expr.kind}'",
                    expr.span,
                )
                return None
            return GroundValue(expr.kind, expr.value)

        if isinstance(expr, IdentExpr):
            if expr.name in subst:
                gv = subst[expr.name]
                if expected_type and gv.type_name != expected_type:
                    self.emit(
                        Severity.ERROR,
                        "E_TYPE_MISMATCH",
                        f"Argument '{expr.name}' has type '{gv.type_name}', expected '{expected_type}'",
                        expr.span,
                    )
                    return None
                return gv
            if expected_type == "Prop":
                cfqn = self._resolve_in_ns(expr.name, ns, self.claims)
                if cfqn is not None:
                    gc = self._instantiate_claim(
                        ClaimRef(expr.name, (), False, expr.span), ns, subst, register=False
                    )
                    return GroundValue("Prop", gc) if gc else None
            lfqn = self._resolve_in_ns(expr.name, ns, self.lets)
            if lfqn is not None:
                self.referenced_decls.add(lfqn)
                lsym = self.lets[lfqn]
                if expected_type and lsym.type_name != expected_type:
                    self.emit(
                        Severity.ERROR,
                        "E_TYPE_MISMATCH",
                        f"Constant '{lfqn}' has type '{lsym.type_name}', expected '{expected_type}'",
                        expr.span,
                    )
                    return None
                return lsym.value or GroundValue(lsym.type_name, lfqn)
            self.emit(Severity.ERROR, "E_UNRESOLVED_SYMBOL", f"Unknown identifier '{expr.name}'", expr.span)
            return None

        if isinstance(expr, ClaimRef):
            if expected_type and expected_type != "Prop":
                self.emit(
                    Severity.ERROR,
                    "E_TYPE_MISMATCH",
                    f"Claim expression cannot satisfy parameter of type '{expected_type}'",
                    expr.span,
                )
                return None
            gc = self._instantiate_claim(expr, ns, subst, register=False)
            return GroundValue("Prop", gc) if gc else None

        return None

    def _instantiate_claim(
        self,
        cref: ClaimRef,
        ns: str,
        subst: dict[str, GroundValue],
        register: bool = True,
    ) -> GroundClaim | None:
        if cref.name in subst and not cref.args:
            gv = subst[cref.name]
            if gv.type_name != "Prop" or not isinstance(gv.value, GroundClaim):
                self.emit(Severity.ERROR, "E_TYPE_MISMATCH", f"'{cref.name}' is not a Prop claim", cref.span)
                return None
            gc: GroundClaim = gv.value
            if cref.negated:
                gc = self._negate_with_custom_text(gc)
            if register:
                self._record_evaluated_claim(gc)
            return gc

        cfqn = self._resolve_in_ns(cref.name, ns, self.claims)
        if cfqn is None:
            close = difflib.get_close_matches(cref.name, sorted(self.claims), n=2, cutoff=0.55)
            hint = f"Did you mean '{close[0]}'?" if close else None
            self.emit(Severity.ERROR, "E_UNRESOLVED_CLAIM", f"Unknown claim '{cref.name}'", cref.span, hint=hint)
            return None
        self.referenced_decls.add(cfqn)
        csym = self.claims[cfqn]
        if len(cref.args) != len(csym.params):
            self.emit(
                Severity.ERROR,
                "E_ARITY_MISMATCH",
                f"Claim '{cfqn}' expects {len(csym.params)} argument(s), got {len(cref.args)}",
                cref.span,
            )
            return None

        gvals: list[GroundValue] = []
        interp_map: dict[str, str] = {}
        for arg_expr, param in zip(cref.args, csym.params):
            gv = self._eval_ground_term(arg_expr, param.type_name, ns, subst)
            if gv is None:
                return None
            gvals.append(gv)
            interp_map[param.name] = gv.format_interp()

        args_tuple = tuple(gvals)
        if args_tuple:
            args_str = ", ".join(v.format_value() for v in args_tuple)
            atom_key = f"{cfqn}({args_str})"
        else:
            atom_key = cfqn

        pos_stmt = INTERP_RE.sub(lambda m: interp_map.get(m.group(1), m.group(0)), csym.statement)
        pos_gc = GroundClaim(
            fqn=cfqn,
            args=args_tuple,
            negated=False,
            atom_key=atom_key,
            key=atom_key,
            statement=pos_stmt,
        )
        if cref.negated:
            neg_stmt = None
            if csym.meta.negation is not None:
                neg_stmt = INTERP_RE.sub(lambda m: interp_map.get(m.group(1), m.group(0)), csym.meta.negation)
            gc_out = pos_gc.negate(custom_statement=neg_stmt)
        else:
            gc_out = pos_gc

        if register:
            self._record_evaluated_claim(gc_out)
        return gc_out

    def _negate_with_custom_text(self, gc: GroundClaim) -> GroundClaim:
        if not gc.negated and gc.fqn in self.claims:
            csym = self.claims[gc.fqn]
            if csym.meta.negation is not None:
                interp_map = {p.name: v.format_interp() for p, v in zip(csym.params, gc.args)}
                neg_stmt = INTERP_RE.sub(lambda m: interp_map.get(m.group(1), m.group(0)), csym.meta.negation)
                return gc.negate(custom_statement=neg_stmt)
        if gc.negated and gc.fqn in self.claims:
            csym = self.claims[gc.fqn]
            interp_map = {p.name: v.format_interp() for p, v in zip(csym.params, gc.args)}
            pos_stmt = INTERP_RE.sub(lambda m: interp_map.get(m.group(1), m.group(0)), csym.statement)
            return gc.negate(custom_statement=pos_stmt)
        return gc.negate()

    def _record_evaluated_claim(self, gc: GroundClaim) -> None:
        if gc.key not in self.evaluated_claims:
            self.evaluated_claims[gc.key] = gc
        if not gc.negated and gc.key not in self.premises and gc.fqn in self.claims:
            csym = self.claims[gc.fqn]
            if csym.meta.status and csym.meta.status != "claim":
                self.premises[gc.key] = PremiseRecord(
                    claim=gc,
                    status=csym.meta.status,
                    source=csym.meta.source,
                    confidence=csym.meta.confidence,
                    span=csym.span,
                )
        # Always register positive counterpart if ground 0-arity or instantiated
        if gc.negated and gc.atom_key not in self.evaluated_claims:
            pos = self._negate_with_custom_text(gc)
            self._record_evaluated_claim(pos)

    def _process_claim_default_premises(self) -> None:
        for fqn in sorted(self.claims):
            csym = self.claims[fqn]
            if len(csym.params) == 0:
                gc = GroundClaim(
                    fqn=fqn,
                    args=(),
                    negated=False,
                    atom_key=fqn,
                    key=fqn,
                    statement=csym.statement,
                )
                self._record_evaluated_claim(gc)
                if csym.meta.status and csym.meta.status != "claim":
                    self.premises[gc.key] = PremiseRecord(
                        claim=gc,
                        status=csym.meta.status,
                        source=csym.meta.source,
                        confidence=csym.meta.confidence,
                        span=csym.span,
                    )
                if csym.meta.contrary is not None:
                    other = self._instantiate_claim(csym.meta.contrary, csym.ns, {}, register=True)
                    if other is not None:
                        self._add_contrary(gc, other, csym.span)

    def _process_premise(self, decl: PremiseDecl, ns: str) -> None:
        meta = decl.meta
        status: StatusKind = meta.status or "assumption"
        if meta.confidence is not None and not (0.0 <= meta.confidence <= 1.0):
            self.emit(Severity.ERROR, "E_INVALID_CONFIDENCE", f"Confidence on premise '{decl.claim.name}' must be in [0.0, 1.0]", decl.span)
        if status == "empirical" and not meta.source:
            self.emit(Severity.WARNING, "W_MISSING_SOURCE", f"Empirical premise '{decl.claim.name}' has no 'source:' citation", decl.span)
        gc = self._instantiate_claim(decl.claim, ns, {}, register=True)
        if gc is None:
            return
        if meta.status is None:
            self.emit(
                Severity.WARNING,
                "W_IMPLICIT_ASSUMPTION",
                f"Premise '{gc.key}' has no explicit 'status:', defaulting to 'assumption'",
                decl.span,
                hint="Declare status: axiom | empirical | conceded | contested | assumption",
            )
        if status == "hole":
            self.holes.append(
                HoleRecord(
                    arg_fqn="<premise>",
                    step_name=None,
                    claim_key=gc.key,
                    description=f"Premise '{gc.key}' marked as unresolved hole",
                    span=decl.span,
                )
            )
        if gc.key in self.premises:
            prev = self.premises[gc.key]
            if prev.status != status:
                self.emit(
                    Severity.ERROR,
                    "E_CONFLICTING_PREMISE_STATUS",
                    f"Premise '{gc.key}' declared with conflicting status '{status}' (was '{prev.status}')",
                    decl.span,
                    related=(("previous premise declaration", prev.span),),
                )
                return
        self.premises[gc.key] = PremiseRecord(
            claim=gc,
            status=status,
            source=meta.source,
            confidence=meta.confidence,
            span=decl.span,
        )

    def _add_contrary(self, left: GroundClaim, right: GroundClaim, span: Span) -> None:
        if left.key == right.key:
            self.emit(Severity.ERROR, "E_SELF_CONTRARY", f"Claim '{left.key}' cannot be contrary to itself", span)
            return
        self._check_negation_text_pair(left.statement, right.statement, span, f"contrary '{left.key}' vs '{right.key}'")
        self.contraries.setdefault(left.key, set()).add(right.key)
        self.contraries.setdefault(right.key, set()).add(left.key)

    def _process_contrary(self, decl: ContraryDecl, ns: str) -> None:
        left = self._instantiate_claim(decl.left, ns, {}, register=True)
        right = self._instantiate_claim(decl.right, ns, {}, register=True)
        if left and right:
            self._add_contrary(left, right, decl.span)

    def _are_contrary(self, a: GroundClaim, b: GroundClaim) -> bool:
        if a.atom_key == b.atom_key and a.negated != b.negated:
            return True
        if b.key in self.contraries.get(a.key, ()):
            return True
        return False

    # ------------------------------------------------------------------
    # Argument body checking
    # ------------------------------------------------------------------
    def _check_arg(self, fqn: str, decl: ArgDecl, ns: str) -> CheckedArg:
        target_gc: GroundClaim | None = None
        if decl.conclusion is not None:
            target_gc = self._instantiate_claim(decl.conclusion, ns, {}, register=True)

        @dataclass
        class Binding:
            claim: GroundClaim
            is_rule_strict: bool
            leaves: set[str]
            used_claims: set[str]
            used_args: set[str]
            defeasible_steps: list[DefeasibleStepRecord]
            holes: list[HoleRecord]
            inline_assumptions: set[str]
            is_discharged_local: bool = False
            referenced: bool = False

        @dataclass
        class BlockOutcome:
            final_claim: GroundClaim | None
            is_rule_strict: bool
            leaves: set[str]
            used_claims: set[str]
            used_args: set[str]
            defeasible_steps: list[DefeasibleStepRecord]
            holes: list[HoleRecord]
            inline_assumptions: set[str]
            trace: list[StepTraceNode]
            has_error: bool

        all_step_names: set[str] = set()

        def resolve_ref_in_env(ref: str | ClaimRef, env: dict[str, Binding], span: Span) -> Binding | None:
            if isinstance(ref, ClaimRef):
                gc = self._instantiate_claim(ref, ns, {}, register=True)
                if gc is None:
                    return None
                # Check if already bound in env matching claim
                for bname, bval in env.items():
                    if bval.claim.key == gc.key:
                        bval.referenced = True
                        return bval
                return Binding(
                    claim=gc,
                    is_rule_strict=True,
                    leaves={gc.key} if gc.key in self.premises or not self._has_proving_args(gc.key) else set(),
                    used_claims={gc.key},
                    used_args=set(),
                    defeasible_steps=[],
                    holes=[],
                    inline_assumptions=set(),
                )
            # String identifier: local binding, top-level arg, or 0-arity claim!
            if ref in env:
                env[ref].referenced = True
                return env[ref]
            afqn = self._resolve_in_ns(ref, ns, self.raw_args)
            if afqn is not None:
                # Top-level arg reference!
                self.referenced_decls.add(afqn)
                adecl, ans = self.raw_args[afqn]
                if adecl.conclusion is None:
                    self.emit(Severity.ERROR, "E_USE_UNDERCUT_NO_CLAIM", f"Undercut '{afqn}' has no declared claim to use as premise", span)
                    return None
                gc = self._instantiate_claim(adecl.conclusion, ans, {}, register=True)
                if gc is None:
                    return None
                return Binding(
                    claim=gc,
                    is_rule_strict=True,
                    leaves=set(),
                    used_claims={gc.key},
                    used_args={afqn},
                    defeasible_steps=[],
                    holes=[],
                    inline_assumptions=set(),
                )
            cfqn = self._resolve_in_ns(ref, ns, self.claims)
            if cfqn is not None:
                self.referenced_decls.add(cfqn)
                gc = self._instantiate_claim(ClaimRef(ref, (), False, span), ns, {}, register=True)
                if gc is None:
                    return None
                return Binding(
                    claim=gc,
                    is_rule_strict=True,
                    leaves={gc.key} if gc.key in self.premises or not self._has_proving_args(gc.key) else set(),
                    used_claims={gc.key},
                    used_args=set(),
                    defeasible_steps=[],
                    holes=[],
                    inline_assumptions=set(),
                )
            self.emit(Severity.ERROR, "E_UNRESOLVED_REF", f"Unresolved step, argument, or claim '{ref}'", span)
            return None

        def check_justification(
            just: Justification,
            expected_claim: GroundClaim | None,
            env: dict[str, Binding],
            step_id: str,
        ) -> tuple[Binding | None, StepTraceNode, bool]:
            if isinstance(just, JustHole):
                if expected_claim is None:
                    self.emit(Severity.ERROR, "E_HOLE_NEEDS_CLAIM", "Cannot infer claim type for 'hole' without target claim", just.span)
                    return None, StepTraceNode("hole", step_id, None, just.description, False), True
                hrec = HoleRecord(
                    arg_fqn=fqn,
                    step_name=step_id,
                    claim_key=expected_claim.key,
                    description=just.description,
                    span=just.span,
                )
                return (
                    Binding(
                        claim=expected_claim,
                        is_rule_strict=False,
                        leaves=set(),
                        used_claims=set(),
                        used_args=set(),
                        defeasible_steps=[],
                        holes=[hrec],
                        inline_assumptions=set(),
                    ),
                    StepTraceNode("hole", step_id, expected_claim.key, f"hole: {just.description}", False),
                    False,
                )

            if isinstance(just, JustAssumption):
                if expected_claim is None:
                    self.emit(Severity.ERROR, "E_ASSUMPTION_NEEDS_CLAIM", "Cannot infer claim for 'by assumption'", just.span)
                    return None, StepTraceNode("assumption", step_id, None, "assumption", False), True
                self.emit(
                    Severity.WARNING,
                    "W_UNVERIFIED_ASSUMPTION",
                    f"Step '{step_id}' relies on unverified 'by assumption'",
                    just.span,
                    hint="Use a top-level premise or discharge inside 'cases' / 'by_contradiction'",
                )
                return (
                    Binding(
                        claim=expected_claim,
                        is_rule_strict=False,
                        leaves=set(),
                        used_claims=set(),
                        used_args=set(),
                        defeasible_steps=[],
                        holes=[],
                        inline_assumptions={expected_claim.key},
                    ),
                    StepTraceNode("assumption", step_id, expected_claim.key, "unverified assumption", False),
                    False,
                )

            if isinstance(just, JustRef):
                b = resolve_ref_in_env(just.target, env, just.span)
                if b is None:
                    return None, StepTraceNode("ref", step_id, None, just.target, False), True
                if expected_claim is not None and b.claim.key != expected_claim.key:
                    self.emit(
                        Severity.ERROR,
                        "E_CONCLUSION_MISMATCH",
                        f"Step references '{b.claim.key}', expected '{expected_claim.key}'",
                        just.span,
                    )
                    return None, StepTraceNode("ref", step_id, b.claim.key, just.target, False), True
                return (
                    Binding(
                        claim=b.claim,
                        is_rule_strict=b.is_rule_strict,
                        leaves=set(b.leaves),
                        used_claims=set(b.used_claims),
                        used_args=set(b.used_args),
                        defeasible_steps=list(b.defeasible_steps),
                        holes=list(b.holes),
                        inline_assumptions=set(b.inline_assumptions),
                    ),
                    StepTraceNode("ref", step_id, b.claim.key, f"from {just.target}", b.is_rule_strict),
                    False,
                )

            if isinstance(just, JustDirect):
                if expected_claim is None:
                    if decl.role != "undercut":
                        self.emit(Severity.ERROR, "E_DIRECT_NEEDS_CLAIM", f"Argument '{fqn}' must declare '- therefore: <Claim>'", just.span)
                        return None, StepTraceNode("direct", step_id, None, "missing conclusion", False), True
                    out_claim = GroundClaim(
                        f"<undercut:{fqn}>",
                        (),
                        False,
                        f"<undercut:{fqn}>",
                        f"<undercut:{fqn}>",
                        decl.statement or f"Undercut by {fqn}",
                    )
                else:
                    out_claim = expected_claim
                if just.confidence is not None and not (0.0 <= just.confidence <= 1.0):
                    self.emit(Severity.ERROR, "E_INVALID_CONFIDENCE", f"Confidence on argument '{fqn}' must be in [0.0, 1.0]", just.span)
                leaves: set[str] = set()
                used_claims: set[str] = set()
                used_args: set[str] = set()
                def_steps: list[DefeasibleStepRecord] = []
                holes: list[HoleRecord] = []
                assumptions: set[str] = set()
                all_strict = just.kind == "strict"

                for fref in just.from_refs:
                    b = resolve_ref_in_env(fref, env, just.span)
                    if b is None:
                        return None, StepTraceNode("direct", step_id, out_claim.key, f"direct ({just.kind})", False), True
                    all_strict = all_strict and b.is_rule_strict
                    leaves |= b.leaves
                    used_claims |= b.used_claims
                    used_args |= b.used_args
                    def_steps.extend(b.defeasible_steps)
                    holes.extend(b.holes)
                    assumptions |= b.inline_assumptions

                if just.kind == "defeasible":
                    inst_triggers: list[tuple[str, GroundClaim, str | None]] = []
                    for i, upat in enumerate(just.unless):
                        ugc = self._instantiate_claim(upat, ns, {}, register=False)
                        if ugc is not None:
                            inst_triggers.append((f"unless:{i}", ugc, None))
                    def_steps.append(
                        DefeasibleStepRecord(
                            step_id=step_id,
                            rule_or_scheme_fqn=f"{fqn}#direct",
                            is_scheme=False,
                            args=(),
                            confidence=just.confidence,
                            triggers=tuple(inst_triggers),
                            span=just.span,
                        )
                    )

                detail = f"because ({just.kind}) [{', '.join(sorted(used_claims | leaves))}]"
                return (
                    Binding(
                        claim=out_claim,
                        is_rule_strict=all_strict,
                        leaves=leaves,
                        used_claims=used_claims,
                        used_args=used_args,
                        defeasible_steps=def_steps,
                        holes=holes,
                        inline_assumptions=assumptions,
                    ),
                    StepTraceNode("direct", step_id, out_claim.key, detail, all_strict),
                    False,
                )

            # JustRule: rule or scheme application
            assert isinstance(just, JustRule)
            rfqn = None
            sfqn = None
            if just.kind_hint in ("rule", "any"):
                rfqn = self._resolve_in_ns(just.name, ns, self.rules)
            if rfqn is None and just.kind_hint in ("scheme", "any"):
                sfqn = self._resolve_in_ns(just.name, ns, self.schemes)

            if rfqn is None and sfqn is None:
                cands = sorted(list(self.rules) + list(self.schemes))
                close = difflib.get_close_matches(just.name, cands, n=2, cutoff=0.55)
                hint = f"Did you mean '{close[0]}'?" if close else None
                self.emit(Severity.ERROR, "E_UNRESOLVED_RULE", f"Unknown rule or scheme '{just.name}'", just.span, hint=hint)
                return None, StepTraceNode("rule", step_id, None, just.name, False), True

            if rfqn is not None:
                self.referenced_decls.add(rfqn)
                rsym = self.rules[rfqn]
                params = rsym.params
                prem_patterns = rsym.premises
                conc_pattern = rsym.conclusion
                rkind = rsym.kind
                rconf = rsym.confidence
                rns = rsym.ns
                is_scheme = False
                triggers_raw = [(f"unless:{i}", u, None) for i, u in enumerate(rsym.unless)]
                app_fqn = rfqn
            else:
                assert sfqn is not None
                self.referenced_decls.add(sfqn)
                ssym = self.schemes[sfqn]
                params = ssym.params
                prem_patterns = ssym.premises
                conc_pattern = ssym.conclusion
                rkind = ssym.kind
                rconf = ssym.confidence
                rns = ssym.ns
                is_scheme = True
                triggers_raw = [(f"cq:{cq.name}", cq.trigger, cq.question) for cq in ssym.critical_questions]
                app_fqn = sfqn

            if len(just.args) != len(params):
                self.emit(
                    Severity.ERROR,
                    "E_ARITY_MISMATCH",
                    f"{'Scheme' if is_scheme else 'Rule'} '{app_fqn}' expects {len(params)} argument(s), got {len(just.args)}",
                    just.span,
                )
                return None, StepTraceNode("rule", step_id, None, app_fqn, False), True

            subst: dict[str, GroundValue] = {}
            for aexpr, param in zip(just.args, params):
                gv = self._eval_ground_term(aexpr, param.type_name, ns, {})
                if gv is None:
                    return None, StepTraceNode("rule", step_id, None, app_fqn, False), True
                subst[param.name] = gv

            inst_prems: list[GroundClaim] = []
            for ppat in prem_patterns:
                pgc = self._instantiate_claim(ppat, rns, subst, register=False)
                if pgc is None:
                    return None, StepTraceNode("rule", step_id, None, app_fqn, False), True
                inst_prems.append(pgc)

            inst_conc = self._instantiate_claim(conc_pattern, rns, subst, register=True)
            if inst_conc is None:
                return None, StepTraceNode("rule", step_id, None, app_fqn, False), True

            if expected_claim is not None and inst_conc.key != expected_claim.key:
                self.emit(
                    Severity.ERROR,
                    "E_CONCLUSION_MISMATCH",
                    f"{'Scheme' if is_scheme else 'Rule'} '{app_fqn}' concludes '{inst_conc.key}', expected '{expected_claim.key}'",
                    just.span,
                )
                return None, StepTraceNode("rule", step_id, inst_conc.key, app_fqn, False), True

            if len(just.from_refs) != len(inst_prems):
                self.emit(
                    Severity.ERROR,
                    "E_SCHEME_PREMISE_MISMATCH",
                    f"{'Scheme' if is_scheme else 'Rule'} '{app_fqn}' requires {len(inst_prems)} premise(s), got {len(just.from_refs)} in 'from [...]'",
                    just.span,
                    hint=f"Expected premises: {', '.join(p.key for p in inst_prems) or 'none'}",
                )
                return None, StepTraceNode("rule", step_id, inst_conc.key, app_fqn, False), True

            leaves: set[str] = set()
            used_claims: set[str] = set()
            used_args: set[str] = set()
            def_steps: list[DefeasibleStepRecord] = []
            holes: list[HoleRecord] = []
            assumptions: set[str] = set()
            all_strict = rkind == "strict"

            for idx, (fref, req_prem) in enumerate(zip(just.from_refs, inst_prems)):
                b = resolve_ref_in_env(fref, env, just.span)
                if b is None:
                    return None, StepTraceNode("rule", step_id, inst_conc.key, app_fqn, False), True
                if b.claim.key != req_prem.key:
                    self.emit(
                        Severity.ERROR,
                        "E_SCHEME_PREMISE_MISMATCH",
                        f"Premise #{idx + 1} of '{app_fqn}' expects '{req_prem.key}', got '{b.claim.key}'",
                        just.span,
                    )
                    return None, StepTraceNode("rule", step_id, inst_conc.key, app_fqn, False), True
                all_strict = all_strict and b.is_rule_strict
                leaves |= b.leaves
                used_claims |= b.used_claims
                used_args |= b.used_args
                def_steps.extend(b.defeasible_steps)
                holes.extend(b.holes)
                assumptions |= b.inline_assumptions

            if rkind == "defeasible":
                inst_triggers: list[tuple[str, GroundClaim, str | None]] = []
                for tname, tpat, tq in triggers_raw:
                    tgc = self._instantiate_claim(tpat, rns, subst, register=False)
                    if tgc is not None:
                        qinterp = INTERP_RE.sub(
                            lambda m: subst[m.group(1)].format_interp() if m.group(1) in subst else m.group(0),
                            tq,
                        ) if tq else None
                        inst_triggers.append((tname, tgc, qinterp))
                def_steps.append(
                    DefeasibleStepRecord(
                        step_id=step_id,
                        rule_or_scheme_fqn=app_fqn,
                        is_scheme=is_scheme,
                        args=tuple(subst[p.name] for p in params),
                        confidence=rconf,
                        triggers=tuple(inst_triggers),
                        span=just.span,
                    )
                )

            trace_detail = f"{'scheme' if is_scheme else 'rule'} {app_fqn} ({rkind})"
            return (
                Binding(
                    claim=inst_conc,
                    is_rule_strict=all_strict,
                    leaves=leaves,
                    used_claims=used_claims,
                    used_args=used_args,
                    defeasible_steps=def_steps,
                    holes=holes,
                    inline_assumptions=assumptions,
                ),
                StepTraceNode("rule" if not is_scheme else "scheme", step_id, inst_conc.key, trace_detail, all_strict),
                False,
            )

        def check_block(
            stmts: tuple[ArgStmt, ...],
            outer_env: dict[str, Binding],
            expected_target: GroundClaim | None,
            is_top_level: bool,
        ) -> BlockOutcome:
            env = {k: v for k, v in outer_env.items()}
            local_names: set[str] = set()
            leaves: set[str] = set()
            used_claims: set[str] = set()
            used_args: set[str] = set()
            def_steps: list[DefeasibleStepRecord] = []
            holes: list[HoleRecord] = []
            assumptions: set[str] = set()
            trace: list[StepTraceNode] = []
            has_error = False
            last_binding: Binding | None = None
            concluded_explicitly = False

            def bind(name: str, b: Binding, span: Span) -> None:
                if name in local_names:
                    self.emit(Severity.ERROR, "E_DUPLICATE_STEP", f"Duplicate step name '{name}' in argument '{fqn}'", span)
                local_names.add(name)
                all_step_names.add(name)
                env[name] = b

            for idx, st in enumerate(stmts):
                if concluded_explicitly:
                    if isinstance(st, HoleStmt) and last_binding is not None:
                        extra_hrec = HoleRecord(
                            arg_fqn=fqn,
                            step_name=f"_hole_{idx}",
                            claim_key=expected_target.key if expected_target else None,
                            description=st.description,
                            span=st.span,
                        )
                        last_binding = Binding(
                            claim=last_binding.claim,
                            is_rule_strict=last_binding.is_rule_strict,
                            leaves=set(last_binding.leaves),
                            used_claims=set(last_binding.used_claims),
                            used_args=set(last_binding.used_args),
                            defeasible_steps=list(last_binding.defeasible_steps),
                            holes=list(last_binding.holes) + [extra_hrec],
                            inline_assumptions=set(last_binding.inline_assumptions),
                        )
                        trace.append(StepTraceNode("hole", None, expected_target.key if expected_target else None, f"hole: {st.description}", False))
                        continue
                    self.emit(Severity.WARNING, "W_UNREACHABLE_STEP", "Statement after 'conclude' is unreachable", st.span)
                    continue

                if isinstance(st, UseStmt):
                    ref_target: str | ClaimRef = st.claim_ref if st.claim_ref is not None else (st.target_name or "")
                    b = resolve_ref_in_env(ref_target, env, st.span)
                    if b is None:
                        has_error = True
                        continue
                    bname = st.alias or (st.target_name.split(".")[-1] if st.target_name else f"_use_{idx}")
                    bind(bname, b, st.span)
                    trace.append(StepTraceNode("use", bname, b.claim.key, f"use {b.claim.key}", b.is_rule_strict))
                    last_binding = b

                elif isinstance(st, HaveStmt):
                    hclaim = self._instantiate_claim(st.claim, ns, {}, register=True)
                    if hclaim is None:
                        has_error = True
                        continue
                    if st.justification is not None:
                        hb, hnode, herr = check_justification(st.justification, hclaim, env, st.name)
                        if herr or hb is None:
                            has_error = True
                            continue
                        bind(st.name, hb, st.span)
                        trace.append(hnode)
                        last_binding = hb
                    else:
                        sub = check_block(st.sub_steps, env, hclaim, is_top_level=False)
                        if sub.has_error or sub.final_claim is None:
                            has_error = True
                            continue
                        if sub.final_claim.key != hclaim.key:
                            self.emit(
                                Severity.ERROR,
                                "E_CONCLUSION_MISMATCH",
                                f"Sub-block for '{st.name}' concluded '{sub.final_claim.key}', expected '{hclaim.key}'",
                                st.span,
                            )
                            has_error = True
                            continue
                        hb = Binding(
                            claim=hclaim,
                            is_rule_strict=sub.is_rule_strict,
                            leaves=sub.leaves,
                            used_claims=sub.used_claims,
                            used_args=sub.used_args,
                            defeasible_steps=sub.defeasible_steps,
                            holes=sub.holes,
                            inline_assumptions=sub.inline_assumptions,
                        )
                        bind(st.name, hb, st.span)
                        trace.append(
                            StepTraceNode("have", st.name, hclaim.key, f"have {st.name} : {hclaim.key}", sub.is_rule_strict, tuple(sub.trace))
                        )
                        last_binding = hb

                elif isinstance(st, HoleStmt):
                    hrec = HoleRecord(
                        arg_fqn=fqn,
                        step_name=f"_hole_{idx}",
                        claim_key=expected_target.key if expected_target else None,
                        description=st.description,
                        span=st.span,
                    )
                    sib_leaves: set[str] = set()
                    sib_claims: set[str] = set()
                    sib_args: set[str] = set()
                    sib_defs: list[DefeasibleStepRecord] = []
                    sib_holes: list[HoleRecord] = [hrec]
                    sib_assumps: set[str] = set()
                    for lname in sorted(local_names):
                        lb = env[lname]
                        lb.referenced = True
                        sib_leaves |= lb.leaves
                        sib_claims |= lb.used_claims
                        sib_args |= lb.used_args
                        sib_defs.extend(lb.defeasible_steps)
                        sib_holes.extend(lb.holes)
                        sib_assumps |= lb.inline_assumptions
                    hb = Binding(
                        claim=expected_target or GroundClaim("<hole>", (), False, "<hole>", "<hole>", st.description),
                        is_rule_strict=False,
                        leaves=sib_leaves,
                        used_claims=sib_claims,
                        used_args=sib_args,
                        defeasible_steps=sib_defs,
                        holes=sib_holes,
                        inline_assumptions=sib_assumps,
                    )
                    trace.append(StepTraceNode("hole", None, expected_target.key if expected_target else None, f"hole: {st.description}", False))
                    last_binding = hb
                    concluded_explicitly = True

                elif isinstance(st, CasesStmt):
                    expected_branch_conds: list[GroundClaim] = []
                    extra_leaves: set[str] = set()
                    extra_claims: set[str] = set()
                    extra_args: set[str] = set()
                    extra_defs: list[DefeasibleStepRecord] = []
                    extra_holes: list[HoleRecord] = []
                    extra_assumps: set[str] = set()
                    exh_strict = True

                    if st.subject_claim is not None:
                        subj = self._instantiate_claim(st.subject_claim, ns, {}, register=False)
                        if subj is None:
                            has_error = True
                            continue
                        expected_branch_conds = [subj, self._negate_with_custom_text(subj)]
                    else:
                        for mc in st.multi_claims:
                            mgc = self._instantiate_claim(mc, ns, {}, register=False)
                            if mgc is None:
                                has_error = True
                            else:
                                expected_branch_conds.append(mgc)
                        if st.exhaustiveness is not None:
                            eb = resolve_ref_in_env(st.exhaustiveness, env, st.span)
                            if eb is None:
                                has_error = True
                            else:
                                extra_leaves |= eb.leaves
                                extra_claims |= eb.used_claims
                                extra_args |= eb.used_args
                                extra_defs.extend(eb.defeasible_steps)
                                extra_holes.extend(eb.holes)
                                extra_assumps |= eb.inline_assumptions
                                exh_strict = eb.is_rule_strict

                    if len(st.branches) != len(expected_branch_conds):
                        self.emit(
                            Severity.ERROR,
                            "E_CASES_MISMATCH",
                            f"'cases' expects {len(expected_branch_conds)} branch(es), got {len(st.branches)}",
                            st.span,
                        )
                        has_error = True
                        continue

                    seen_conds: set[str] = set()
                    branch_outcomes: list[BlockOutcome] = []
                    branch_traces: list[StepTraceNode] = []
                    branch_claims: set[str] = set()
                    expected_keys = {c.key for c in expected_branch_conds}

                    for br in st.branches:
                        cond_gc = self._instantiate_claim(br.condition, ns, {}, register=False)
                        if cond_gc is None:
                            has_error = True
                            continue
                        if cond_gc.key not in expected_keys:
                            self.emit(
                                Severity.ERROR,
                                "E_CASES_INVALID_BRANCH",
                                f"Case condition '{cond_gc.key}' is not one of the expected cases ({', '.join(sorted(expected_keys))})",
                                br.span,
                            )
                            has_error = True
                            continue
                        if cond_gc.key in seen_conds:
                            self.emit(Severity.ERROR, "E_CASES_DUPLICATE", f"Duplicate case branch for '{cond_gc.key}'", br.span)
                            has_error = True
                            continue
                        seen_conds.add(cond_gc.key)

                        branch_env = dict(env)
                        branch_env[br.binding] = Binding(
                            claim=cond_gc,
                            is_rule_strict=True,
                            leaves=set(),
                            used_claims=set(),
                            used_args=set(),
                            defeasible_steps=[],
                            holes=[],
                            inline_assumptions=set(),
                            is_discharged_local=True,
                        )
                        bout = check_block(br.steps, branch_env, expected_target, is_top_level=False)
                        if bout.has_error or bout.final_claim is None:
                            has_error = True
                        else:
                            branch_claims.add(bout.final_claim.key)
                            branch_outcomes.append(bout)
                            branch_traces.append(
                                StepTraceNode("case", br.binding, cond_gc.key, f"case {br.binding} : {cond_gc.key}", bout.is_rule_strict, tuple(bout.trace))
                            )

                    if not has_error and len(branch_claims) > 1:
                        self.emit(
                            Severity.ERROR,
                            "E_CASES_BRANCH_DISAGREE",
                            f"'cases' branches conclude different claims: {', '.join(sorted(branch_claims))}",
                            st.span,
                        )
                        has_error = True
                        continue

                    if not has_error and branch_outcomes:
                        out_claim = branch_outcomes[0].final_claim
                        assert out_claim is not None
                        cb_leaves = set(extra_leaves)
                        cb_claims = set(extra_claims)
                        cb_args = set(extra_args)
                        cb_defs = list(extra_defs)
                        cb_holes = list(extra_holes)
                        cb_assumps = set(extra_assumps)
                        cb_strict = exh_strict
                        for bo in branch_outcomes:
                            cb_leaves |= bo.leaves
                            cb_claims |= bo.used_claims
                            cb_args |= bo.used_args
                            cb_defs.extend(bo.defeasible_steps)
                            cb_holes.extend(bo.holes)
                            cb_assumps |= bo.inline_assumptions
                            cb_strict = cb_strict and bo.is_rule_strict
                        cb = Binding(
                            claim=out_claim,
                            is_rule_strict=cb_strict,
                            leaves=cb_leaves,
                            used_claims=cb_claims,
                            used_args=cb_args,
                            defeasible_steps=cb_defs,
                            holes=cb_holes,
                            inline_assumptions=cb_assumps,
                            referenced=True,
                        )
                        trace.append(StepTraceNode("cases", None, out_claim.key, f"cases -> {out_claim.key}", cb_strict, tuple(branch_traces)))
                        last_binding = cb

                elif isinstance(st, ByContradictionStmt):
                    if expected_target is None:
                        self.emit(
                            Severity.ERROR,
                            "E_RAA_NEEDS_TARGET",
                            "'by_contradiction' requires an explicit enclosing target claim",
                            st.span,
                        )
                        has_error = True
                        continue
                    assumed_gc = self._instantiate_claim(st.assumed, ns, {}, register=False)
                    if assumed_gc is None:
                        has_error = True
                        continue
                    if not self._are_contrary(assumed_gc, expected_target):
                        self.emit(
                            Severity.ERROR,
                            "E_RAA_NOT_NEGATION",
                            f"'by_contradiction' assumes '{assumed_gc.key}', which is not the negation/contrary of target '{expected_target.key}'",
                            st.span,
                        )
                        has_error = True
                        continue

                    raa_env = dict(env)
                    raa_env[st.binding] = Binding(
                        claim=assumed_gc,
                        is_rule_strict=True,
                        leaves=set(),
                        used_claims=set(),
                        used_args=set(),
                        defeasible_steps=[],
                        holes=[],
                        inline_assumptions=set(),
                        is_discharged_local=True,
                    )
                    rout = check_block(st.steps, raa_env, expected_target=None, is_top_level=False)
                    if rout.has_error or not rout.trace or rout.trace[-1].kind != "contradict":
                        if not rout.has_error:
                            self.emit(
                                Severity.ERROR,
                                "E_RAA_NO_CONTRADICTION",
                                "'by_contradiction' block must end with 'contradict <step1>, <step2>'",
                                st.span,
                            )
                        has_error = True
                        continue
                    if not rout.is_rule_strict:
                        self.emit(
                            Severity.WARNING,
                            "W_DEFEASIBLE_RAA",
                            "'by_contradiction' uses defeasible inference; conclusion is defeasible rather than deductively strict",
                            st.span,
                        )
                    rb = Binding(
                        claim=expected_target,
                        is_rule_strict=rout.is_rule_strict,
                        leaves=rout.leaves,
                        used_claims=rout.used_claims,
                        used_args=rout.used_args,
                        defeasible_steps=rout.defeasible_steps,
                        holes=rout.holes,
                        inline_assumptions=rout.inline_assumptions,
                        referenced=True,
                    )
                    trace.append(
                        StepTraceNode("by_contradiction", st.binding, expected_target.key, f"by_contradiction {st.binding} : {assumed_gc.key}", rout.is_rule_strict, tuple(rout.trace))
                    )
                    last_binding = rb

                elif isinstance(st, ContradictStmt):
                    b1 = resolve_ref_in_env(st.left, env, st.span)
                    b2 = resolve_ref_in_env(st.right, env, st.span)
                    if b1 is None or b2 is None:
                        has_error = True
                        continue
                    if not self._are_contrary(b1.claim, b2.claim):
                        self.emit(
                            Severity.ERROR,
                            "E_NOT_CONTRADICTORY",
                            f"'contradict {st.left}, {st.right}': '{b1.claim.key}' and '{b2.claim.key}' are not negations or declared contraries",
                            st.span,
                        )
                        has_error = True
                        continue
                    cb = Binding(
                        claim=b1.claim,
                        is_rule_strict=b1.is_rule_strict and b2.is_rule_strict,
                        leaves=b1.leaves | b2.leaves,
                        used_claims=b1.used_claims | b2.used_claims,
                        used_args=b1.used_args | b2.used_args,
                        defeasible_steps=b1.defeasible_steps + b2.defeasible_steps,
                        holes=b1.holes + b2.holes,
                        inline_assumptions=b1.inline_assumptions | b2.inline_assumptions,
                        referenced=True,
                    )
                    trace.append(StepTraceNode("contradict", None, None, f"contradict {b1.claim.key}, {b2.claim.key}", cb.is_rule_strict))
                    last_binding = cb
                    concluded_explicitly = True

                elif isinstance(st, ConcludeStmt):
                    if st.justification is not None:
                        cb, cnode, cerr = check_justification(st.justification, expected_target, env, "_conclude")
                        if cerr or cb is None:
                            has_error = True
                            continue
                        trace.append(StepTraceNode("conclude", None, cb.claim.key, cnode.detail, cb.is_rule_strict))
                        last_binding = cb
                        concluded_explicitly = True
                    else:
                        assert st.ref is not None
                        b = resolve_ref_in_env(st.ref, env, st.span)
                        if b is None:
                            has_error = True
                            continue
                        trace.append(StepTraceNode("conclude", st.ref, b.claim.key, f"conclude {st.ref}", b.is_rule_strict))
                        last_binding = b
                        concluded_explicitly = True

            if last_binding is None:
                if not has_error:
                    self.emit(Severity.ERROR, "E_EMPTY_ARGUMENT", f"Argument block in '{fqn}' produces no conclusion", decl.span)
                has_error = True
                return BlockOutcome(None, False, set(), set(), set(), [], [], set(), trace, True)

            # Check unused local steps (excluding the final step)
            for lname in sorted(local_names):
                b = env[lname]
                if not b.referenced and b is not last_binding:
                    self.emit(
                        Severity.WARNING,
                        "W_UNUSED_STEP",
                        f"Local step '{lname}' in argument '{fqn}' is never used",
                        decl.span,
                    )

            leaves = set(last_binding.leaves)
            used_claims = set(last_binding.used_claims)
            used_args = set(last_binding.used_args)
            def_steps = list(last_binding.defeasible_steps)
            holes = list(last_binding.holes)
            assumptions = set(last_binding.inline_assumptions)

            # Wait: also preserve holes from any steps in block if last_binding came from `conclude`?
            # Dependencies flow strictly through the proof DAG from last_binding!
            return BlockOutcome(
                final_claim=last_binding.claim,
                is_rule_strict=last_binding.is_rule_strict,
                leaves=leaves,
                used_claims=used_claims,
                used_args=used_args,
                defeasible_steps=def_steps,
                holes=holes,
                inline_assumptions=assumptions,
                trace=trace,
                has_error=has_error,
            )

        if decl.inline_just is not None:
            jb, jnode, jerr = check_justification(decl.inline_just, target_gc, {}, "_inline")
            if jerr or jb is None:
                return CheckedArg(
                    fqn=fqn,
                    ns=ns,
                    role=decl.role,
                    target_arg=decl.target_ref,
                    target_step=decl.target_step,
                    conclusion=target_gc,
                    structural_status="INVALID",
                    is_rule_strict=False,
                    leaves=(),
                    used_claims=(),
                    used_args=(),
                    defeasible_steps=(),
                    holes=(),
                    inline_assumptions=(),
                    step_names=frozenset(),
                    steps_trace=(jnode,),
                    statement=decl.statement,
                    span=decl.span,
                )
            final_gc = target_gc or jb.claim
            has_holes = bool(jb.holes or jb.inline_assumptions)
            is_firm = all(self._is_axiom_leaf(k) for k in jb.leaves)
            return CheckedArg(
                fqn=fqn,
                ns=ns,
                role=decl.role,
                target_arg=decl.target_ref,
                target_step=decl.target_step,
                conclusion=final_gc,
                structural_status="INCOMPLETE" if has_holes else "VALID",
                is_rule_strict=jb.is_rule_strict,
                leaves=tuple(sorted(jb.leaves)),
                used_claims=tuple(sorted(jb.used_claims)),
                used_args=tuple(sorted(jb.used_args)),
                defeasible_steps=tuple(jb.defeasible_steps),
                holes=tuple(sorted(jb.holes, key=lambda h: h.sort_key())),
                inline_assumptions=tuple(sorted(jb.inline_assumptions)),
                step_names=frozenset(),
                steps_trace=(jnode,),
                statement=decl.statement,
                span=decl.span,
            )

        out = check_block(decl.steps, {}, target_gc, is_top_level=True)
        final_gc = target_gc or out.final_claim
        if not out.has_error and target_gc is not None and out.final_claim is not None:
            if out.final_claim.key != target_gc.key and not out.holes:
                self.emit(
                    Severity.ERROR,
                    "E_CONCLUSION_MISMATCH",
                    f"Argument '{fqn}' concluded '{out.final_claim.key}', expected '{target_gc.key}'",
                    decl.span,
                )
                out.has_error = True

        if out.has_error:
            s_status = "INVALID"
        elif out.holes or out.inline_assumptions:
            s_status = "INCOMPLETE"
        else:
            s_status = "VALID"

        return CheckedArg(
            fqn=fqn,
            ns=ns,
            role=decl.role,
            target_arg=decl.target_ref,
            target_step=decl.target_step,
            conclusion=final_gc,
            structural_status=s_status,
            is_rule_strict=out.is_rule_strict,
            leaves=tuple(sorted(out.leaves)),
            used_claims=tuple(sorted(out.used_claims)),
            used_args=tuple(sorted(out.used_args)),
            defeasible_steps=tuple(out.defeasible_steps),
            holes=tuple(sorted(out.holes, key=lambda h: h.sort_key())),
            inline_assumptions=tuple(sorted(out.inline_assumptions)),
            step_names=frozenset(all_step_names),
            steps_trace=tuple(out.trace),
            statement=decl.statement,
            span=decl.span,
        )

    def _has_proving_args(self, claim_key: str) -> bool:
        for _, (adecl, ans) in self.raw_args.items():
            if adecl.conclusion is not None:
                # Quick syntactic match check without mutating diagnostics
                pass
        return False

    def _is_axiom_leaf(self, claim_key: str) -> bool:
        prem = self.premises.get(claim_key)
        return prem is not None and prem.status == "axiom"

    def _validate_arg_targets(self) -> None:
        # Helper to check transitive defeasible steps across used_args / used_claims
        claim_to_args: dict[str, list[str]] = {}
        for afqn, a in self.args.items():
            if a.conclusion is not None and a.role != "undercut" and a.structural_status != "INVALID":
                claim_to_args.setdefault(a.conclusion.key, []).append(afqn)

        def has_transitive_defeasible(afqn: str, visiting: set[str]) -> bool:
            if afqn in visiting:
                return False
            visiting.add(afqn)
            a = self.args[afqn]
            if a.defeasible_steps:
                return True
            if any(has_transitive_defeasible(ua, visiting) for ua in a.used_args):
                return True
            for uc in a.used_claims:
                if uc not in self.premises:
                    if any(has_transitive_defeasible(pa, visiting) for pa in claim_to_args.get(uc, ())):
                        return True
            return False

        # Resolve rebuts/undercuts targets and update CheckedArg.target_arg / target_step
        for fqn in sorted(self.args):
            arg = self.args[fqn]
            if arg.role == "rebut" and arg.target_arg is not None:
                t_fqn = self._resolve_in_ns(arg.target_arg, arg.ns, self.args)
                if t_fqn is None:
                    self.emit(Severity.ERROR, "E_UNRESOLVED_TARGET", f"Rebuttal '{fqn}' targets unknown argument '{arg.target_arg}'", arg.span)
                    arg.structural_status = "INVALID"
                else:
                    arg.target_arg = t_fqn
                    targ = self.args[t_fqn]
                    if arg.conclusion and targ.conclusion and not self._are_contrary(arg.conclusion, targ.conclusion):
                        self.emit(
                            Severity.ERROR,
                            "E_REBUT_NOT_CONTRARY",
                            f"Rebuttal '{fqn}' concludes '{arg.conclusion.key}', which does not negate or contradict '{t_fqn}' ('{targ.conclusion.key}')",
                            arg.span,
                        )
                        arg.structural_status = "INVALID"

            elif arg.role == "undercut" and arg.target_arg is not None:
                raw_target = arg.target_arg
                t_fqn = self._resolve_in_ns(raw_target, arg.ns, self.args)
                t_step: str | None = None
                if t_fqn is None and "." in raw_target:
                    base, step = raw_target.rsplit(".", 1)
                    t_fqn = self._resolve_in_ns(base, arg.ns, self.args)
                    t_step = step
                if t_fqn is None:
                    self.emit(Severity.ERROR, "E_UNRESOLVED_TARGET", f"Undercutter '{fqn}' targets unknown argument '{raw_target}'", arg.span)
                    arg.structural_status = "INVALID"
                    continue
                arg.target_arg = t_fqn
                arg.target_step = t_step
                targ = self.args[t_fqn]
                if t_step is not None and t_step not in targ.step_names:
                    self.emit(
                        Severity.ERROR,
                        "E_UNRESOLVED_STEP",
                        f"Undercutter '{fqn}' targets unknown step '{t_step}' in argument '{t_fqn}'",
                        arg.span,
                    )
                    arg.structural_status = "INVALID"
                    continue
                if t_step is not None:
                    has_def = any(ds.step_id == t_step for ds in targ.defeasible_steps)
                    if not has_def:
                        self.emit(
                            Severity.ERROR,
                            "E_UNDERCUT_STRICT",
                            f"Undercutter '{fqn}' cannot target strict step '{t_fqn}.{t_step}'",
                            arg.span,
                        )
                        arg.structural_status = "INVALID"
                else:
                    if not has_transitive_defeasible(t_fqn, set()) and targ.structural_status == "VALID":
                        self.emit(
                            Severity.ERROR,
                            "E_UNDERCUT_STRICT",
                            f"Undercutter '{fqn}' cannot undercut purely strict argument '{t_fqn}'",
                            arg.span,
                            hint="Strict deductive steps cannot be undercut; rebut or undermine an ordinary premise instead",
                        )
                        arg.structural_status = "INVALID"
                if arg.conclusion and targ.conclusion and self._are_contrary(arg.conclusion, targ.conclusion):
                    self.emit(
                        Severity.WARNING,
                        "W_UNDERCUT_LOOKS_LIKE_REBUTTAL",
                        f"Undercutter '{fqn}' concludes '{arg.conclusion.key}', which directly contradicts '{t_fqn}' ('{targ.conclusion.key}')",
                        arg.span,
                        hint="Use 'rebut' when arguing for the negation of the target's conclusion",
                    )

        # Also clean up `leaves` vs `used_claims`: if a claim is actually supported by another arg AND has NO leaf premise record,
        # remove it from `leaves`? Wait: if it has NO premise record AND NO supporting args, it remains an unargued leaf!
        concluded_keys: set[str] = {
            a.conclusion.key
            for a in self.args.values()
            if a.conclusion is not None and a.role != "undercut" and a.structural_status != "INVALID"
        }
        for arg in self.args.values():
            refined_leaves: list[str] = []
            for lk in arg.leaves:
                if lk in self.premises or lk not in concluded_keys:
                    refined_leaves.append(lk)
            arg.leaves = tuple(sorted(set(refined_leaves)))

    def _process_prefers(self) -> None:
        for pdecl, ns in self.raw_prefers:
            h_arg = self._resolve_in_ns(pdecl.higher, ns, self.args)
            l_arg = self._resolve_in_ns(pdecl.lower, ns, self.args)
            h_rule = self._resolve_in_ns(pdecl.higher, ns, self.rules) or self._resolve_in_ns(pdecl.higher, ns, self.schemes)
            l_rule = self._resolve_in_ns(pdecl.lower, ns, self.rules) or self._resolve_in_ns(pdecl.lower, ns, self.schemes)

            if h_arg and l_arg:
                if h_arg == l_arg:
                    self.emit(Severity.ERROR, "E_PREFERENCE_CYCLE", f"Self-preference '{h_arg} > {l_arg}'", pdecl.span)
                    continue
                self.prefers.append(CheckedPrefer(h_arg, l_arg, "arg", pdecl.justification, pdecl.span))
            elif h_rule and l_rule:
                if h_rule == l_rule:
                    self.emit(Severity.ERROR, "E_PREFERENCE_CYCLE", f"Self-preference '{h_rule} > {l_rule}'", pdecl.span)
                    continue
                self.referenced_decls.add(h_rule)
                self.referenced_decls.add(l_rule)
                self.prefers.append(CheckedPrefer(h_rule, l_rule, "rule", pdecl.justification, pdecl.span))
            elif (h_arg and l_rule) or (h_rule and l_arg):
                self.emit(
                    Severity.ERROR,
                    "E_PREFERENCE_TYPE_MISMATCH",
                    f"Preference '{pdecl.higher} > {pdecl.lower}' mixes an argument with a rule/scheme",
                    pdecl.span,
                )
            else:
                missing = pdecl.higher if not (h_arg or h_rule) else pdecl.lower
                self.emit(Severity.ERROR, "E_UNRESOLVED_PREFER_TARGET", f"Unknown argument, rule, or scheme '{missing}' in preference", pdecl.span)

        # Detect cycles separately in arg-level and rule-level preference graphs
        for lvl in ("arg", "rule"):
            edges: dict[str, list[tuple[str, Span]]] = {}
            for pr in self.prefers:
                if pr.level == lvl:
                    edges.setdefault(pr.higher, []).append((pr.lower, pr.span))
            self._find_cycles(edges, "E_PREFERENCE_CYCLE", f"{lvl} preference")

    def _find_cycles(self, adj: dict[str, list[tuple[str, Span]]], code: str, kind_label: str) -> None:
        state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
        stack: list[str] = []
        reported: set[tuple[str, ...]] = set()

        def dfs(u: str) -> None:
            state[u] = 1
            stack.append(u)
            for v, sp in sorted(adj.get(u, []), key=lambda x: x[0]):
                st = state.get(v, 0)
                if st == 1:
                    idx = stack.index(v)
                    cyc = stack[idx:] + [v]
                    # Canonical rotation to deduplicate identical cycle reports
                    core = cyc[:-1]
                    min_pos = min(range(len(core)), key=lambda i: core[i])
                    canon = tuple(core[min_pos:] + core[:min_pos])
                    if canon not in reported:
                        reported.add(canon)
                        self.emit(
                            Severity.ERROR,
                            code,
                            f"Circular {kind_label} detected: {' -> '.join(cyc)}",
                            sp,
                        )
                elif st == 0:
                    dfs(v)
            stack.pop()
            state[u] = 2

        for node in sorted(adj):
            if state.get(node, 0) == 0:
                dfs(node)

    def _check_support_cycles(self) -> None:
        # Map positive claim -> proving non-undercut args
        claim_to_args: dict[str, list[str]] = {}
        for afqn in sorted(self.args):
            a = self.args[afqn]
            if a.conclusion is not None and a.role != "undercut" and a.structural_status != "INVALID":
                claim_to_args.setdefault(a.conclusion.key, []).append(afqn)

        adj: dict[str, list[tuple[str, Span]]] = {}
        for afqn in sorted(self.args):
            a = self.args[afqn]
            deps: set[str] = set(a.used_args)
            for ck in a.used_claims:
                if ck not in self.premises:
                    for prov in claim_to_args.get(ck, ()):
                        deps.add(prov)
            if deps:
                adj[afqn] = [(d, a.span) for d in sorted(deps)]

        self._find_cycles(adj, "E_SUPPORT_CYCLE", "argument support")

    def _check_strict_contradictions(self) -> None:
        # Check axiom-vs-axiom contradictions and strict+firm arg contradictions
        axiom_keys = sorted(k for k, p in self.premises.items() if p.status == "axiom")
        for i, k1 in enumerate(axiom_keys):
            for k2 in axiom_keys[i + 1 :]:
                if self._are_contrary(self.premises[k1].claim, self.premises[k2].claim):
                    self.emit(
                        Severity.ERROR,
                        "E_STRICT_CONTRADICTION",
                        f"Contradictory axioms: '{k1}' and '{k2}'",
                        self.premises[k2].span,
                        related=((f"conflicting axiom '{k1}'", self.premises[k1].span),),
                    )

        # Propagate strict+firm status across valid args
        strict_firm: dict[str, bool] = {}

        def is_strict_firm(afqn: str, visiting: set[str]) -> bool:
            if afqn in strict_firm:
                return strict_firm[afqn]
            if afqn in visiting:
                return False
            visiting.add(afqn)
            a = self.args[afqn]
            if a.structural_status != "VALID" or not a.is_rule_strict or a.defeasible_steps:
                strict_firm[afqn] = False
                return False
            if any(not self._is_axiom_leaf(lk) for lk in a.leaves):
                strict_firm[afqn] = False
                return False
            # All used claims not in axioms must have a strict+firm supporting arg
            claim_to_args: dict[str, list[str]] = {}
            for xfqn, xa in self.args.items():
                if xa.conclusion and xa.role != "undercut" and xa.structural_status == "VALID":
                    claim_to_args.setdefault(xa.conclusion.key, []).append(xfqn)
            for ua in a.used_args:
                if not is_strict_firm(ua, visiting):
                    strict_firm[afqn] = False
                    return False
            for uc in a.used_claims:
                if self._is_axiom_leaf(uc):
                    continue
                if uc in self.premises:
                    strict_firm[afqn] = False
                    return False
                provs = claim_to_args.get(uc, ())
                if not provs or not any(is_strict_firm(p, visiting) for p in provs):
                    strict_firm[afqn] = False
                    return False
            strict_firm[afqn] = True
            return True

        sf_args = [afqn for afqn in sorted(self.args) if is_strict_firm(afqn, set()) and self.args[afqn].role != "undercut"]
        for i, a1 in enumerate(sf_args):
            c1 = self.args[a1].conclusion
            if c1 is None:
                continue
            for k in axiom_keys:
                if self._are_contrary(c1, self.premises[k].claim):
                    self.emit(
                        Severity.ERROR,
                        "E_STRICT_CONTRADICTION",
                        f"Strict argument '{a1}' concludes '{c1.key}', contradicting axiom '{k}'",
                        self.args[a1].span,
                        related=((f"axiom '{k}'", self.premises[k].span),),
                    )
            for a2 in sf_args[i + 1 :]:
                c2 = self.args[a2].conclusion
                if c2 and self._are_contrary(c1, c2):
                    self.emit(
                        Severity.ERROR,
                        "E_STRICT_CONTRADICTION",
                        f"Contradictory strict conclusions: '{a1}' ({c1.key}) vs '{a2}' ({c2.key})",
                        self.args[a2].span,
                        related=((f"conflicting strict argument '{a1}'", self.args[a1].span),),
                    )

    def _check_unused_decls(self) -> None:
        # Warn on parameterized claims, rules, and schemes that are never referenced
        for fqn in sorted(self.claims):
            csym = self.claims[fqn]
            if csym.params and fqn not in self.referenced_decls:
                self.emit(
                    Severity.WARNING,
                    "W_UNUSED_DECL",
                    f"Parameterized claim '{fqn}' is never instantiated or referenced",
                    csym.span,
                )
        for fqn in sorted(self.rules):
            if fqn not in self.referenced_decls:
                self.emit(Severity.WARNING, "W_UNUSED_DECL", f"Rule '{fqn}' is never applied", self.rules[fqn].span)
        for fqn in sorted(self.schemes):
            if fqn not in self.referenced_decls:
                self.emit(Severity.WARNING, "W_UNUSED_DECL", f"Scheme '{fqn}' is never applied", self.schemes[fqn].span)


def check_project(project: LoadedProject) -> CheckedProject:
    """Run static checking on a loaded Dialectic project."""
    return Checker(project).check()
