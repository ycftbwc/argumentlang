"""ASPIC+ argument instantiation, attack/defeat construction, and Dung argumentation evaluation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

from dialectic import SCHEMA_VERSION
from dialectic.checker import (
    CheckedArg,
    CheckedProject,
    DefeasibleStepRecord,
    GroundClaim,
    HoleRecord,
    PremiseRecord,
)
from dialectic.diagnostics import Diagnostic, Severity, Span, SYNTHETIC_SPAN

SemanticsKind = Literal["grounded", "preferred", "stable"]
AcceptanceMode = Literal["skeptical", "credulous"]
VerdictKind = Literal[
    "STRICT_PROVEN",
    "DEFEASIBLY_JUSTIFIED",
    "CONTESTED",
    "DEFEATED",
    "INCOMPLETE",
]
StandingKind = Literal["IN", "OUT", "UNDECIDED", "NOT_EVALUATED"]


@dataclass(frozen=True)
class InstArg:
    """An instantiated argument tree node (ASPIC+-style)."""

    inst_id: str
    base_arg_fqn: str
    is_implicit_premise: bool
    role: str  # arg | rebut | undercut | premise
    target_arg: str | None
    target_step: str | None
    conclusion: GroundClaim
    sub_insts: tuple[InstArg, ...]
    all_leaves: tuple[str, ...]
    ordinary_leaves: tuple[str, ...]
    all_holes: tuple[HoleRecord, ...]
    all_assumptions: tuple[str, ...]
    all_unargued_leaves: tuple[str, ...]
    all_contested_leaves: tuple[str, ...]
    all_defeasible_steps: tuple[tuple[str, DefeasibleStepRecord], ...]  # (owner_arg_fqn, step)
    is_complete: bool
    is_rule_strict: bool
    is_firm: bool
    is_strict_firm: bool
    confidence: float | None
    confidence_valid: bool
    confidence_note: str | None
    sources: tuple[tuple[str, str | None, str, Span], ...]  # (claim_key, source, status, span)
    structural_status: str  # VALID | INCOMPLETE | INVALID

    def all_sub_insts(self) -> list[InstArg]:
        res: list[InstArg] = [self]
        for ch in self.sub_insts:
            res.extend(ch.all_sub_insts())
        return res


@dataclass(frozen=True)
class AttackEdge:
    attacker_id: str
    target_id: str
    target_sub_id: str
    kind: Literal["rebut", "undercut", "undermine"]
    defeats: bool
    blocked_by_preference: str | None
    decisive_preference: str | None
    reason: str


@dataclass(frozen=True)
class SourceEntry:
    claim_key: str
    status: str
    source: str | None
    span: Span

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim": self.claim_key,
            "status": self.status,
            "source": self.source,
            "location": self.span.format_prefix(),
        }


@dataclass(frozen=True)
class ClaimEvaluation:
    claim: GroundClaim
    structural_status: str  # WELL_FORMED | HAS_ERRORS | INCOMPLETE
    verdict: VerdictKind
    verdict_reason: str
    supporting_args: tuple[str, ...]
    incomplete_args: tuple[str, ...]
    attackers: tuple[dict[str, Any], ...]
    dependencies: dict[str, Any]
    sources: tuple[SourceEntry, ...]
    confidence: float | None
    confidence_valid: bool
    confidence_warning: str | None
    untriggered_cqs: tuple[dict[str, str], ...]
    what_would_flip: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "claim": self.claim.key,
            "statement": self.claim.statement,
            "structural_status": self.structural_status,
            "verdict": self.verdict,
            "verdict_reason": self.verdict_reason,
            "supporting_args": list(self.supporting_args),
            "incomplete_args": list(self.incomplete_args),
            "attackers": list(self.attackers),
            "dependencies": self.dependencies,
            "sources": [s.to_dict() for s in self.sources],
            "confidence": self.confidence,
            "confidence_valid": self.confidence_valid,
            "confidence_warning": self.confidence_warning,
            "untriggered_critical_questions": list(self.untriggered_cqs),
            "what_would_flip": list(self.what_would_flip),
        }


@dataclass
class EvaluationResult:
    checked: CheckedProject
    semantics: SemanticsKind
    acceptance: AcceptanceMode
    inst_args: dict[str, InstArg]
    complete_ids: tuple[str, ...]
    attack_edges: tuple[AttackEdge, ...]
    defeat_edges: tuple[tuple[str, str], ...]
    extensions: tuple[tuple[str, ...], ...]
    no_stable_extensions: bool
    arg_standings: dict[str, StandingKind]
    claim_evaluations: dict[str, ClaimEvaluation]
    extra_diagnostics: list[Diagnostic]

    def all_diagnostics(self) -> list[Diagnostic]:
        combined = list(self.checked.diagnostics) + list(self.extra_diagnostics)
        combined.sort(key=lambda d: d.sort_key())
        return combined

    def has_errors(self) -> bool:
        return any(d.severity == Severity.ERROR for d in self.all_diagnostics())

    def to_dict(self) -> dict[str, Any]:
        all_diags = self.all_diagnostics()
        all_holes = sorted(self.checked.holes, key=lambda h: h.sort_key())
        return {
            "schema_version": SCHEMA_VERSION,
            "entry": self.checked.project.entry_path,
            "semantics": self.semantics,
            "acceptance": self.acceptance,
            "has_errors": self.has_errors(),
            "no_stable_extensions": self.no_stable_extensions,
            "diagnostics": [d.to_dict() for d in all_diags],
            "holes": [
                {
                    "arg": h.arg_fqn,
                    "step": h.step_name,
                    "claim": h.claim_key,
                    "description": h.description,
                    "location": h.span.to_dict(),
                }
                for h in all_holes
            ],
            "arguments": {
                iid: {
                    "id": iid,
                    "base_arg": ia.base_arg_fqn,
                    "is_implicit_premise": ia.is_implicit_premise,
                    "role": ia.role,
                    "target_arg": ia.target_arg,
                    "target_step": ia.target_step,
                    "conclusion": ia.conclusion.key,
                    "structural_status": ia.structural_status,
                    "dialectical_standing": self.arg_standings.get(iid, "NOT_EVALUATED"),
                    "is_complete": ia.is_complete,
                    "is_rule_strict": ia.is_rule_strict,
                    "is_firm": ia.is_firm,
                    "is_strict_firm": ia.is_strict_firm,
                    "confidence": ia.confidence,
                    "confidence_valid": ia.confidence_valid,
                    "sub_arguments": [ch.inst_id for ch in ia.sub_insts],
                    "leaves": list(ia.all_leaves),
                    "holes": [h.description for h in ia.all_holes],
                }
                for iid, ia in sorted(self.inst_args.items())
            },
            "extensions": [list(ext) for ext in self.extensions],
            "attacks": [
                {
                    "attacker": e.attacker_id,
                    "target": e.target_id,
                    "target_subarg": e.target_sub_id,
                    "kind": e.kind,
                    "defeats": e.defeats,
                    "blocked_by_preference": e.blocked_by_preference,
                    "decisive_preference": e.decisive_preference,
                    "reason": e.reason,
                }
                for e in self.attack_edges
            ],
            "claims": {ck: self.claim_evaluations[ck].to_dict() for ck in sorted(self.claim_evaluations)},
        }


def _transitive_closure(edges: list[tuple[str, str]]) -> set[tuple[str, str]]:
    adj: dict[str, set[str]] = {}
    for u, v in edges:
        adj.setdefault(u, set()).add(v)
    reach: set[tuple[str, str]] = set()
    for start in sorted(adj):
        stack = list(adj[start])
        seen: set[str] = set()
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            reach.add((start, cur))
            stack.extend(adj.get(cur, ()))
    return reach


def _are_contrary(checked: CheckedProject, a: GroundClaim, b: GroundClaim) -> bool:
    if a.atom_key == b.atom_key and a.negated != b.negated:
        return True
    return b.key in checked.contraries.get(a.key, ())


def evaluate_dung(
    nodes: tuple[str, ...],
    defeats: tuple[tuple[str, str], ...],
    semantics: SemanticsKind,
    acceptance: AcceptanceMode,
    contested_nodes: frozenset[str] = frozenset(),
) -> tuple[tuple[tuple[str, ...], ...], dict[str, StandingKind], bool]:
    """Pure deterministic Dung AF evaluator supporting grounded, preferred, and stable semantics."""
    sorted_nodes = tuple(sorted(nodes))
    attackers_of: dict[str, tuple[str, ...]] = {
        u: tuple(sorted({a for a, t in defeats if t == u})) for u in sorted_nodes
    }
    targets_of: dict[str, tuple[str, ...]] = {
        u: tuple(sorted({t for a, t in defeats if a == u})) for u in sorted_nodes
    }

    # Nodes reachable from contested leaves may legitimately stay UNDEC even in stable semantics
    contested_reachable: set[str] = set(contested_nodes)
    if contested_nodes:
        stack_c = list(contested_nodes)
        while stack_c:
            cu = stack_c.pop()
            for ct in targets_of.get(cu, ()):
                if ct not in contested_reachable:
                    contested_reachable.add(ct)
                    stack_c.append(ct)

    # 1. Grounded fixed point (contested-leaf nodes cannot become IN)
    in_set: set[str] = set()
    out_set: set[str] = set()
    while True:
        new_in: set[str] = set()
        for u in sorted_nodes:
            if u in in_set or u in out_set or u in contested_nodes:
                continue
            if all(att in out_set for att in attackers_of[u]):
                new_in.add(u)
        if not new_in:
            break
        in_set |= new_in
        for u in new_in:
            for tgt in targets_of[u]:
                out_set.add(tgt)

    if semantics == "grounded":
        ext = tuple(sorted(in_set))
        standings: dict[str, StandingKind] = {}
        for u in sorted_nodes:
            if u in in_set:
                standings[u] = "IN"
            elif u in out_set:
                standings[u] = "OUT"
            else:
                standings[u] = "UNDECIDED"
        return (ext,), standings, False

    # 2. Complete labelings via deterministic Modgil-Caminada propagation on remaining undecided nodes
    remaining = [u for u in sorted_nodes if u not in in_set and u not in out_set]
    if not remaining:
        ext = tuple(sorted(in_set))
        standings = {u: ("IN" if u in in_set else "OUT") for u in sorted_nodes}
        return (ext,), standings, False

    init_labels: dict[str, str] = {}
    for u in sorted_nodes:
        if u in in_set:
            init_labels[u] = "IN"
        elif u in out_set:
            init_labels[u] = "OUT"

    # Order remaining variables by Tarjan SCC topological order for fast downstream propagation
    rem_set = set(remaining)
    ordered_rem = _scc_topological_order(remaining, targets_of, rem_set)

    complete_labelings: list[dict[str, str]] = []

    def propagate_and_check(labels: dict[str, str]) -> dict[str, str] | None:
        lab = dict(labels)
        changed = True
        while changed:
            changed = False
            for u in sorted_nodes:
                atts = attackers_of[u]
                is_cont = u in contested_nodes
                if u in lab:
                    cur = lab[u]
                    if cur == "IN":
                        if is_cont:
                            return None
                        for a in atts:
                            if a in lab and lab[a] != "OUT":
                                return None
                            if a not in lab:
                                lab[a] = "OUT"
                                changed = True
                    elif cur == "OUT":
                        if all(a in lab and lab[a] != "IN" for a in atts):
                            return None
                        unassigned = [a for a in atts if a not in lab]
                        if not any(lab.get(a) == "IN" for a in atts) and len(unassigned) == 1:
                            if unassigned[0] in contested_nodes:
                                return None
                            lab[unassigned[0]] = "IN"
                            changed = True
                    elif cur == "UNDEC":
                        if any(lab.get(a) == "IN" for a in atts):
                            return None
                        if not is_cont and all(lab.get(a) == "OUT" for a in atts):
                            return None
                else:
                    if any(lab.get(a) == "IN" for a in atts):
                        lab[u] = "OUT"
                        changed = True
                    elif all(lab.get(a) == "OUT" for a in atts):
                        lab[u] = "UNDEC" if is_cont else "IN"
                        changed = True
                    elif all(a in lab for a in atts):
                        # At least one UNDEC, none IN
                        lab[u] = "UNDEC"
                        changed = True
        return lab

    def search(labels: dict[str, str]) -> None:
        prop = propagate_and_check(labels)
        if prop is None:
            return
        next_var: str | None = None
        for u in ordered_rem:
            if u not in prop:
                next_var = u
                break
        if next_var is None:
            # Verify full completeness condition
            for u in sorted_nodes:
                atts = attackers_of[u]
                lu = prop[u]
                is_cont = u in contested_nodes
                if lu == "IN" and (is_cont or not all(prop[a] == "OUT" for a in atts)):
                    return
                if lu == "OUT" and not any(prop[a] == "IN" for a in atts):
                    return
                if lu == "UNDEC" and (
                    any(prop[a] == "IN" for a in atts)
                    or (not is_cont and all(prop[a] == "OUT" for a in atts))
                ):
                    return
            complete_labelings.append(prop)
            return

        if next_var in contested_nodes:
            choices: tuple[str, ...] = ("OUT", "UNDEC")
        elif semantics == "stable" and next_var not in contested_reachable:
            choices = ("IN", "OUT")
        else:
            choices = ("IN", "OUT", "UNDEC")
        for val in choices:
            nxt = dict(prop)
            nxt[next_var] = val
            search(nxt)

    search(init_labels)

    if semantics == "stable":
        def is_stable_lab(lab: dict[str, str]) -> bool:
            return all(v != "UNDEC" for k, v in lab.items() if k not in contested_reachable)

        stable_exts = sorted(
            {
                tuple(sorted(u for u, v in lab.items() if v == "IN"))
                for lab in complete_labelings
                if is_stable_lab(lab)
            }
        )
        if not stable_exts:
            # No stable extensions (e.g. odd cycle); preserve strict grounded/conservative undecided
            standings = {u: "UNDECIDED" for u in sorted_nodes}
            return (), standings, True
        exts = tuple(stable_exts)
        chosen_labs = [lab for lab in complete_labelings if is_stable_lab(lab)]
    else:
        # Preferred: subset-maximal IN sets among complete labelings
        in_sets = sorted(
            {tuple(sorted(u for u, v in lab.items() if v == "IN")) for lab in complete_labelings}
        )
        maximal: list[tuple[str, ...]] = []
        frozens = [frozenset(s) for s in in_sets]
        for i, fs in enumerate(frozens):
            if not any(i != j and fs < frozens[j] for j in range(len(frozens))):
                maximal.append(in_sets[i])
        exts = tuple(sorted(maximal))
        max_set = set(exts)
        chosen_labs = [
            lab
            for lab in complete_labelings
            if tuple(sorted(u for u, v in lab.items() if v == "IN")) in max_set
        ]

    standings = {}
    for u in sorted_nodes:
        vals = {lab[u] for lab in chosen_labs}
        if acceptance == "skeptical":
            if vals == {"IN"}:
                standings[u] = "IN"
            elif vals == {"OUT"}:
                standings[u] = "OUT"
            else:
                standings[u] = "UNDECIDED"
        else:
            if "IN" in vals:
                standings[u] = "IN"
            elif vals == {"OUT"}:
                standings[u] = "OUT"
            else:
                standings[u] = "UNDECIDED"

    return exts, standings, False


def _scc_topological_order(
    nodes: list[str],
    targets_of: dict[str, tuple[str, ...]],
    allowed: set[str],
) -> list[str]:
    index = 0
    indices: dict[str, int] = {}
    lowlink: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    sccs: list[list[str]] = []

    def strongconnect(v: str) -> None:
        nonlocal index
        indices[v] = index
        lowlink[v] = index
        index += 1
        stack.append(v)
        on_stack.add(v)

        for w in targets_of.get(v, ()):
            if w not in allowed:
                continue
            if w not in indices:
                strongconnect(w)
                lowlink[v] = min(lowlink[v], lowlink[w])
            elif w in on_stack:
                lowlink[v] = min(lowlink[v], indices[w])

        if lowlink[v] == indices[v]:
            comp: list[str] = []
            while True:
                w = stack.pop()
                on_stack.remove(w)
                comp.append(w)
                if w == v:
                    break
            sccs.append(sorted(comp))

    for n in sorted(nodes):
        if n not in indices:
            strongconnect(n)

    # Tarjan emits sinks first (reverse topological); reverse so upstream SCCs appear first
    ordered: list[str] = []
    for comp in reversed(sccs):
        ordered.extend(comp)
    return ordered


def evaluate_project(
    checked: CheckedProject,
    semantics: SemanticsKind = "grounded",
    acceptance: AcceptanceMode = "skeptical",
) -> EvaluationResult:
    """Instantiate arguments, build attack/defeat graph, evaluate Dung semantics, and compute verdicts."""
    extra_diags: list[Diagnostic] = []

    # Map claim -> proving valid/incomplete non-undercut args
    claim_to_args: dict[str, list[str]] = {}
    for afqn in sorted(checked.args):
        a = checked.args[afqn]
        if a.structural_status != "INVALID" and a.role != "undercut" and a.conclusion is not None:
            claim_to_args.setdefault(a.conclusion.key, []).append(afqn)

    inst_args: dict[str, InstArg] = {}
    premise_inst_by_claim: dict[str, InstArg] = {}

    def make_premise_inst(claim_key: str) -> InstArg | None:
        if claim_key in premise_inst_by_claim:
            return premise_inst_by_claim[claim_key]
        prem = checked.premises.get(claim_key)
        gc = prem.claim if prem else checked.evaluated_claims.get(claim_key)
        if gc is None:
            return None
        status = prem.status if prem else "claim"
        iid = f"[premise:{claim_key}]"
        is_hole = status == "hole"
        is_assump = status == "assumption"
        is_unargued = status == "claim"
        is_contested = status == "contested"
        is_complete = not (is_hole or is_assump or is_unargued)
        is_axiom = status == "axiom"
        conf = prem.confidence if prem else None
        if is_axiom and conf is None:
            conf = 1.0
        conf_valid = is_complete and not is_contested
        conf_note = None
        if not conf_valid:
            conf_note = f"Confidence invalid due to premise status '{status}'"
        holes = (
            (HoleRecord("<premise>", None, claim_key, f"Premise '{claim_key}' is an unresolved hole", prem.span),)
            if is_hole and prem
            else ()
        )
        src = ((claim_key, prem.source if prem else None, status, prem.span if prem else SYNTHETIC_SPAN),)
        ia = InstArg(
            inst_id=iid,
            base_arg_fqn=iid,
            is_implicit_premise=True,
            role="premise",
            target_arg=None,
            target_step=None,
            conclusion=gc,
            sub_insts=(),
            all_leaves=(claim_key,),
            ordinary_leaves=(claim_key,) if status in ("empirical", "conceded", "contested") else (),
            all_holes=holes,
            all_assumptions=(claim_key,) if is_assump else (),
            all_unargued_leaves=(claim_key,) if is_unargued else (),
            all_contested_leaves=(claim_key,) if is_contested else (),
            all_defeasible_steps=(),
            is_complete=is_complete,
            is_rule_strict=True,
            is_firm=is_axiom,
            is_strict_firm=is_axiom,
            confidence=conf,
            confidence_valid=conf_valid,
            confidence_note=conf_note,
            sources=src,
            structural_status="VALID" if is_complete else "INCOMPLETE",
        )
        premise_inst_by_claim[claim_key] = ia
        return ia

    # Create implicit premise InstArgs ONLY for standalone premises without explicit complete proving args
    # (avoids duplicate nodes that ignore preferences on explicit wrapper args).
    for pk in sorted(checked.premises):
        has_explicit = any(
            checked.args[afqn].structural_status == "VALID"
            and not checked.args[afqn].holes
            and not checked.args[afqn].inline_assumptions
            for afqn in claim_to_args.get(pk, ())
        )
        if not has_explicit:
            ia = make_premise_inst(pk)
            if ia is not None:
                inst_args[ia.inst_id] = ia

    # Recursively instantiate top-level arguments
    arg_inst_cache: dict[str, list[InstArg]] = {}

    def instantiate_arg(afqn: str, stack: frozenset[str]) -> list[InstArg]:
        if afqn in arg_inst_cache:
            return arg_inst_cache[afqn]
        if afqn in stack:
            return []
        a = checked.args[afqn]
        if a.structural_status == "INVALID" or a.conclusion is None:
            return []

        nxt_stack = stack | {afqn}
        # Collect child options for each used_arg and non-leaf used_claim
        child_groups: list[list[InstArg]] = []

        for uarg in a.used_args:
            opts = instantiate_arg(uarg, nxt_stack)
            if opts:
                child_groups.append(opts)

        for uclaim in a.used_claims:
            if uclaim in checked.premises:
                # Could be satisfied by implicit premise OR explicit proving args
                opts: list[InstArg] = []
                pinst = make_premise_inst(uclaim)
                if pinst is not None and checked.premises[uclaim].status != "contested":
                    opts.append(pinst)
                for prov in claim_to_args.get(uclaim, ()):
                    opts.extend(instantiate_arg(prov, nxt_stack))
                if not opts and pinst is not None:
                    opts.append(pinst)
                if opts:
                    child_groups.append(opts)
            else:
                provs = claim_to_args.get(uclaim, ())
                opts = []
                for prov in provs:
                    opts.extend(instantiate_arg(prov, nxt_stack))
                if not opts:
                    pinst = make_premise_inst(uclaim)
                    if pinst is not None:
                        opts.append(pinst)
                if opts:
                    child_groups.append(opts)

        # Deterministic Cartesian product (bounded defensively to prevent path explosion)
        combos: list[tuple[InstArg, ...]] = [()]
        for grp in child_groups:
            new_combos: list[tuple[InstArg, ...]] = []
            for base in combos:
                for opt in grp:
                    new_combos.append(base + (opt,))
                    if len(new_combos) >= 64:
                        break
                if len(new_combos) >= 64:
                    break
            combos = new_combos

        # Sort combos canonically by sub-argument inst_id tuple
        combos.sort(key=lambda tup: tuple(ch.inst_id for ch in tup))

        results: list[InstArg] = []
        for idx, sub_tup in enumerate(combos):
            iid = afqn if len(combos) == 1 else f"{afqn}#{idx + 1}"
            leaves_set: set[str] = set(a.leaves)
            holes_list: list[HoleRecord] = list(a.holes)
            assumps_set: set[str] = set(a.inline_assumptions)
            unargued_set: set[str] = set()
            contested_set: set[str] = set()
            def_steps: list[tuple[str, DefeasibleStepRecord]] = [(afqn, ds) for ds in a.defeasible_steps]
            rule_strict = a.is_rule_strict and not a.defeasible_steps

            for lk in a.leaves:
                prem = checked.premises.get(lk)
                if prem is None:
                    unargued_set.add(lk)
                elif prem.status == "assumption":
                    assumps_set.add(lk)
                elif prem.status == "hole":
                    holes_list.append(
                        HoleRecord("<premise>", None, lk, f"Premise '{lk}' is an unresolved hole", prem.span)
                    )
                elif prem.status == "contested":
                    contested_set.add(lk)

            for ch in sub_tup:
                if ch.is_implicit_premise:
                    leaves_set.update(ch.all_leaves)
                else:
                    leaves_set.update(ch.all_leaves)
                holes_list.extend(ch.all_holes)
                assumps_set.update(ch.all_assumptions)
                unargued_set.update(ch.all_unargued_leaves)
                contested_set.update(ch.all_contested_leaves)
                def_steps.extend(ch.all_defeasible_steps)
                rule_strict = rule_strict and ch.is_rule_strict

            ord_leaves = tuple(
                sorted(
                    lk
                    for lk in leaves_set
                    if lk in checked.premises and checked.premises[lk].status in ("empirical", "conceded", "contested")
                )
            )
            all_holes_sorted = tuple(sorted(set(holes_list), key=lambda h: h.sort_key()))
            assumps_sorted = tuple(sorted(assumps_set))
            unargued_sorted = tuple(sorted(unargued_set))
            contested_sorted = tuple(sorted(contested_set))
            is_complete = not (all_holes_sorted or assumps_sorted or unargued_sorted)
            is_firm = is_complete and not contested_sorted and all(
                lk in checked.premises and checked.premises[lk].status == "axiom"
                for lk in leaves_set
            )
            is_strict_firm = is_complete and rule_strict and is_firm

            # Conservative minimum confidence along argument tree
            conf_vals: list[float] = []
            missing_conf = False
            for lk in sorted(leaves_set):
                prem = checked.premises.get(lk)
                if prem is None:
                    missing_conf = True
                elif prem.confidence is not None:
                    conf_vals.append(prem.confidence)
                elif prem.status == "axiom":
                    conf_vals.append(1.0)
                else:
                    missing_conf = True
            for _, ds in def_steps:
                if ds.confidence is not None:
                    conf_vals.append(ds.confidence)
            if missing_conf or not conf_vals:
                conf: float | None = None
            else:
                conf = min(conf_vals)

            conf_valid = is_complete and not contested_sorted
            conf_note: str | None = None
            if not is_complete:
                conf_note = "Propagated confidence is meaningless due to unresolved holes or unverified premises"
            elif contested_sorted:
                conf_note = "Propagated confidence is degraded by contested leaf premise(s)"

            srcs: list[tuple[str, str | None, str, Span]] = []
            for lk in sorted(leaves_set):
                prem = checked.premises.get(lk)
                if prem is not None:
                    srcs.append((lk, prem.source, prem.status, prem.span))
                else:
                    srcs.append((lk, None, "unargued", a.span))

            ia = InstArg(
                inst_id=iid,
                base_arg_fqn=afqn,
                is_implicit_premise=False,
                role=a.role,
                target_arg=a.target_arg,
                target_step=a.target_step,
                conclusion=a.conclusion,
                sub_insts=tuple(ch for ch in sub_tup if not ch.is_implicit_premise),
                all_leaves=tuple(sorted(leaves_set)),
                ordinary_leaves=ord_leaves,
                all_holes=all_holes_sorted,
                all_assumptions=assumps_sorted,
                all_unargued_leaves=unargued_sorted,
                all_contested_leaves=contested_sorted,
                all_defeasible_steps=tuple(def_steps),
                is_complete=is_complete,
                is_rule_strict=rule_strict,
                is_firm=is_firm,
                is_strict_firm=is_strict_firm,
                confidence=conf,
                confidence_valid=conf_valid,
                confidence_note=conf_note,
                sources=tuple(srcs),
                structural_status="VALID" if is_complete else "INCOMPLETE",
            )
            results.append(ia)
            inst_args[iid] = ia

        arg_inst_cache[afqn] = results
        return results

    for afqn in sorted(checked.args):
        instantiate_arg(afqn, frozenset())

    # Complete argument nodes eligible for dialectical evaluation
    # Exclude explicit premise nodes if status is incomplete (hole/assumption)
    complete_ids = tuple(sorted(iid for iid, ia in inst_args.items() if ia.is_complete))

    # Build preference closures
    arg_pref_pairs = [(p.higher, p.lower) for p in checked.prefers if p.level == "arg"]
    rule_pref_pairs = [(p.higher, p.lower) for p in checked.prefers if p.level == "rule"]
    arg_pref_closure = _transitive_closure(arg_pref_pairs)
    rule_pref_closure = _transitive_closure(rule_pref_pairs)

    def last_rule(ia: InstArg) -> str | None:
        own = [ds.rule_or_scheme_fqn for owner, ds in ia.all_defeasible_steps if owner == ia.base_arg_fqn]
        if own:
            return own[-1]
        if ia.all_defeasible_steps:
            return ia.all_defeasible_steps[-1][1].rule_or_scheme_fqn
        return None

    def is_preferred(a: InstArg, b: InstArg) -> tuple[bool, str | None]:
        if a.is_strict_firm and not b.is_strict_firm:
            return True, "strict derivation from axioms dominates fallible argument"
        if b.is_strict_firm and not a.is_strict_firm:
            return False, None
        if not a.is_implicit_premise and not b.is_implicit_premise:
            if (a.base_arg_fqn, b.base_arg_fqn) in arg_pref_closure:
                return True, f"prefer {a.base_arg_fqn} > {b.base_arg_fqn}"
            if (b.base_arg_fqn, a.base_arg_fqn) in arg_pref_closure:
                return False, None
        ra = last_rule(a)
        rb = last_rule(b)
        if ra and rb:
            if (ra, rb) in rule_pref_closure:
                return True, f"prefer {ra} > {rb}"
            if (rb, ra) in rule_pref_closure:
                return False, None
        return False, None

    # Check arg-vs-rule preference contradictions
    for p in checked.prefers:
        if p.level == "arg" and p.higher in checked.args and p.lower in checked.args:
            hi = [ia for ia in inst_args.values() if ia.base_arg_fqn == p.higher]
            lo = [ia for ia in inst_args.values() if ia.base_arg_fqn == p.lower]
            if hi and lo:
                rh = last_rule(hi[0])
                rl = last_rule(lo[0])
                if rh and rl and (rl, rh) in rule_pref_closure:
                    extra_diags.append(
                        Diagnostic(
                            severity=Severity.WARNING,
                            code="W_PREFERENCE_CONFLICT",
                            message=f"Argument preference '{p.higher} > {p.lower}' overrides opposing rule preference '{rl} > {rh}'",
                            span=p.span,
                        )
                    )

    # Construct attacks and defeats among complete arguments
    attack_edges_list: list[AttackEdge] = []
    used_arg_prefs: set[tuple[str, str]] = set()
    used_rule_prefs: set[tuple[str, str]] = set()

    def record_pref_usage(reason: str | None) -> None:
        if not reason or not reason.startswith("prefer "):
            return
        body = reason[len("prefer ") :]
        if " > " in body:
            h, l = body.split(" > ", 1)
            used_arg_prefs.add((h, l))
            used_rule_prefs.add((h, l))

    for xid in complete_ids:
        x = inst_args[xid]
        for yid in complete_ids:
            if xid == yid:
                continue
            y = inst_args[yid]
            y_subs = y.all_sub_insts()

            # 1. Explicit undercutter
            if x.role == "undercut":
                matched_sub: InstArg | None = None
                for sub in y_subs:
                    if not sub.is_implicit_premise and sub.base_arg_fqn == x.target_arg:
                        if x.target_step is None or any(
                            ds.step_id == x.target_step for owner, ds in sub.all_defeasible_steps if owner == sub.base_arg_fqn
                        ):
                            matched_sub = sub
                            break
                if matched_sub is not None:
                    # Check if user tried to prefer Y over undercutter X
                    if (y.base_arg_fqn, x.base_arg_fqn) in arg_pref_closure:
                        extra_diags.append(
                            Diagnostic(
                                severity=Severity.WARNING,
                                code="W_PREFERENCE_ON_UNDERCUT",
                                message=f"Preference '{y.base_arg_fqn} > {x.base_arg_fqn}' cannot block undercutter '{x.base_arg_fqn}'",
                                span=checked.args[x.base_arg_fqn].span,
                            )
                        )
                    attack_edges_list.append(
                        AttackEdge(
                            attacker_id=xid,
                            target_id=yid,
                            target_sub_id=matched_sub.inst_id,
                            kind="undercut",
                            defeats=True,
                            blocked_by_preference=None,
                            decisive_preference=None,
                            reason=f"'{x.base_arg_fqn}' undercuts defeasible link in '{matched_sub.base_arg_fqn}' via '{x.conclusion.key}'",
                        )
                    )
                continue

            # 2. Implicit CQ / unless undercutter
            undercut_hit = False
            for sub in y_subs:
                for owner, ds in sub.all_defeasible_steps:
                    if owner != sub.base_arg_fqn:
                        continue
                    for tname, tgc, tq in ds.triggers:
                        if x.conclusion.key == tgc.key:
                            attack_edges_list.append(
                                AttackEdge(
                                    attacker_id=xid,
                                    target_id=yid,
                                    target_sub_id=sub.inst_id,
                                    kind="undercut",
                                    defeats=True,
                                    blocked_by_preference=None,
                                    decisive_preference=None,
                                    reason=f"'{x.base_arg_fqn}' triggers '{tname}' ({tgc.key}) on '{ds.rule_or_scheme_fqn}'",
                                )
                            )
                            undercut_hit = True
                            break
                    if undercut_hit:
                        break
                if undercut_hit:
                    break

            # 3. Rebuttal against sub-arguments (record blocked attack if target is strict+firm)
            for sub in y_subs:
                if sub.is_implicit_premise:
                    continue
                if _are_contrary(checked, x.conclusion, sub.conclusion):
                    if sub.is_strict_firm:
                        attack_edges_list.append(
                            AttackEdge(
                                attacker_id=xid,
                                target_id=yid,
                                target_sub_id=sub.inst_id,
                                kind="rebut",
                                defeats=False,
                                blocked_by_preference="strict derivation from axioms dominates fallible argument",
                                decisive_preference=None,
                                reason=f"'{x.base_arg_fqn}' ({x.conclusion.key}) attempts to rebut strict axiom proof '{sub.base_arg_fqn}'",
                            )
                        )
                        break
                    y_wins, y_pref_reason = is_preferred(sub, x)
                    x_wins, x_pref_reason = is_preferred(x, sub)
                    if y_wins:
                        record_pref_usage(y_pref_reason)
                    if x_wins:
                        record_pref_usage(x_pref_reason)
                    attack_edges_list.append(
                        AttackEdge(
                            attacker_id=xid,
                            target_id=yid,
                            target_sub_id=sub.inst_id,
                            kind="rebut",
                            defeats=not y_wins,
                            blocked_by_preference=y_pref_reason if y_wins else None,
                            decisive_preference=x_pref_reason if (not y_wins and x_wins) else None,
                            reason=f"'{x.base_arg_fqn}' ({x.conclusion.key}) rebuts '{sub.base_arg_fqn}' ({sub.conclusion.key})",
                        )
                    )
                    break

            # 4. Undermine against ordinary leaf premises (empirical, conceded, contested)
            for lk in y.ordinary_leaves:
                lgc = checked.premises[lk].claim if lk in checked.premises else checked.evaluated_claims.get(lk)
                if lgc and _are_contrary(checked, x.conclusion, lgc):
                    p_inst = premise_inst_by_claim.get(lk)
                    # Check if Y (if direct premise user) or p_inst is preferred over X
                    target_for_pref = p_inst if (p_inst and y.is_implicit_premise) else y
                    y_wins, y_pref_reason = is_preferred(target_for_pref, x)
                    x_wins, x_pref_reason = is_preferred(x, target_for_pref)
                    if y_wins:
                        record_pref_usage(y_pref_reason)
                    if x_wins:
                        record_pref_usage(x_pref_reason)
                    attack_edges_list.append(
                        AttackEdge(
                            attacker_id=xid,
                            target_id=yid,
                            target_sub_id=p_inst.inst_id if p_inst else yid,
                            kind="undermine",
                            defeats=not y_wins,
                            blocked_by_preference=y_pref_reason if y_wins else None,
                            decisive_preference=x_pref_reason if (not y_wins and x_wins) else None,
                            reason=f"'{x.base_arg_fqn}' ({x.conclusion.key}) undermines ordinary premise '{lk}'",
                        )
                    )
                    break

    # Deduplicate and canonically sort attacks & defeats
    attack_edges_list.sort(key=lambda e: (e.attacker_id, e.target_id, e.kind, e.target_sub_id))
    defeat_edges = tuple(sorted({(e.attacker_id, e.target_id) for e in attack_edges_list if e.defeats}))

    # Warn on unused preferences (checking transitive reachability over conflicting pairs)
    conflict_arg_pairs: set[tuple[str, str]] = set()
    conflict_rule_pairs: set[tuple[str, str]] = set()
    for e in attack_edges_list:
        att = inst_args[e.attacker_id]
        tgt = inst_args.get(e.target_sub_id) or inst_args[e.target_id]
        if not att.is_implicit_premise and not tgt.is_implicit_premise:
            conflict_arg_pairs.add((att.base_arg_fqn, tgt.base_arg_fqn))
            conflict_arg_pairs.add((tgt.base_arg_fqn, att.base_arg_fqn))
            ra = last_rule(att)
            rb = last_rule(tgt)
            if ra and rb:
                conflict_rule_pairs.add((ra, rb))
                conflict_rule_pairs.add((rb, ra))

    def _pref_used_transitively(higher: str, lower: str, closure: set[tuple[str, str]], pairs: set[tuple[str, str]]) -> bool:
        for x, y in pairs:
            h_reach = x == higher or (x, higher) in closure
            l_reach = y == lower or (lower, y) in closure
            if h_reach and l_reach:
                return True
        return False

    for pr in checked.prefers:
        if pr.level == "arg":
            if (pr.higher, pr.lower) not in used_arg_prefs and not _pref_used_transitively(
                pr.higher, pr.lower, arg_pref_closure, conflict_arg_pairs
            ):
                extra_diags.append(
                    Diagnostic(
                        severity=Severity.WARNING,
                        code="W_UNUSED_PREFERENCE",
                        message=f"Preference '{pr.higher} > {pr.lower}' does not resolve any conflict in the attack graph",
                        span=pr.span,
                    )
                )
        elif pr.level == "rule":
            if (pr.higher, pr.lower) not in used_rule_prefs and not _pref_used_transitively(
                pr.higher, pr.lower, rule_pref_closure, conflict_rule_pairs
            ):
                extra_diags.append(
                    Diagnostic(
                        severity=Severity.WARNING,
                        code="W_UNUSED_PREFERENCE",
                        message=f"Rule preference '{pr.higher} > {pr.lower}' does not resolve any conflict in the attack graph",
                        span=pr.span,
                    )
                )

    # Warn if an axiom is attacked by a complete argument
    for e in attack_edges_list:
        tgt = inst_args[e.target_id]
        if tgt.is_strict_firm:
            extra_diags.append(
                Diagnostic(
                    severity=Severity.WARNING,
                    code="W_AXIOM_ATTACKED",
                    message=f"Argument '{e.attacker_id}' attacks strict axiom/proof '{e.target_id}'",
                    span=checked.args[inst_args[e.attacker_id].base_arg_fqn].span
                    if not inst_args[e.attacker_id].is_implicit_premise
                    else SYNTHETIC_SPAN,
                )
            )

    # Evaluate Dung semantics (contested leaves cannot become IN or defeat targets into OUT)
    contested_ids = frozenset(iid for iid in complete_ids if inst_args[iid].all_contested_leaves)
    extensions, raw_standings, no_stable_exts = evaluate_dung(
        complete_ids, defeat_edges, semantics, acceptance, contested_nodes=contested_ids
    )

    arg_standings: dict[str, StandingKind] = {}
    for iid in sorted(inst_args):
        ia = inst_args[iid]
        if not ia.is_complete:
            arg_standings[iid] = "NOT_EVALUATED"
        else:
            arg_standings[iid] = raw_standings.get(iid, "UNDECIDED")

    # Index arguments and attacks by claim key
    complete_by_claim: dict[str, list[InstArg]] = {}
    incomplete_by_claim: dict[str, list[InstArg]] = {}
    for iid in sorted(inst_args):
        ia = inst_args[iid]
        if ia.role == "undercut":
            continue
        if ia.is_complete:
            complete_by_claim.setdefault(ia.conclusion.key, []).append(ia)
        else:
            incomplete_by_claim.setdefault(ia.conclusion.key, []).append(ia)

    attacks_on_target: dict[str, list[AttackEdge]] = {}
    defeaters_of: dict[str, list[str]] = {}
    for e in attack_edges_list:
        attacks_on_target.setdefault(e.target_id, []).append(e)
        if e.defeats:
            defeaters_of.setdefault(e.target_id, []).append(e.attacker_id)

    def contrary_claims(gc: GroundClaim) -> list[GroundClaim]:
        res: list[GroundClaim] = []
        neg_key = f"!{gc.atom_key}" if not gc.negated else gc.atom_key
        if neg_key in checked.evaluated_claims:
            res.append(checked.evaluated_claims[neg_key])
        for ck in sorted(checked.contraries.get(gc.key, ())):
            if ck in checked.evaluated_claims:
                res.append(checked.evaluated_claims[ck])
        return res

    def gather_claim_deps(insts: list[InstArg]) -> dict[str, Any]:
        axioms: set[str] = set()
        empirical: set[str] = set()
        conceded: set[str] = set()
        assumptions: set[str] = set()
        contested: set[str] = set()
        unargued: set[str] = set()
        holes: list[str] = []
        defeasible_links: set[str] = set()
        for ia in insts:
            for lk in ia.all_leaves:
                prem = checked.premises.get(lk)
                if prem is None:
                    unargued.add(lk)
                elif prem.status == "axiom":
                    axioms.add(lk)
                elif prem.status == "empirical":
                    empirical.add(lk)
                elif prem.status == "conceded":
                    conceded.add(lk)
                elif prem.status == "assumption":
                    assumptions.add(lk)
                elif prem.status == "contested":
                    contested.add(lk)
            assumptions.update(ia.all_assumptions)
            unargued.update(ia.all_unargued_leaves)
            contested.update(ia.all_contested_leaves)
            for h in ia.all_holes:
                holes.append(f"{h.arg_fqn}: {h.description}")
            for owner, ds in ia.all_defeasible_steps:
                defeasible_links.add(f"{owner} -> {ds.rule_or_scheme_fqn}")
        return {
            "axioms": sorted(axioms),
            "empirical_premises": sorted(empirical),
            "conceded_premises": sorted(conceded),
            "assumptions": sorted(assumptions),
            "contested_premises": sorted(contested),
            "unargued_premises": sorted(unargued),
            "holes": sorted(set(holes)),
            "defeasible_warrants": sorted(defeasible_links),
        }

    # First-pass raw dialectical status per claim (supports floating conclusions across extensions)
    ext_sets = [frozenset(ext) for ext in extensions]
    claim_raw: dict[str, tuple[VerdictKind, str, list[InstArg], list[InstArg]]] = {}
    for ck in sorted(checked.evaluated_claims):
        gc = checked.evaluated_claims[ck]
        comps = complete_by_claim.get(ck, [])
        incomps = incomplete_by_claim.get(ck, [])
        prem = checked.premises.get(ck)

        in_comps = [ia for ia in comps if arg_standings.get(ia.inst_id) == "IN"]
        undec_comps = [ia for ia in comps if arg_standings.get(ia.inst_id) == "UNDECIDED"]
        out_comps = [ia for ia in comps if arg_standings.get(ia.inst_id) == "OUT"]

        # Floating conclusion check: claim holds in every/some extension even if different args justify it per extension
        eligible_comps = [ia for ia in comps if not ia.all_contested_leaves]
        floating_in = False
        if not in_comps and eligible_comps and ext_sets and not no_stable_exts:
            if acceptance == "skeptical":
                floating_in = all(any(ia.inst_id in es for ia in eligible_comps) for es in ext_sets)
            else:
                floating_in = any(any(ia.inst_id in es for ia in eligible_comps) for es in ext_sets)

        strict_in = [
            ia
            for ia in in_comps
            if ia.is_strict_firm and (prem is None or prem.status not in ("contested", "assumption"))
        ]

        if strict_in and not checked.has_errors:
            claim_raw[ck] = (
                "STRICT_PROVEN",
                f"Strictly proven from axioms via {', '.join(ia.inst_id for ia in strict_in)}",
                comps,
                incomps,
            )
        elif in_comps:
            claim_raw[ck] = (
                "DEFEASIBLY_JUSTIFIED",
                f"Justified under {semantics}/{acceptance} semantics by {', '.join(ia.inst_id for ia in in_comps)}",
                comps,
                incomps,
            )
        elif floating_in:
            claim_raw[ck] = (
                "DEFEASIBLY_JUSTIFIED",
                f"Justified across all {semantics} extensions (floating conclusion via {', '.join(ia.inst_id for ia in eligible_comps)})",
                comps,
                incomps,
            )
        elif undec_comps or (prem is not None and prem.status == "contested" and not out_comps):
            reason = (
                "Zero stable extensions exist (odd attack cycle)"
                if no_stable_exts
                else f"Undecided / contested under {semantics}/{acceptance} semantics"
            )
            claim_raw[ck] = ("CONTESTED", reason, comps, incomps)
        elif out_comps:
            claim_raw[ck] = (
                "DEFEATED",
                f"All complete arguments ({', '.join(ia.inst_id for ia in out_comps)}) are defeated",
                comps,
                incomps,
            )
        else:
            claim_raw[ck] = (
                "INCOMPLETE",
                "Depends on unresolved holes or unverified premises"
                if incomps
                else "No supporting argument or verified premise provided",
                comps,
                incomps,
            )

    # Second pass: finalize verdicts with contrary propagation (CONTESTED / DEFEATED precedence)
    claim_evaluations: dict[str, ClaimEvaluation] = {}
    for ck in sorted(checked.evaluated_claims):
        gc = checked.evaluated_claims[ck]
        verdict, reason, comps, incomps = claim_raw[ck]
        contras = contrary_claims(gc)

        if verdict in ("DEFEATED", "INCOMPLETE"):
            if any(claim_raw[cc.key][0] in ("STRICT_PROVEN", "DEFEASIBLY_JUSTIFIED") for cc in contras if cc.key in claim_raw):
                winning_contras = [
                    cc.key for cc in contras if cc.key in claim_raw and claim_raw[cc.key][0] in ("STRICT_PROVEN", "DEFEASIBLY_JUSTIFIED")
                ]
                verdict = "DEFEATED"
                reason = f"Negated/contradicted by justified contrary claim(s): {', '.join(winning_contras)}"
            elif verdict == "INCOMPLETE" and any(claim_raw[cc.key][0] == "CONTESTED" for cc in contras if cc.key in claim_raw):
                verdict = "CONTESTED"
                reason = f"Contrary claim is contested under {semantics}/{acceptance} semantics"

        all_claim_insts = comps + incomps
        deps = gather_claim_deps(all_claim_insts)

        # Sources across supporting args (prefer IN args if justified, else all)
        src_insts = [ia for ia in comps if arg_standings.get(ia.inst_id) == "IN"] or all_claim_insts
        src_seen: dict[tuple[str, str | None, str], SourceEntry] = {}
        for ia in src_insts:
            for ckey, src_str, st, sp in ia.sources:
                src_seen[(ckey, src_str, st)] = SourceEntry(ckey, st, src_str, sp)
        sources = tuple(src_seen[k] for k in sorted(src_seen))

        # Confidence summary
        in_insts = [ia for ia in comps if arg_standings.get(ia.inst_id) == "IN"]
        if verdict in ("STRICT_PROVEN", "DEFEASIBLY_JUSTIFIED") and in_insts:
            valid_confs = [ia.confidence for ia in in_insts if ia.confidence is not None and ia.confidence_valid]
            conf_out = max(valid_confs) if valid_confs and len(valid_confs) == len(in_insts) else None
            conf_valid = all(ia.confidence_valid for ia in in_insts)
            conf_warn = next((ia.confidence_note for ia in in_insts if ia.confidence_note), None)
        else:
            conf_out = None
            conf_valid = False
            if verdict == "INCOMPLETE":
                conf_warn = "Propagated confidence is meaningless due to unresolved holes or unverified premises"
            elif verdict == "CONTESTED":
                conf_warn = "Confidence withheld because claim is dialectically contested"
            elif verdict == "DEFEATED":
                conf_warn = "Confidence withheld because claim is defeated"
            else:
                conf_warn = None

        # Collect attacks against this claim's arguments
        attacker_entries: list[dict[str, Any]] = []
        for ia in comps:
            for ae in attacks_on_target.get(ia.inst_id, []):
                att_in_defs = defeaters_of.get(ae.attacker_id, [])
                att_standing = arg_standings.get(ae.attacker_id, "NOT_EVALUATED")
                attacker_entries.append(
                    {
                        "attacker": ae.attacker_id,
                        "attacker_standing": att_standing,
                        "target": ae.target_id,
                        "target_subarg": ae.target_sub_id,
                        "kind": ae.kind,
                        "defeats": ae.defeats,
                        "defeated": att_standing == "OUT",
                        "defeated_by": [d for d in att_in_defs if arg_standings.get(d) == "IN"],
                        "blocked_by_preference": ae.blocked_by_preference,
                        "decisive_preference": ae.decisive_preference,
                        "reason": ae.reason,
                    }
                )
        # Note any open incomplete counterarguments for transparency
        open_incomp_attacks = [
            ia.inst_id for cc in contras for ia in incomplete_by_claim.get(cc.key, [])
        ]

        # Untriggered critical questions / unless hooks on supporting args
        untrig: list[dict[str, str]] = []
        for ia in comps:
            for owner, ds in ia.all_defeasible_steps:
                for tname, tgc, tq in ds.triggers:
                    if not any(arg_standings.get(x.inst_id) == "IN" for x in complete_by_claim.get(tgc.key, [])):
                        untrig.append(
                            {
                                "arg": owner,
                                "scheme_or_rule": ds.rule_or_scheme_fqn,
                                "question_id": tname,
                                "trigger_claim": tgc.key,
                                "question": tq or f"Does exception '{tgc.key}' hold?",
                            }
                        )
        untrig.sort(key=lambda d: (d["arg"], d["question_id"], d["trigger_claim"]))

        # Minimal interventions (what_would_flip)
        flips: list[str] = []
        if verdict == "STRICT_PROVEN":
            ax = ", ".join(deps["axioms"]) or "none"
            flips.append(f"Strictly proven from axioms [{ax}]; cannot be overturned without revising axioms.")
        elif verdict == "DEFEASIBLY_JUSTIFIED":
            for ia in in_insts:
                if ia.ordinary_leaves:
                    flips.append(f"Undermine ordinary premise(s) [{', '.join(ia.ordinary_leaves)}] in '{ia.inst_id}'")
                if ia.all_defeasible_steps:
                    rnames = ", ".join(sorted({ds.rule_or_scheme_fqn for _, ds in ia.all_defeasible_steps}))
                    flips.append(f"Undercut defeasible step(s) [{rnames}] in '{ia.inst_id}' or add a preferred rebuttal")
            if untrig:
                flips.append(
                    f"Establish untriggered exception/CQ claim '{untrig[0]['trigger_claim']}' to undercut '{untrig[0]['arg']}'"
                )
            if open_incomp_attacks:
                flips.append(f"Complete open counterargument(s): {', '.join(sorted(open_incomp_attacks))}")
        elif verdict == "CONTESTED":
            for ia in comps:
                for ae in attacks_on_target.get(ia.inst_id, []):
                    if ae.defeats and arg_standings.get(ae.attacker_id) == "UNDECIDED":
                        att_base = inst_args[ae.attacker_id].base_arg_fqn
                        sub_node = inst_args.get(ae.target_sub_id)
                        if ae.kind in ("rebut", "undermine") and sub_node is not None and not sub_node.is_implicit_premise:
                            tgt_base = sub_node.base_arg_fqn
                            flips.append(
                                f"Add '> Prefer {tgt_base} over {att_base}: <reason>' (to justify) or '> Prefer {att_base} over {tgt_base}: <reason>' (to defeat)"
                            )
                        else:
                            flips.append(f"Defeat or rebut attacker '{att_base}'")
            for cp in deps["contested_premises"]:
                flips.append(f"Provide a complete winning argument for contested premise '{cp}'")
            if no_stable_exts:
                flips.append("Break the odd attack cycle or switch from 'stable' to 'grounded'/'preferred' semantics")
        elif verdict == "DEFEATED":
            for ia in comps:
                for ae in attacks_on_target.get(ia.inst_id, []):
                    if ae.defeats and arg_standings.get(ae.attacker_id) == "IN":
                        att_base = inst_args[ae.attacker_id].base_arg_fqn
                        sub_node = inst_args.get(ae.target_sub_id)
                        if ae.kind == "undercut":
                            flips.append(f"Defeat or rebut undercutter '{att_base}' (preferences alone cannot block undercuts)")
                        elif sub_node is not None and not sub_node.is_implicit_premise:
                            flips.append(
                                f"Add '> Prefer {sub_node.base_arg_fqn} over {att_base}: <reason>' or defeat '{att_base}'"
                            )
                        else:
                            flips.append(f"Defeat attacker '{att_base}' undermining '{ia.inst_id}'")
            if not comps:
                for cc in contras:
                    if cc.key in claim_raw and claim_raw[cc.key][0] in ("STRICT_PROVEN", "DEFEASIBLY_JUSTIFIED"):
                        flips.append(f"Defeat justified contrary claim '{cc.key}' and supply a complete argument for '{ck}'")
        elif verdict == "INCOMPLETE":
            for ia in incomps:
                for h in ia.all_holes:
                    flips.append(f"Resolve hole in '{h.arg_fqn}': {h.description}")
                for a_leaf in ia.all_assumptions:
                    flips.append(f"Verify or replace assumption '{a_leaf}' with empirical/conceded/axiom evidence or argument")
                for u_leaf in ia.all_unargued_leaves:
                    flips.append(f"Provide an argument or premise status for unverified claim '{u_leaf}'")
            if not incomps:
                flips.append(f"Supply a complete argument or premise declaration for '{ck}'")

        flips = list(dict.fromkeys(flips))

        if checked.has_errors:
            s_stat = "HAS_ERRORS"
        elif incomps and not comps:
            s_stat = "INCOMPLETE"
        else:
            s_stat = "WELL_FORMED"

        claim_evaluations[ck] = ClaimEvaluation(
            claim=gc,
            structural_status=s_stat,
            verdict=verdict,
            verdict_reason=reason,
            supporting_args=tuple(ia.inst_id for ia in comps),
            incomplete_args=tuple(ia.inst_id for ia in incomps),
            attackers=tuple(attacker_entries),
            dependencies=deps,
            sources=sources,
            confidence=conf_out,
            confidence_valid=conf_valid,
            confidence_warning=conf_warn,
            untriggered_cqs=tuple(untrig),
            what_would_flip=tuple(flips),
        )

    return EvaluationResult(
        checked=checked,
        semantics=semantics,
        acceptance=acceptance,
        inst_args=inst_args,
        complete_ids=complete_ids,
        attack_edges=tuple(attack_edges_list),
        defeat_edges=defeat_edges,
        extensions=extensions,
        no_stable_extensions=no_stable_exts,
        arg_standings=arg_standings,
        claim_evaluations=claim_evaluations,
        extra_diagnostics=extra_diags,
    )
