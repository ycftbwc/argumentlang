"""Deterministic Mermaid and Graphviz DOT graph exporters."""

from __future__ import annotations

from dialectic.semantics import EvaluationResult


def _esc_mermaid(text: str) -> str:
    return text.replace('"', "'").replace("\n", " ")


def _esc_dot(text: str) -> str:
    return text.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def export_mermaid(result: EvaluationResult) -> str:
    """Export the dialectical argument & attack graph as deterministic Mermaid flowchart."""
    lines: list[str] = [
        "flowchart TD",
        "  classDef strict_in fill:#d1fae5,stroke:#047857,stroke-width:3px,color:#064e3b",
        "  classDef def_in fill:#ecfdf5,stroke:#10b981,stroke-width:2px,color:#065f46",
        "  classDef out_node fill:#fee2e2,stroke:#dc2626,stroke-width:2px,stroke-dasharray:4 2,color:#7f1d1d",
        "  classDef undec_node fill:#fef3c7,stroke:#d97706,stroke-width:2px,color:#78350f",
        "  classDef incomp_node fill:#f3f4f6,stroke:#6b7280,stroke-width:2px,stroke-dasharray:5 3,color:#374151",
    ]

    sorted_ids = sorted(result.inst_args)
    id_map = {iid: f"N{idx}" for idx, iid in enumerate(sorted_ids)}

    for iid in sorted_ids:
        ia = result.inst_args[iid]
        standing = result.arg_standings.get(iid, "NOT_EVALUATED")
        nid = id_map[iid]
        tag = "STRICT" if ia.is_strict_firm else ("INCOMPLETE" if not ia.is_complete else "DEFEASIBLE")
        label = _esc_mermaid(f"{iid}\\n[{tag} / {standing}]\\n-> {ia.conclusion.key}")
        lines.append(f'  {nid}["{label}"]')
        if not ia.is_complete:
            cls = "incomp_node"
        elif standing == "IN":
            cls = "strict_in" if ia.is_strict_firm else "def_in"
        elif standing == "OUT":
            cls = "out_node"
        else:
            cls = "undec_node"
        lines.append(f"  class {nid} {cls}")

    # Support edges (child sub_inst -> parent inst)
    support_edges: set[tuple[str, str]] = set()
    for iid in sorted_ids:
        ia = result.inst_args[iid]
        for sub in ia.sub_insts:
            if sub.inst_id in id_map:
                support_edges.add((sub.inst_id, iid))
    for src, dst in sorted(support_edges):
        lines.append(f'  {id_map[src]} -. "supports" .-> {id_map[dst]}')

    # Attack / defeat edges
    for e in result.attack_edges:
        if e.attacker_id not in id_map or e.target_id not in id_map:
            continue
        s_id = id_map[e.attacker_id]
        t_id = id_map[e.target_id]
        if e.defeats:
            lbl = e.kind if not e.decisive_preference else f"{e.kind} ({e.decisive_preference})"
            lines.append(f'  {s_id} ==>|"{_esc_mermaid(lbl)}"| {t_id}')
        else:
            lbl = f"blocked {e.kind} ({e.blocked_by_preference})"
            lines.append(f'  {s_id} -.->|"{_esc_mermaid(lbl)}"| {t_id}')

    return "\n".join(lines) + "\n"


def export_dot(result: EvaluationResult) -> str:
    """Export the dialectical argument & attack graph as deterministic Graphviz DOT."""
    lines: list[str] = [
        "digraph dialectic {",
        "  rankdir=TB;",
        '  node [shape=box, style="rounded,filled", fontname="Helvetica"];',
    ]

    sorted_ids = sorted(result.inst_args)
    id_map = {iid: f"n{idx}" for idx, iid in enumerate(sorted_ids)}

    for iid in sorted_ids:
        ia = result.inst_args[iid]
        standing = result.arg_standings.get(iid, "NOT_EVALUATED")
        nid = id_map[iid]
        tag = "STRICT" if ia.is_strict_firm else ("INCOMPLETE" if not ia.is_complete else "DEFEASIBLE")
        label = _esc_dot(f"{iid}\n[{tag} / {standing}]\n-> {ia.conclusion.key}")

        if not ia.is_complete:
            style = 'fillcolor="#f3f4f6", color="#6b7280", style="rounded,filled,dashed"'
        elif standing == "IN":
            if ia.is_strict_firm:
                style = 'fillcolor="#d1fae5", color="#047857", penwidth=2.5'
            else:
                style = 'fillcolor="#ecfdf5", color="#10b981"'
        elif standing == "OUT":
            style = 'fillcolor="#fee2e2", color="#dc2626", style="rounded,filled,dashed"'
        else:
            style = 'fillcolor="#fef3c7", color="#d97706"'

        lines.append(f'  {nid} [label="{label}", {style}];')

    support_edges: set[tuple[str, str]] = set()
    for iid in sorted_ids:
        ia = result.inst_args[iid]
        for sub in ia.sub_insts:
            if sub.inst_id in id_map:
                support_edges.add((sub.inst_id, iid))
    for src, dst in sorted(support_edges):
        lines.append(f'  {id_map[src]} -> {id_map[dst]} [label="supports", style=dashed, color="#4b5563"];')

    for e in result.attack_edges:
        if e.attacker_id not in id_map or e.target_id not in id_map:
            continue
        s_id = id_map[e.attacker_id]
        t_id = id_map[e.target_id]
        if e.defeats:
            lbl = e.kind if not e.decisive_preference else f"{e.kind}\\n[{e.decisive_preference}]"
            color = "#b91c1c" if e.kind != "undercut" else "#7c3aed"
            lines.append(f'  {s_id} -> {t_id} [label="{_esc_dot(lbl)}", color="{color}", penwidth=2.0];')
        else:
            lbl = f"blocked {e.kind}\\n[{e.blocked_by_preference}]"
            lines.append(f'  {s_id} -> {t_id} [label="{_esc_dot(lbl)}", style=dotted, color="#9ca3af"];')

    lines.append("}")
    return "\n".join(lines) + "\n"
