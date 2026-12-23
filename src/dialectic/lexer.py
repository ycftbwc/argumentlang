"""Inline expression & claim reference tokenizer for Markdown-prose Dialectic."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum, auto

from dialectic.diagnostics import DialecticError, Diagnostic, Severity, Span


class TokenKind(Enum):
    IDENT = auto()
    BRACKET_TEXT = auto()  # [...] preserving spaces inside, or handled as name/args
    STRING = auto()
    INT = auto()
    FLOAT = auto()
    LPAREN = auto()
    RPAREN = auto()
    LBRACKET = auto()
    RBRACKET = auto()
    COLON = auto()
    COMMA = auto()
    DOT = auto()
    BANG = auto()
    EQ = auto()
    GT = auto()
    PIPE = auto()
    EOF = auto()


@dataclass(frozen=True)
class Token:
    kind: TokenKind
    lexeme: str
    value: object
    span: Span


def tokenize_inline(text: str, file: str, line: int, base_col: int = 1) -> list[Token]:
    """Tokenize an inline claim/rule/argument expression with exact 1-based spans."""
    tokens: list[Token] = []
    n = len(text)
    i = 0

    def mkspan(start: int, end: int) -> Span:
        return Span(file=file, line=line, col=base_col + start, end_line=line, end_col=base_col + end)

    def err(code: str, msg: str, start: int, end: int) -> DialecticError:
        return DialecticError(Diagnostic(Severity.ERROR, code, msg, mkspan(start, end)))

    while i < n:
        ch = text[i]
        if ch in (" ", "\t", "\r"):
            i += 1
            continue

        single = {
            "(": TokenKind.LPAREN,
            ")": TokenKind.RPAREN,
            "[": TokenKind.LBRACKET,
            "]": TokenKind.RBRACKET,
            ":": TokenKind.COLON,
            ",": TokenKind.COMMA,
            ".": TokenKind.DOT,
            "!": TokenKind.BANG,
            "=": TokenKind.EQ,
            ">": TokenKind.GT,
            "|": TokenKind.PIPE,
        }
        if ch in single:
            tokens.append(Token(single[ch], ch, ch, mkspan(i, i + 1)))
            i += 1
            continue

        if ch == '"':
            start = i
            i += 1
            chars: list[str] = []
            closed = False
            while i < n:
                c = text[i]
                if c == '"':
                    i += 1
                    closed = True
                    break
                if c == "\\":
                    i += 1
                    if i >= n:
                        raise err("E_LEX_UNTERMINATED_STRING", "Unterminated escape in string", start, i)
                    esc = text[i]
                    esc_map = {"n": "\n", "t": "\t", "r": "\r", '"': '"', "\\": "\\"}
                    if esc not in esc_map:
                        raise err("E_LEX_INVALID_ESCAPE", f"Invalid escape '\\{esc}'", i - 1, i + 1)
                    chars.append(esc_map[esc])
                    i += 1
                    continue
                chars.append(c)
                i += 1
            if not closed:
                raise err("E_LEX_UNTERMINATED_STRING", "Unterminated string literal", start, n)
            val = "".join(chars)
            tokens.append(Token(TokenKind.STRING, val, val, mkspan(start, i)))
            continue

        if ch.isdigit() or (ch == "-" and i + 1 < n and text[i + 1].isdigit()):
            start = i
            if ch == "-":
                i += 1
            while i < n and text[i].isdigit():
                i += 1
            is_float = False
            if i + 1 < n and text[i] == "." and text[i + 1].isdigit():
                is_float = True
                i += 1
                while i < n and text[i].isdigit():
                    i += 1
            lex = text[start:i]
            if is_float:
                tokens.append(Token(TokenKind.FLOAT, lex, float(lex), mkspan(start, i)))
            else:
                tokens.append(Token(TokenKind.INT, lex, int(lex), mkspan(start, i)))
            continue

        if ch.isalnum() or ch in ("_", "-"):
            start = i
            while i < n and (text[i].isalnum() or text[i] in ("_", "-")):
                i += 1
            lex = text[start:i]
            tokens.append(Token(TokenKind.IDENT, lex, lex, mkspan(start, i)))
            continue

        raise err("E_LEX_UNEXPECTED_CHAR", f"Unexpected character '{ch}'", i, i + 1)

    tokens.append(Token(TokenKind.EOF, "", None, mkspan(n, n)))
    return tokens
