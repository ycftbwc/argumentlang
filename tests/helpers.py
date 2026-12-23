"""Shared local test helper for compiling temporary .arg projects."""

from __future__ import annotations

import tempfile
from pathlib import Path

from dialectic.checker import CheckedProject, check_project
from dialectic.loader import load_project
from dialectic.semantics import AcceptanceMode, EvaluationResult, SemanticsKind, evaluate_project


def check_text(source: str, extra_files: dict[str, str] | None = None) -> CheckedProject:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        if extra_files:
            for rel, content in extra_files.items():
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
        entry = root / "main.arg"
        entry.write_text(source, encoding="utf-8")
        proj = load_project(entry)
        return check_project(proj)


def eval_text(
    source: str,
    semantics: SemanticsKind = "grounded",
    acceptance: AcceptanceMode = "skeptical",
    extra_files: dict[str, str] | None = None,
) -> EvaluationResult:
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        if extra_files:
            for rel, content in extra_files.items():
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text(content, encoding="utf-8")
        entry = root / "main.arg"
        entry.write_text(source, encoding="utf-8")
        proj = load_project(entry)
        checked = check_project(proj)
        return evaluate_project(checked, semantics=semantics, acceptance=acceptance)
