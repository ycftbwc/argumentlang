"""Deterministic multi-file loader with import cycle and duplicate handling."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from dialectic.ast_nodes import Program
from dialectic.diagnostics import DialecticError, Diagnostic, Severity, Span
from dialectic.parser import parse_source


@dataclass(frozen=True)
class LoadedModule:
    """A parsed module together with its resolved path, display path, and alias."""

    path: Path
    display_path: str
    alias: str | None
    program: Program
    source_lines: list[str]
    imported_modules: tuple[str, ...]  # display_path keys in deterministic order


@dataclass(frozen=True)
class LoadedProject:
    """All modules reachable from an entry .arg file, in canonical topological order."""

    entry_path: str
    modules: dict[str, LoadedModule]
    load_order: tuple[str, ...]  # deterministic DFS postorder (dependencies before entry)
    source_lines_by_file: dict[str, list[str]]


def _display_path(target: Path, base_dir: Path) -> str:
    try:
        rel = target.relative_to(base_dir)
        return rel.as_posix()
    except ValueError:
        return target.as_posix()


def load_project(entry_file: str | Path) -> LoadedProject:
    """Load an entry .arg file and all transitive imports deterministically."""
    entry_abs = Path(entry_file).resolve()
    base_dir = entry_abs.parent

    if not entry_abs.is_file():
        raise DialecticError(
            Diagnostic(
                severity=Severity.ERROR,
                code="E_FILE_NOT_FOUND",
                message=f"File not found: '{entry_file}'",
                span=Span(file=str(entry_file), line=1, col=1, end_line=1, end_col=1),
            )
        )

    modules: dict[str, LoadedModule] = {}
    source_lines_by_file: dict[str, list[str]] = {}
    load_order: list[str] = []
    visiting: list[str] = []
    # Track canonical (abs_path, alias) -> display key so diamond imports load once
    seen_keys: dict[tuple[Path, str | None], str] = {}

    def visit(file_abs: Path, alias: str | None, import_span: Span | None) -> str:
        disp = _display_path(file_abs, base_dir)
        cache_key = (file_abs, alias)
        module_key = f"{alias}::{disp}" if alias else disp

        if module_key in visiting:
            cycle_start = visiting.index(module_key)
            cycle = visiting[cycle_start:] + [module_key]
            raise DialecticError(
                Diagnostic(
                    severity=Severity.ERROR,
                    code="E_IMPORT_CYCLE",
                    message=f"Circular import detected: {' -> '.join(cycle)}",
                    span=import_span or Span(file=disp, line=1, col=1, end_line=1, end_col=1),
                )
            )

        if cache_key in seen_keys:
            return seen_keys[cache_key]

        if not file_abs.is_file():
            raise DialecticError(
                Diagnostic(
                    severity=Severity.ERROR,
                    code="E_IMPORT_NOT_FOUND",
                    message=f"Imported file not found: '{file_abs}'",
                    span=import_span or Span(file=disp, line=1, col=1, end_line=1, end_col=1),
                )
            )

        visiting.append(module_key)
        text = file_abs.read_text(encoding="utf-8")
        lines = text.splitlines()
        source_lines_by_file[disp] = lines
        prog = parse_source(text, file=disp)

        child_keys: list[str] = []
        for imp in prog.imports:
            target_abs = (file_abs.parent / imp.path).resolve()
            child_alias = f"{alias}.{imp.alias}" if (alias and imp.alias) else (imp.alias or alias)
            child_key = visit(target_abs, child_alias, imp.span)
            child_keys.append(child_key)

        visiting.pop()
        seen_keys[cache_key] = module_key
        modules[module_key] = LoadedModule(
            path=file_abs,
            display_path=disp,
            alias=alias,
            program=prog,
            source_lines=lines,
            imported_modules=tuple(child_keys),
        )
        load_order.append(module_key)
        return module_key

    entry_key = visit(entry_abs, None, None)
    return LoadedProject(
        entry_path=entry_key,
        modules=modules,
        load_order=tuple(load_order),
        source_lines_by_file=source_lines_by_file,
    )
