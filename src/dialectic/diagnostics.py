"""Source spans and Lean-like structured diagnostics."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


@dataclass(frozen=True, order=True)
class Span:
    """Exact 1-based source location span."""

    file: str
    line: int
    col: int
    end_line: int
    end_col: int

    def format_prefix(self) -> str:
        return f"{self.file}:{self.line}:{self.col}"

    def to_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "line": self.line,
            "col": self.col,
            "end_line": self.end_line,
            "end_col": self.end_col,
        }


SYNTHETIC_SPAN = Span(file="<builtin>", line=0, col=0, end_line=0, end_col=0)


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass(frozen=True)
class Diagnostic:
    """A structured compiler/checker diagnostic."""

    severity: Severity
    code: str
    message: str
    span: Span
    hint: str | None = None
    related: tuple[tuple[str, Span], ...] = ()

    def sort_key(self) -> tuple[str, int, int, int, str, str]:
        sev_rank = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.INFO: 2}[self.severity]
        return (
            self.span.file,
            self.span.line,
            self.span.col,
            sev_rank,
            self.code,
            self.message,
        )

    def format_text(self, source_lines_by_file: dict[str, list[str]] | None = None) -> str:
        out = [f"{self.span.format_prefix()}: {self.severity.value} [{self.code}]: {self.message}"]
        if source_lines_by_file and self.span.file in source_lines_by_file and self.span.line > 0:
            lines = source_lines_by_file[self.span.file]
            if 1 <= self.span.line <= len(lines):
                line_text = lines[self.span.line - 1]
                gutter = str(self.span.line)
                pad = " " * len(gutter)
                caret_pos = max(0, self.span.col - 1)
                width = 1
                if self.span.end_line == self.span.line and self.span.end_col > self.span.col:
                    width = self.span.end_col - self.span.col
                out.append(f"  {pad} |")
                out.append(f"  {gutter} | {line_text}")
                out.append(f"  {pad} | {' ' * caret_pos}{'^' * width}")
        if self.hint:
            out.append(f"  hint: {self.hint}")
        for label, rspan in self.related:
            out.append(f"  note: {rspan.format_prefix()}: {label}")
        return "\n".join(out)

    def to_dict(self) -> dict[str, Any]:
        return {
            "severity": self.severity.value,
            "code": self.code,
            "message": self.message,
            "span": self.span.to_dict(),
            "hint": self.hint,
            "related": [{"label": lbl, "span": sp.to_dict()} for lbl, sp in self.related],
        }


class DialecticError(Exception):
    """Raised when lexing/parsing/loading hits an unrecoverable diagnostic."""

    def __init__(self, diagnostic: Diagnostic) -> None:
        super().__init__(diagnostic.message)
        self.diagnostic = diagnostic
