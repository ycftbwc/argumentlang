"""Immutable AST definitions for the Dialectic language."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Union

from dialectic.diagnostics import Span

StatusKind = Literal[
    "axiom",
    "conceded",
    "empirical",
    "assumption",
    "contested",
    "claim",
    "hole",
]

RuleKind = Literal["strict", "defeasible"]


@dataclass(frozen=True)
class Param:
    name: str
    type_name: str
    span: Span


@dataclass(frozen=True)
class LiteralExpr:
    value: Union[int, float, bool, str]
    kind: Literal["Int", "Float", "Bool", "String"]
    span: Span


@dataclass(frozen=True)
class IdentExpr:
    name: str
    span: Span


@dataclass(frozen=True)
class ClaimRef:
    """Reference to a claim (or negated claim), e.g. `![Go remote]` or `!CanFly(tweety)`."""

    name: str
    args: tuple[TermExpr, ...]
    negated: bool
    span: Span

    def toggle_negated(self) -> ClaimRef:
        return ClaimRef(name=self.name, args=self.args, negated=not self.negated, span=self.span)


TermExpr = Union[LiteralExpr, IdentExpr, ClaimRef]


@dataclass(frozen=True)
class ImportDecl:
    path: str
    alias: str | None
    span: Span


@dataclass(frozen=True)
class TypeDecl:
    name: str
    variants: tuple[str, ...]
    span: Span


@dataclass(frozen=True)
class LetDecl:
    name: str
    type_name: str
    value: TermExpr | None
    span: Span


@dataclass(frozen=True)
class ClaimMeta:
    statement: str | None = None
    negation: str | None = None
    status: StatusKind | None = None
    source: str | None = None
    confidence: float | None = None
    contrary: ClaimRef | None = None
    field_spans: tuple[tuple[str, Span], ...] = ()


@dataclass(frozen=True)
class ClaimDecl:
    name: str
    params: tuple[Param, ...]
    statement: str | None
    meta: ClaimMeta
    span: Span
    implicit_statement: bool = False  # True when `[Statement]` had no separate `: ...`


@dataclass(frozen=True)
class PremiseDecl:
    claim: ClaimRef
    meta: ClaimMeta
    span: Span


@dataclass(frozen=True)
class ContraryDecl:
    left: ClaimRef
    right: ClaimRef
    statement: str | None
    span: Span


@dataclass(frozen=True)
class RuleDecl:
    name: str
    kind: RuleKind
    params: tuple[Param, ...]
    premises: tuple[ClaimRef, ...]
    conclusion: ClaimRef
    statement: str | None
    unless: tuple[ClaimRef, ...]
    confidence: float | None
    span: Span


@dataclass(frozen=True)
class CriticalQuestion:
    name: str
    trigger: ClaimRef
    question: str | None
    span: Span


@dataclass(frozen=True)
class SchemeDecl:
    name: str
    kind: RuleKind
    params: tuple[Param, ...]
    premises: tuple[ClaimRef, ...]
    conclusion: ClaimRef | None
    statement: str | None
    confidence: float | None
    critical_questions: tuple[CriticalQuestion, ...]
    span: Span


@dataclass(frozen=True)
class JustRule:
    kind_hint: Literal["rule", "scheme", "any"]
    name: str
    args: tuple[TermExpr, ...]
    from_refs: tuple[Union[str, ClaimRef], ...]
    span: Span


@dataclass(frozen=True)
class JustDirect:
    """Direct inline inference from listed reasons without a separate named rule."""

    kind: RuleKind
    from_refs: tuple[Union[str, ClaimRef], ...]
    unless: tuple[ClaimRef, ...]
    confidence: float | None
    span: Span


@dataclass(frozen=True)
class JustHole:
    description: str
    span: Span


@dataclass(frozen=True)
class JustRef:
    target: str
    span: Span


@dataclass(frozen=True)
class JustAssumption:
    span: Span


Justification = Union[JustRule, JustDirect, JustHole, JustRef, JustAssumption]


@dataclass(frozen=True)
class UseStmt:
    alias: str | None
    target_name: str | None
    claim_ref: ClaimRef | None
    span: Span


@dataclass(frozen=True)
class HaveStmt:
    name: str
    claim: ClaimRef
    justification: Justification | None
    sub_steps: tuple[ArgStmt, ...]
    span: Span


@dataclass(frozen=True)
class CaseBranch:
    binding: str
    condition: ClaimRef
    steps: tuple[ArgStmt, ...]
    span: Span


@dataclass(frozen=True)
class CasesStmt:
    subject_claim: ClaimRef | None
    multi_claims: tuple[ClaimRef, ...]
    exhaustiveness: Union[str, ClaimRef, None]
    branches: tuple[CaseBranch, ...]
    span: Span


@dataclass(frozen=True)
class ByContradictionStmt:
    binding: str
    assumed: ClaimRef
    steps: tuple[ArgStmt, ...]
    span: Span


@dataclass(frozen=True)
class ContradictStmt:
    left: str
    right: str
    span: Span


@dataclass(frozen=True)
class HoleStmt:
    description: str
    span: Span


@dataclass(frozen=True)
class ConcludeStmt:
    ref: str | None
    justification: Justification | None
    span: Span


ArgStmt = Union[
    UseStmt,
    HaveStmt,
    CasesStmt,
    ByContradictionStmt,
    ContradictStmt,
    HoleStmt,
    ConcludeStmt,
]


@dataclass(frozen=True)
class ArgDecl:
    name: str
    role: Literal["arg", "rebut", "undercut"]
    target_ref: str | None
    target_step: str | None
    conclusion: ClaimRef | None
    steps: tuple[ArgStmt, ...]
    inline_just: Justification | None
    statement: str | None
    span: Span
    strength: RuleKind = "defeasible"
    unless: tuple[ClaimRef, ...] = ()
    confidence: float | None = None


@dataclass(frozen=True)
class PreferDecl:
    higher: str
    lower: str
    justification: str
    span: Span


@dataclass(frozen=True)
class NamespaceDecl:
    name: str
    decls: tuple[TopDecl, ...]
    span: Span


TopDecl = Union[
    NamespaceDecl,
    TypeDecl,
    LetDecl,
    ClaimDecl,
    PremiseDecl,
    ContraryDecl,
    RuleDecl,
    SchemeDecl,
    ArgDecl,
    PreferDecl,
]


@dataclass(frozen=True)
class Program:
    file: str
    module_name: str | None
    imports: tuple[ImportDecl, ...]
    decls: tuple[TopDecl, ...]
    span: Span
