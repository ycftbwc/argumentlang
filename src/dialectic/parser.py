"""Literate Markdown-compatible parser for Dialectic (.arg.md / .arg) files."""

from __future__ import annotations

import re
from dataclasses import dataclass

from dialectic.ast_nodes import (
    ArgDecl,
    ArgStmt,
    ByContradictionStmt,
    CaseBranch,
    CasesStmt,
    ClaimDecl,
    ClaimMeta,
    ClaimRef,
    ConcludeStmt,
    ContradictStmt,
    ContraryDecl,
    CriticalQuestion,
    HaveStmt,
    HoleStmt,
    IdentExpr,
    ImportDecl,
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
    RuleKind,
    SchemeDecl,
    StatusKind,
    TermExpr,
    TopDecl,
    TypeDecl,
    UseStmt,
)
from dialectic.diagnostics import DialecticError, Diagnostic, Severity, Span
from dialectic.lexer import Token, TokenKind, tokenize_inline

VALID_STATUSES: frozenset[str] = frozenset(
    {"axiom", "conceded", "empirical", "assumption", "contested", "claim", "hole"}
)

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
BULLET_RE = re.compile(r"^[-*+]\s+(.*)$")
HR_RE = re.compile(r"^(\*(?:\s*\*){2,}|-(?:\s*-){2,}|_(?:\s*_){2,})\s*$")

ARG_FIELD_KEYS: frozenset[str] = frozenset(
    {
        "therefore",
        "conclusion",
        "claims",
        "against",
        "strength",
        "kind",
        "unless",
        "confidence",
        "summary",
        "statement",
        "hole",
        "reason",
        "by",
        "because",
        "cases",
        "conclude",
        "contradiction",
        "contradict",
        "todo",
    }
)


@dataclass(frozen=True)
class SourceLine:
    line_no: int
    indent: int
    text: str
    col: int
    raw: str
    after_blank: bool


def _strip_quotes(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        inner = s[1:-1]
        return (
            inner.replace('\\"', '"')
            .replace("\\n", "\n")
            .replace("\\t", "\t")
            .replace("\\r", "\r")
            .replace("\\\\", "\\")
        )
    return s


def _strip_md_inline(s: str) -> str:
    """Strip outer Markdown emphasis (`**...**`, `__...__`, `*...*`, `_..._`, `` `...` ``) cleanly."""
    s = s.strip()
    changed = True
    while changed and len(s) >= 2:
        changed = False
        if ((s.startswith("**") and s.endswith("**")) or (s.startswith("__") and s.endswith("__"))) and len(s) > 4:
            s = s[2:-2].strip()
            changed = True
        elif s.startswith("`") and s.endswith("`") and s.count("`") == 2:
            s = s[1:-1].strip()
            changed = True
        elif s.startswith("*") and s.endswith("*") and not s.startswith("**") and len(s) > 2:
            s = s[1:-1].strip()
            changed = True
        elif s.startswith("_") and s.endswith("_") and not s.startswith("__") and len(s) > 2:
            inner = s[1:-1].strip()
            if (inner.startswith("(") and inner.endswith(")")) or " " in inner:
                s = inner
                changed = True
    return s


def _parse_confidence_val(raw: str, file: str, line: int, col: int) -> float:
    s = raw.strip()
    is_pct = s.endswith("%")
    if is_pct:
        s = s[:-1].strip()
    try:
        val = float(s)
    except ValueError as exc:
        raise DialecticError(
            Diagnostic(
                Severity.ERROR,
                "E_PARSE_CONFIDENCE",
                f"Expected numeric confidence (e.g. 0.85 or 85%), got '{raw}'",
                Span(file, line, col, line, col + len(raw)),
            )
        ) from exc
    return val / 100.0 if is_pct else val


def _preprocess_lines(source: str, file: str) -> list[SourceLine]:
    """Strip <!-- ... --> comments, fenced code blocks, HRs, tables, and full-line // comments."""
    raw_lines = source.splitlines()
    out: list[SourceLine] = []
    in_html_comment = False
    comment_start_line = 1
    in_fence: str | None = None
    saw_blank = False

    for idx, raw in enumerate(raw_lines, 1):
        stripped_raw = raw.lstrip(" ")
        if in_fence is not None:
            if stripped_raw.startswith(in_fence):
                in_fence = None
            continue
        if stripped_raw.startswith("```") or stripped_raw.startswith("~~~"):
            in_fence = stripped_raw[:3]
            saw_blank = True
            continue

        line = raw
        if in_html_comment:
            end_pos = line.find("-->")
            if end_pos == -1:
                continue
            line = (" " * (end_pos + 3)) + line[end_pos + 3 :]
            in_html_comment = False

        cleaned: list[str] = []
        i = 0
        n = len(line)
        in_str = False
        while i < n:
            ch = line[i]
            if ch == '"' and (i == 0 or line[i - 1] != "\\"):
                in_str = not in_str
                cleaned.append(ch)
                i += 1
                continue
            if not in_str and line.startswith("<!--", i):
                end_pos = line.find("-->", i + 4)
                if end_pos == -1:
                    in_html_comment = True
                    comment_start_line = idx
                    break
                cleaned.append(" " * (end_pos + 3 - i))
                i = end_pos + 3
                continue
            cleaned.append(ch)
            i += 1

        processed = "".join(cleaned)
        stripped = processed.lstrip(" ")
        if not stripped or stripped.startswith("//"):
            saw_blank = True
            continue
        if HR_RE.match(stripped.rstrip()):
            saw_blank = True
            continue
        if stripped.startswith("|") and "|" in stripped[1:]:
            saw_blank = True
            continue

        indent = len(processed) - len(stripped)
        if "\t" in processed[:indent]:
            raise DialecticError(
                Diagnostic(
                    Severity.ERROR,
                    "E_LEX_TAB_INDENT",
                    "Use spaces (not tabs) for indentation",
                    Span(file, idx, 1, idx, indent + 1),
                )
            )
        out.append(
            SourceLine(
                line_no=idx,
                indent=indent,
                text=stripped.rstrip(),
                col=indent + 1,
                raw=raw,
                after_blank=saw_blank,
            )
        )
        saw_blank = False

    if in_html_comment:
        raise DialecticError(
            Diagnostic(
                Severity.ERROR,
                "E_LEX_UNTERMINATED_COMMENT",
                "Unterminated '<!-- ... -->' comment",
                Span(file, comment_start_line, 1, comment_start_line, 5),
            )
        )
    return _fold_wrapped_lines(out)


def _is_blockquote_directive_start(body: str) -> bool:
    clean = re.sub(r"^\*\*([^*:]+?)(:?)\*\*", lambda m: f"{m.group(1)}{m.group(2)}", body).strip().lower()
    return bool(
        re.match(
            r"^(module:|import:|type\b|entity\b|entities\b|let\b|prefer\b|contrary:|note\b)",
            clean,
        )
    )


def _fold_wrapped_lines(lines: list[SourceLine]) -> list[SourceLine]:
    """Fold CommonMark / Prettier soft-wrapped continuation lines into their parent bullet, blockquote, or claim."""
    folded: list[SourceLine] = []
    for ln in lines:
        if folded and not ln.after_blank:
            prev = folded[-1]
            is_new_block = bool(
                HEADING_RE.match(ln.text)
                or BULLET_RE.match(ln.text)
                or (ln.indent == 0 and (ln.text.startswith("[") or ln.text.lower().startswith("premise ")))
            )
            if prev.text.startswith(">") and ln.text.startswith(">"):
                cont = ln.text[1:].strip()
                if cont and not _is_blockquote_directive_start(cont):
                    folded[-1] = SourceLine(
                        prev.line_no,
                        prev.indent,
                        f"{prev.text} {cont}".rstrip(),
                        prev.col,
                        prev.raw,
                        prev.after_blank,
                    )
                    continue
            elif not is_new_block and not ln.text.startswith(">") and (
                BULLET_RE.match(prev.text)
                or (prev.indent == 0 and (prev.text.startswith("[") or prev.text.lower().startswith("premise ")))
            ):
                folded[-1] = SourceLine(
                    prev.line_no,
                    prev.indent,
                    f"{prev.text} {ln.text}".rstrip(),
                    prev.col,
                    prev.raw,
                    prev.after_blank,
                )
                continue
        folded.append(ln)
    return folded


class InlineParser:
    """Parses inline claim references, terms, and bracketed/backticked names."""

    def __init__(self, text: str, file: str, line: int, base_col: int) -> None:
        self.text = text
        self.file = file
        self.line = line
        self.base_col = base_col
        self.tokens = tokenize_inline(text, file, line, base_col)
        self.pos = 0

    def cur(self) -> Token:
        return self.tokens[self.pos]

    def advance(self) -> Token:
        t = self.tokens[self.pos]
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return t

    def err(self, code: str, msg: str, tok: Token | None = None) -> DialecticError:
        t = tok or self.cur()
        return DialecticError(Diagnostic(Severity.ERROR, code, msg, t.span))

    def _span(self, start: Span, end: Span) -> Span:
        return Span(self.file, start.line, start.col, end.end_line, end.end_col)

    def _parse_bracket_span_content(self) -> tuple[str, Span]:
        lb = self.cur()
        if lb.kind != TokenKind.LBRACKET:
            raise self.err("E_PARSE_EXPECTED", "Expected '['")
        start_offset = lb.span.col - self.base_col
        depth = 0
        i = start_offset
        n = len(self.text)
        in_str = False
        while i < n:
            ch = self.text[i]
            if ch == '"' and (i == 0 or self.text[i - 1] != "\\"):
                in_str = not in_str
            elif not in_str:
                if ch == "[":
                    depth += 1
                elif ch == "]":
                    depth -= 1
                    if depth == 0:
                        inner = self.text[start_offset + 1 : i]
                        end_col = self.base_col + i + 1
                        while self.cur().kind != TokenKind.EOF and self.cur().span.end_col <= end_col:
                            self.advance()
                        return inner, Span(self.file, self.line, lb.span.col, self.line, end_col)
            i += 1
        raise self.err("E_PARSE_UNCLOSED_BRACKET", "Unclosed '['", lb)

    def parse_claim_ref(self) -> ClaimRef:
        start_span = self.cur().span
        neg = False
        while True:
            if self.cur().kind == TokenKind.BANG:
                neg = not neg
                self.advance()
            elif self.cur().kind == TokenKind.IDENT and self.cur().lexeme.lower() == "not":
                neg = not neg
                self.advance()
            else:
                break

        ns_prefix = ""
        if self.cur().kind == TokenKind.IDENT:
            first = self.advance()
            parts = [first.lexeme]
            end_sp = first.span
            while self.cur().kind == TokenKind.DOT:
                self.advance()
                if self.cur().kind == TokenKind.LBRACKET:
                    ns_prefix = ".".join(parts) + "."
                    break
                nxt = self.cur()
                if nxt.kind != TokenKind.IDENT:
                    raise self.err("E_PARSE_EXPECTED", "Expected identifier after '.'")
                self.advance()
                parts.append(nxt.lexeme)
                end_sp = nxt.span
            if not ns_prefix:
                name = ".".join(parts)
                args: tuple[TermExpr, ...] = ()
                if self.cur().kind == TokenKind.LPAREN:
                    args, end_sp = self._parse_arg_tuple()
                return ClaimRef(name=name, args=args, negated=neg, span=self._span(start_span, end_sp))

        if self.cur().kind == TokenKind.LBRACKET:
            inner, bspan = self._parse_bracket_span_content()
            inner_col = bspan.col + 1
            cname, args = _parse_bracket_claim_inner(inner, self.file, self.line, inner_col, bspan)
            full_name = f"{ns_prefix}{cname}"
            return ClaimRef(name=full_name, args=args, negated=neg, span=self._span(start_span, bspan))

        raise self.err("E_PARSE_CLAIM_REF", f"Expected claim reference, got '{self.cur().lexeme or self.cur().kind.name}'")

    def _parse_arg_tuple(self) -> tuple[tuple[TermExpr, ...], Span]:
        self.advance()  # '('
        args: list[TermExpr] = []
        if self.cur().kind != TokenKind.RPAREN:
            while True:
                args.append(self.parse_term_expr())
                if self.cur().kind == TokenKind.COMMA:
                    self.advance()
                else:
                    break
        if self.cur().kind != TokenKind.RPAREN:
            raise self.err("E_PARSE_EXPECTED", "Expected ')' after arguments")
        rp = self.advance()
        return tuple(args), rp.span

    def parse_term_expr(self) -> TermExpr:
        t = self.cur()
        if t.kind == TokenKind.INT:
            self.advance()
            return LiteralExpr(int(t.value), "Int", t.span)  # type: ignore[arg-type]
        if t.kind == TokenKind.FLOAT:
            self.advance()
            return LiteralExpr(float(t.value), "Float", t.span)  # type: ignore[arg-type]
        if t.kind == TokenKind.STRING:
            self.advance()
            return LiteralExpr(str(t.value), "String", t.span)
        if t.kind == TokenKind.IDENT and t.lexeme in ("true", "false"):
            self.advance()
            return LiteralExpr(t.lexeme == "true", "Bool", t.span)
        if t.kind in (TokenKind.BANG, TokenKind.LBRACKET) or (t.kind == TokenKind.IDENT and t.lexeme.lower() == "not"):
            return self.parse_claim_ref()
        if t.kind == TokenKind.IDENT:
            first = self.advance()
            parts = [first.lexeme]
            end_sp = first.span
            while self.cur().kind == TokenKind.DOT:
                self.advance()
                if self.cur().kind == TokenKind.LBRACKET:
                    inner, bspan = self._parse_bracket_span_content()
                    cname, cargs = _parse_bracket_claim_inner(inner, self.file, self.line, bspan.col + 1, bspan)
                    return ClaimRef(name=".".join(parts) + "." + cname, args=cargs, negated=False, span=self._span(first.span, bspan))
                if self.cur().kind != TokenKind.IDENT:
                    raise self.err("E_PARSE_EXPECTED", "Expected identifier after '.'")
                nxt = self.advance()
                parts.append(nxt.lexeme)
                end_sp = nxt.span
            qname = ".".join(parts)
            if self.cur().kind == TokenKind.LPAREN:
                args, rp_sp = self._parse_arg_tuple()
                return ClaimRef(name=qname, args=args, negated=False, span=self._span(first.span, rp_sp))
            return IdentExpr(qname, self._span(first.span, end_sp))
        raise self.err("E_PARSE_TERM", f"Expected term expression, got '{t.lexeme or t.kind.name}'")


def _split_top_level(text: str, sep: str = ",") -> list[tuple[str, int]]:
    res: list[tuple[str, int]] = []
    p_depth = 0
    b_depth = 0
    in_str = False
    start = 0
    for i, ch in enumerate(text):
        if ch == '"' and (i == 0 or text[i - 1] != "\\"):
            in_str = not in_str
        elif not in_str:
            if ch == "(":
                p_depth += 1
            elif ch == ")":
                p_depth = max(0, p_depth - 1)
            elif ch == "[":
                b_depth += 1
            elif ch == "]":
                b_depth = max(0, b_depth - 1)
            elif ch == sep and p_depth == 0 and b_depth == 0:
                res.append((text[start:i], start))
                start = i + 1
    res.append((text[start:], start))
    return res


def _parse_bracket_claim_inner(
    inner: str, file: str, line: int, base_col: int, span: Span
) -> tuple[str, tuple[TermExpr, ...]]:
    stripped = inner.strip()
    if not stripped:
        raise DialecticError(Diagnostic(Severity.ERROR, "E_PARSE_EMPTY_BRACKET", "Empty '[]' claim name", span))
    paren_idx = stripped.find("(")
    if paren_idx != -1 and stripped.endswith(")"):
        name_part = stripped[:paren_idx].strip()
        args_part = stripped[paren_idx + 1 : -1].strip()
        if not name_part:
            raise DialecticError(Diagnostic(Severity.ERROR, "E_PARSE_CLAIM_REF", "Missing claim name before '('", span))
        if not args_part:
            return name_part, ()
        ip = InlineParser(f"({args_part})", file, line, base_col + stripped.find("("))
        args, _ = ip._parse_arg_tuple()
        return name_part, args
    return stripped, ()


def _clean_ref_text(text: str) -> str:
    """Allow `**Claim**`, `` `Claim` ``, `not **Claim**`, `!**Claim**`, and multi-word prose refs."""
    s = _strip_md_inline(text)
    # Strip negation prefix first, clean inside, re-wrap if multi-word
    neg = False
    while True:
        sl = s.lower()
        if s.startswith("!"):
            neg = not neg
            s = _strip_md_inline(s[1:])
        elif sl.startswith("not "):
            neg = not neg
            s = _strip_md_inline(s[4:])
        else:
            break
    prefix = "!" if neg else ""
    if s.startswith("[") and s.endswith("]"):
        return f"{prefix}{s}"
    # Multi-word name without brackets/parens (e.g. `Go remote` or `Core.Go remote`)
    if " " in s and "(" not in s:
        return f"{prefix}[{s}]"
    return f"{prefix}{s}"


def _parse_claim_ref_exact(text: str, file: str, line: int, base_col: int) -> ClaimRef:
    cleaned = _clean_ref_text(text)
    ip = InlineParser(cleaned, file, line, base_col)
    cref = ip.parse_claim_ref()
    if ip.cur().kind != TokenKind.EOF:
        raise ip.err("E_PARSE_TRAILING", f"Unexpected trailing token '{ip.cur().lexeme}'")
    return cref


def _parse_claim_ref_list(text: str, file: str, line: int, base_col: int) -> list[ClaimRef]:
    out: list[ClaimRef] = []
    for piece, off in _split_top_level(text, ","):
        sp = piece.strip()
        if not sp:
            continue
        lead = len(piece) - len(piece.lstrip())
        out.append(_parse_claim_ref_exact(sp, file, line, base_col + off + lead))
    return out


def _parse_params_str(params_text: str, file: str, line: int, base_col: int) -> tuple[Param, ...]:
    if not params_text.strip():
        return ()
    params: list[Param] = []
    for piece, off in _split_top_level(params_text, ","):
        sp = piece.strip()
        lead = len(piece) - len(piece.lstrip())
        pcol = base_col + off + lead
        if ":" not in sp:
            raise DialecticError(
                Diagnostic(
                    Severity.ERROR,
                    "E_PARSE_EXPECTED",
                    f"Expected 'param: Type' in parameter '{sp}'",
                    Span(file, line, pcol, line, pcol + len(sp)),
                )
            )
        pname, ptype = sp.split(":", 1)
        pname_s = pname.strip()
        ptype_s = ptype.strip()
        if not pname_s or not ptype_s:
            raise DialecticError(
                Diagnostic(
                    Severity.ERROR,
                    "E_PARSE_EXPECTED",
                    "Invalid parameter declaration",
                    Span(file, line, pcol, line, pcol + len(sp)),
                )
            )
        params.append(Param(pname_s, ptype_s, Span(file, line, pcol, line, pcol + len(sp))))
    return tuple(params)


def _find_matching_bracket(s: str, start: int = 0) -> int:
    depth = 0
    in_str = False
    for i in range(start, len(s)):
        c = s[i]
        if c == '"' and (i == 0 or s[i - 1] != "\\"):
            in_str = not in_str
        elif not in_str:
            if c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
                if depth == 0:
                    return i
    return -1


def _find_matching_paren(s: str, start: int = 0) -> int:
    depth = 0
    in_str = False
    for i in range(start, len(s)):
        c = s[i]
        if c == '"' and (i == 0 or s[i - 1] != "\\"):
            in_str = not in_str
        elif not in_str:
            if c == "(":
                depth += 1
            elif c == ")":
                depth -= 1
                if depth == 0:
                    return i
    return -1


def _parse_arg_or_claim_target(text: str) -> str:
    s = _strip_md_inline(text)
    if s.startswith("[") and s.endswith("]"):
        return s[1:-1].strip()
    return _strip_quotes(s)


def _find_top_level_arrow(s: str) -> tuple[int, str] | None:
    """Find top-level `=>`, `~>`, or `->` outside parens/brackets/quotes."""
    p_depth = 0
    b_depth = 0
    in_str = False
    i = 0
    n = len(s)
    while i < n - 1:
        c = s[i]
        if c == '"' and (i == 0 or s[i - 1] != "\\"):
            in_str = not in_str
        elif not in_str:
            if c == "(":
                p_depth += 1
            elif c == ")":
                p_depth = max(0, p_depth - 1)
            elif c == "[":
                b_depth += 1
            elif c == "]":
                b_depth = max(0, b_depth - 1)
            elif p_depth == 0 and b_depth == 0:
                two = s[i : i + 2]
                if two in ("=>", "~>", "->"):
                    return i, two
        i += 1
    return None


def _find_top_level_keyword(s: str, kw: str) -> int:
    p_depth = 0
    b_depth = 0
    in_str = False
    n = len(s)
    klen = len(kw)
    for i in range(n):
        c = s[i]
        if c == '"' and (i == 0 or s[i - 1] != "\\"):
            in_str = not in_str
        elif not in_str:
            if c == "(":
                p_depth += 1
            elif c == ")":
                p_depth = max(0, p_depth - 1)
            elif c == "[":
                b_depth += 1
            elif c == "]":
                b_depth = max(0, b_depth - 1)
            elif p_depth == 0 and b_depth == 0:
                if s[i : i + klen].lower() == kw:
                    prev_ok = i > 0 and s[i - 1].isspace()
                    next_ok = i + klen < n and s[i + klen].isspace()
                    if prev_ok and next_ok:
                        return i
    return -1


def _split_bullet_key_val(item: str) -> tuple[str | None, str]:
    """Extract Markdown-friendly `- **Key:** val`, `- __Key:__ val`, `- **Key**: val`, or `- key: val`."""
    m_in = re.match(r"^(?:\*\*|__)([^*_:]+):(?:\*\*|__)\s*(.*)$", item)
    if m_in:
        return m_in.group(1).strip().lower(), m_in.group(2).strip()
    m_out = re.match(r"^(?:\*\*|__)([^*_]+)(?:\*\*|__)\s*:\s*(.*)$", item)
    if m_out:
        return m_out.group(1).strip().lower(), m_out.group(2).strip()
    if ":" in item:
        left, right = item.split(":", 1)
        left_clean = left.strip()
        if left_clean and "[" not in left_clean and "(" not in left_clean and len(left_clean.split()) <= 3:
            return left_clean.lower(), right.strip()
    return None, item


class MarkdownParser:
    """Literate Markdown-prose parser for Dialectic (.arg.md / .arg)."""

    def __init__(self, lines: list[SourceLine], file: str) -> None:
        self.lines = lines
        self.file = file
        self.pos = 0

    def cur(self) -> SourceLine | None:
        return self.lines[self.pos] if self.pos < len(self.lines) else None

    def advance(self) -> SourceLine:
        ln = self.lines[self.pos]
        self.pos += 1
        return ln

    def err(self, code: str, msg: str, ln: SourceLine, hint: str | None = None) -> DialecticError:
        return DialecticError(
            Diagnostic(
                Severity.ERROR,
                code,
                msg,
                Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text)),
                hint=hint,
            )
        )

    def parse_program(self) -> Program:
        imports: list[ImportDecl] = []
        decls, module_name = self._parse_scope(min_heading_level=0, imports=imports, allow_module=True)
        end_line = self.lines[-1].line_no if self.lines else 1
        return Program(
            file=self.file,
            module_name=module_name,
            imports=tuple(imports),
            decls=tuple(decls),
            span=Span(self.file, 1, 1, end_line, 1),
        )

    def _looks_like_top_claim_bullet(self, text: str, in_claims_section: bool) -> bool:
        bm = BULLET_RE.match(text)
        if not bm:
            return False
        item = bm.group(1).strip()
        if re.match(r"^(claim|premise|axiom|fact|assumption|contested)\b", item, flags=re.IGNORECASE):
            return True
        if item.startswith("**"):
            return True
        if in_claims_section and ":" in item:
            return True
        return False

    def _looks_like_top_directive_bullet(self, text: str) -> bool:
        bm = BULLET_RE.match(text)
        if not bm:
            return False
        item = bm.group(1).strip()
        cleaned = re.sub(r"^\*\*([^*]+?):?\*\*", r"\1", item).strip()
        return bool(
            re.match(
                r"^(module|import|type|entity|entities|let|prefer|contrary)\b(\s*:|\s+|\s*\()",
                cleaned,
                flags=re.IGNORECASE,
            )
        )

    def _parse_scope(
        self,
        min_heading_level: int,
        imports: list[ImportDecl],
        allow_module: bool = False,
    ) -> tuple[list[TopDecl], str | None]:
        decls: list[TopDecl] = []
        module_name: str | None = None
        seen_non_import = False
        in_claims_section = False

        while (ln := self.cur()) is not None:
            hm = HEADING_RE.match(ln.text)
            if hm:
                level = len(hm.group(1))
                title = hm.group(2).strip()
                if level <= min_heading_level:
                    break
                kw, rest = self._split_colon_header(title)
                kw_l = _strip_md_inline(kw).lower() if kw else ""

                if level == 2 and kw_l == "namespace":
                    seen_non_import = True
                    in_claims_section = False
                    self.advance()
                    ns_name = _strip_md_inline(rest.strip())
                    if not ns_name:
                        raise self.err("E_PARSE_EXPECTED", "Expected namespace name after 'Namespace:'", ln)
                    inner_decls, _ = self._parse_scope(min_heading_level=2, imports=imports, allow_module=False)
                    end_sp = inner_decls[-1].span if inner_decls else Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text))
                    decls.append(
                        NamespaceDecl(
                            name=ns_name,
                            decls=tuple(inner_decls),
                            span=Span(self.file, ln.line_no, ln.col, end_sp.end_line, end_sp.end_col),
                        )
                    )
                    continue

                if kw_l == "end namespace" or title.lower() == "end namespace":
                    self.advance()
                    in_claims_section = False
                    if min_heading_level >= 2:
                        break
                    continue

                if kw_l in ("argument", "arg", "rebuttal", "rebut", "undercutter", "undercut"):
                    seen_non_import = True
                    in_claims_section = False
                    decls.append(self._parse_arg_section(kw_l, rest, level, ln))
                    continue

                if kw_l == "rule":
                    seen_non_import = True
                    in_claims_section = False
                    decls.append(self._parse_rule_section(rest, level, ln))
                    continue

                if kw_l == "scheme":
                    seen_non_import = True
                    in_claims_section = False
                    decls.append(self._parse_scheme_section(rest, level, ln))
                    continue

                typo_map = {
                    "argumnt": "Argument",
                    "arguement": "Argument",
                    "rebutal": "Rebuttal",
                    "rebuttle": "Rebuttal",
                    "undercuter": "Undercutter",
                    "namesapce": "Namespace",
                    "schme": "Scheme",
                }
                if kw_l in typo_map:
                    raise self.err(
                        "E_PARSE_UNKNOWN_HEADING",
                        f"Unknown declaration heading '{kw}:'",
                        ln,
                        hint=f"Did you mean '{typo_map[kw_l]}:'?",
                    )

                # Standard Markdown section heading; enable Claims shorthand under Claims/Premises headings
                t_clean = _strip_md_inline(title).lower()
                in_claims_section = t_clean in (
                    "claims",
                    "premises",
                    "claims & premises",
                    "claims and premises",
                    "iddialar",
                    "iddialar ve öncüller",
                    "iddialar ve onculer",
                    "what we know",
                )
                self.advance()
                continue

            if ln.text.startswith(">"):
                self.advance()
                d_or_imp = self._parse_directive_text(ln.text[1:].strip(), ln, is_blockquote=True)
                if isinstance(d_or_imp, tuple) and d_or_imp[0] == "module":
                    if not allow_module or seen_non_import:
                        raise self.err("E_PARSE_MODULE", "'Module:' must appear at the top of the file", ln)
                    module_name = d_or_imp[1]
                elif isinstance(d_or_imp, ImportDecl):
                    if seen_non_import:
                        raise self.err("E_PARSE_IMPORT_ORDER", "'Import:' declarations must appear before other declarations", ln)
                    imports.append(d_or_imp)
                elif d_or_imp is not None:
                    seen_non_import = True
                    decls.append(d_or_imp)
                continue

            if self._looks_like_top_directive_bullet(ln.text):
                self.advance()
                bm = BULLET_RE.match(ln.text)
                assert bm is not None
                d_or_imp = self._parse_directive_text(bm.group(1).strip(), ln, is_blockquote=False)
                if isinstance(d_or_imp, tuple) and d_or_imp[0] == "module":
                    if not allow_module or seen_non_import:
                        raise self.err("E_PARSE_MODULE", "'Module:' must appear at the top of the file", ln)
                    module_name = d_or_imp[1]
                elif isinstance(d_or_imp, ImportDecl):
                    if seen_non_import:
                        raise self.err("E_PARSE_IMPORT_ORDER", "'Import:' declarations must appear before other declarations", ln)
                    imports.append(d_or_imp)
                elif d_or_imp is not None:
                    seen_non_import = True
                    decls.append(d_or_imp)
                continue

            if ln.text.startswith("[") or ln.text.lower().startswith("premise "):
                seen_non_import = True
                decls.append(self._parse_bracket_claim_or_premise())
                continue

            if self._looks_like_top_claim_bullet(ln.text, in_claims_section):
                seen_non_import = True
                decls.append(self._parse_md_claim_bullet())
                continue

            # Free-form Literate Markdown prose / narrative bullets outside formal blocks!
            self.advance()

        return decls, module_name

    def _split_colon_header(self, title: str) -> tuple[str | None, str]:
        if ":" not in title:
            return None, title
        left, right = title.split(":", 1)
        return left.strip(), right.strip()

    def _parse_directive_text(
        self, raw_body: str, ln: SourceLine, is_blockquote: bool
    ) -> TopDecl | ImportDecl | tuple[str, str] | None:
        # Normalize leading bold on keyword (`**Prefer** ...` -> `Prefer ...`, `**Import:**` -> `Import:`)
        body = re.sub(r"^\*\*([^*:]+?)(:?)\*\*", lambda m: f"{m.group(1)}{m.group(2)}", raw_body).strip()
        sp = Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text))
        if not body:
            return None
        lower = body.lower()

        if lower.startswith("note:") or lower.startswith("note "):
            return None

        if lower.startswith("module:"):
            mname = _strip_md_inline(body.split(":", 1)[1].strip())
            if not mname:
                raise self.err("E_PARSE_EXPECTED", "Expected module name after 'Module:'", ln)
            return ("module", mname)

        if lower.startswith("import:"):
            rest = body.split(":", 1)[1].strip()
            m = re.match(r'^(".*?"|`.*?`|\S+)(?:\s+as\s+([A-Za-z_][A-Za-z0-9_]*))?$', rest)
            if not m:
                raise self.err("E_PARSE_EXPECTED", "Expected 'Import: \"path.arg.md\" [as Alias]'", ln)
            p_clean = _strip_quotes(_strip_md_inline(m.group(1)))
            return ImportDecl(path=p_clean, alias=m.group(2), span=sp)

        if lower.startswith("type:") or lower.startswith("type "):
            rest = body[4:].lstrip()
            if rest.startswith(":"):
                rest = rest[1:].strip()
            if "=" in rest:
                tname, vpart = rest.split("=", 1)
                variants = tuple(_strip_md_inline(v) for v in vpart.split("|") if v.strip())
                return TypeDecl(name=_strip_md_inline(tname), variants=variants, span=sp)
            if ":" in rest:
                tname, vpart = rest.split(":", 1)
                variants = tuple(_strip_md_inline(v) for v in vpart.split("|") if v.strip())
                return TypeDecl(name=_strip_md_inline(tname), variants=variants, span=sp)
            if not rest:
                raise self.err("E_PARSE_EXPECTED", "Expected type name in 'Type:'", ln)
            return TypeDecl(name=_strip_md_inline(rest), variants=(), span=sp)

        if lower.startswith("entity ") or lower.startswith("entity:") or lower.startswith("let "):
            rest = body.split(None, 1)[1].strip() if " " in body else ""
            if rest.startswith(":"):
                rest = rest[1:].strip()
            if ":" not in rest:
                raise self.err("E_PARSE_EXPECTED", "Expected 'Entity name: Type'", ln)
            lhs, rhs = rest.split(":", 1)
            val_expr: TermExpr | None = None
            if "=" in rhs:
                tpart, vpart = rhs.split("=", 1)
                val_expr = InlineParser(vpart.strip(), self.file, ln.line_no, ln.col).parse_term_expr()
                tname = _strip_md_inline(tpart)
            else:
                tname = _strip_md_inline(rhs)
            return LetDecl(name=_strip_md_inline(lhs), type_name=tname, value=val_expr, span=sp)

        if lower.startswith("entities"):
            m = re.match(r"^entities\s*\(\s*([^)]+)\s*\)\s*:\s*(.+)$", body, flags=re.IGNORECASE)
            if not m:
                raise self.err("E_PARSE_EXPECTED", "Expected 'Entities (TypeName): a, b, c'", ln)
            tname = _strip_md_inline(m.group(1))
            names = [_strip_md_inline(x) for x in m.group(2).split(",") if x.strip()]
            if not names:
                raise self.err("E_PARSE_EXPECTED", "Expected at least one entity name", ln)
            return NamespaceDecl(
                name="",
                decls=tuple(LetDecl(name=nm, type_name=tname, value=None, span=sp) for nm in names),
                span=sp,
            )

        if lower.startswith("prefer ") or lower.startswith("prefer:"):
            rest = body[6:].lstrip(" :").strip()
            if ":" not in rest:
                raise self.err("E_PARSE_EXPECTED", "Expected ': <justification>' in Prefer declaration", ln)
            pair_part, just_part = rest.split(":", 1)
            just = _strip_quotes(just_part.strip())
            if not just:
                raise self.err("E_PARSE_EXPECTED", "Preference requires a justification after ':'", ln)
            if ">" in pair_part:
                hi, lo = pair_part.split(">", 1)
            else:
                m_over = re.match(r"^(.*?)\s+over\s+(.*)$", pair_part, flags=re.IGNORECASE)
                if not m_over:
                    raise self.err("E_PARSE_EXPECTED", "Expected 'Prefer A over B: reason' or 'Prefer A > B: reason'", ln)
                hi, lo = m_over.group(1), m_over.group(2)
            return PreferDecl(
                higher=_parse_arg_or_claim_target(hi),
                lower=_parse_arg_or_claim_target(lo),
                justification=just,
                span=sp,
            )

        if lower.startswith("contrary:"):
            rest = body.split(":", 1)[1].strip()
            stmt: str | None = None
            for sep in (" — ", " -- "):
                if sep in rest:
                    rest, stmt_raw = rest.split(sep, 1)
                    stmt = _strip_quotes(stmt_raw.strip())
                    break
            m_vs = re.match(r"^(.*?)\s+vs\.?\s+(.*)$", rest, flags=re.IGNORECASE)
            if m_vs:
                l_txt, r_txt = m_vs.group(1).strip(), m_vs.group(2).strip()
            else:
                parts = _split_top_level(rest, ",")
                if len(parts) != 2:
                    raise self.err("E_PARSE_EXPECTED", "Expected 'Contrary: ClaimA vs ClaimB [— reason]'", ln)
                l_txt, r_txt = parts[0][0].strip(), parts[1][0].strip()
            left = _parse_claim_ref_exact(l_txt, self.file, ln.line_no, ln.col)
            right = _parse_claim_ref_exact(r_txt, self.file, ln.line_no, ln.col)
            return ContraryDecl(left=left, right=right, statement=stmt, span=sp)

        if is_blockquote:
            # Check directive typos in `> ...`, otherwise allow regular Markdown prose blockquotes!
            first_word = body.split()[0].rstrip(":").lower()
            typo_dirs = {"prefr": "Prefer", "improt": "Import", "imprt": "Import", "contrry": "Contrary", "entiy": "Entity"}
            if first_word in typo_dirs:
                raise self.err("E_PARSE_DIRECTIVE", f"Unknown directive '{first_word}'", ln, hint=f"Did you mean '{typo_dirs[first_word]}'?")
            return None

        raise self.err("E_PARSE_DIRECTIVE", f"Unknown directive '{body}'", ln)

    def _parse_inline_meta_paren(
        self, paren_text: str, ln: SourceLine
    ) -> tuple[StatusKind | None, float | None, str | None]:
        """Parse inline badges like `*(empirical, 80%, source: Rowe 1979)*` or `(axiom)`."""
        status: StatusKind | None = None
        confidence: float | None = None
        source: str | None = None
        in_source = False
        parts = _split_top_level(paren_text, ",")
        for piece, off in parts:
            s = piece.strip()
            if not s:
                continue
            sl = s.lower()
            if sl in VALID_STATUSES:
                status = sl  # type: ignore[assignment]
                in_source = False
            elif sl.startswith("status:"):
                sv = s.split(":", 1)[1].strip().lower()
                if sv not in VALID_STATUSES:
                    raise self.err("E_PARSE_INVALID_STATUS", f"Unknown status '{sv}'", ln)
                status = sv  # type: ignore[assignment]
                in_source = False
            elif sl.startswith("source:"):
                source = _strip_quotes(s.split(":", 1)[1].strip())
                in_source = True
            elif sl.startswith("conf:") or sl.startswith("confidence:"):
                confidence = _parse_confidence_val(s.split(":", 1)[1].strip(), self.file, ln.line_no, ln.col + off)
                in_source = False
            elif re.match(r"^\d+(\.\d+)?%?$", s):
                if in_source and source is not None and not s.endswith("%") and float(s) > 1.0:
                    source = f"{source}, {s}"
                else:
                    confidence = _parse_confidence_val(s, self.file, ln.line_no, ln.col + off)
                    in_source = False
            elif in_source and source is not None:
                source = f"{source}, {_strip_quotes(s)}"
            else:
                raise self.err(
                    "E_PARSE_UNKNOWN_META",
                    f"Unknown inline claim tag '{s}'",
                    ln,
                    hint="Use status (axiom, empirical, conceded, contested, assumption), confidence (0.85 or 85%), or source: ...",
                )
        return status, confidence, source

    def _parse_meta_bullets(self, min_indent: int = 0) -> tuple[ClaimMeta, Span | None]:
        statement: str | None = None
        negation: str | None = None
        status: StatusKind | None = None
        source: str | None = None
        confidence: float | None = None
        contrary: ClaimRef | None = None
        field_spans: list[tuple[str, Span]] = []
        end_span: Span | None = None

        while (ln := self.cur()) is not None:
            if ln.indent < min_indent:
                break
            bm = BULLET_RE.match(ln.text)
            if not bm:
                break
            item = bm.group(1).strip()
            # Stop if this is a top-level next claim/directive bullet (`- **NextClaim**: ...`)
            if ln.indent == 0 and (
                self._looks_like_top_claim_bullet(ln.text, False)
                or self._looks_like_top_directive_bullet(ln.text)
            ):
                # Only treat as next claim if it's NOT one of the known metadata keys!
                kcheck, _ = _split_bullet_key_val(item)
                if kcheck not in {"statement", "not", "negation", "status", "source", "confidence", "contrary"}:
                    break
            k_opt, val = _split_bullet_key_val(item)
            if k_opt is None:
                break
            key = k_opt
            allowed_keys = {"statement", "not", "negation", "status", "source", "confidence", "contrary"}
            if key not in allowed_keys:
                if min_indent > 0:
                    raise self.err(
                        "E_PARSE_UNKNOWN_META",
                        f"Unknown claim metadata field '{key}'",
                        ln,
                        hint="Allowed fields: statement, not, negation, status, source, confidence, contrary",
                    )
                break
            self.advance()
            sp = Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text))
            end_span = sp
            canon_key = "negation" if key == "not" else key
            if any(fk == canon_key for fk, _ in field_spans):
                raise self.err("E_PARSE_DUPLICATE_FIELD", f"Duplicate metadata field '{canon_key}'", ln)

            if canon_key == "statement":
                statement = _strip_quotes(val)
            elif canon_key == "negation":
                negation = _strip_quotes(val)
            elif canon_key == "status":
                st = val.lower()
                if st not in VALID_STATUSES:
                    raise self.err(
                        "E_PARSE_INVALID_STATUS",
                        f"Unknown status '{val}'",
                        ln,
                        hint=f"Valid statuses: {', '.join(sorted(VALID_STATUSES))}",
                    )
                status = st  # type: ignore[assignment]
            elif canon_key == "source":
                source = _strip_quotes(val)
            elif canon_key == "confidence":
                confidence = _parse_confidence_val(val, self.file, ln.line_no, ln.col)
            elif canon_key == "contrary":
                contrary = _parse_claim_ref_exact(val, self.file, ln.line_no, ln.col)

            field_spans.append((canon_key, sp))

        return (
            ClaimMeta(
                statement=statement,
                negation=negation,
                status=status,
                source=source,
                confidence=confidence,
                contrary=contrary,
                field_spans=tuple(field_spans),
            ),
            end_span,
        )

    def _parse_md_claim_bullet(self) -> ClaimDecl | PremiseDecl:
        """Parse `- **Name** *(empirical, 80%, source: ...)*: Statement` or `- Claim ...`."""
        ln = self.advance()
        bm = BULLET_RE.match(ln.text)
        assert bm is not None
        raw_item = bm.group(1).strip()
        item = raw_item

        is_explicit_premise = False
        forced_status: StatusKind | None = None
        # Handle `**Premise `Human(socrates)`**`, `**Premise Foo**`, `Premise Foo`, etc.
        if item.startswith("**"):
            end_b_pre = item.find("**", 2)
            if end_b_pre != -1:
                inner_b = item[2:end_b_pre].strip()
                m_inner = re.match(r"^(claim|premise|axiom|fact|assumption|contested)\s+(.*)$", inner_b, flags=re.IGNORECASE)
                if m_inner:
                    kw_used = m_inner.group(1).lower()
                    item = m_inner.group(2).strip() + item[end_b_pre + 2 :]
                    if kw_used == "premise":
                        is_explicit_premise = True
                    elif kw_used == "axiom":
                        forced_status = "axiom"
                    elif kw_used == "assumption":
                        forced_status = "assumption"
                    elif kw_used == "contested":
                        forced_status = "contested"
        if not is_explicit_premise and forced_status is None:
            m_kw = re.match(r"^(?:\*\*)?(claim|premise|axiom|fact|assumption|contested)(?:\*\*)?\s+(.*)$", item, flags=re.IGNORECASE)
            if m_kw:
                kw_used = m_kw.group(1).lower()
                item = m_kw.group(2).strip()
                if kw_used == "premise":
                    is_explicit_premise = True
                elif kw_used == "axiom":
                    forced_status = "axiom"
                elif kw_used == "assumption":
                    forced_status = "assumption"
                elif kw_used == "contested":
                    forced_status = "contested"

        # Extract head name: `**...**`, `` `...` ``, `[...]`, or up to `(` / `:`
        head_raw = ""
        rest = ""
        if item.startswith("**"):
            end_b = item.find("**", 2)
            if end_b == -1:
                raise self.err("E_PARSE_EXPECTED", "Unclosed '**' in claim name", ln)
            inner_claim = item[2:end_b].strip()
            rest = item[end_b + 2 :].strip()
            if inner_claim.endswith(":"):
                head_raw = _strip_md_inline(inner_claim[:-1])
                rest = f": {rest}" if rest else ":"
            else:
                head_raw = _strip_md_inline(inner_claim)
        elif item.startswith("`"):
            end_q = item.find("`", 1)
            if end_q == -1:
                raise self.err("E_PARSE_EXPECTED", "Unclosed '`' in claim name", ln)
            head_raw = item[1:end_q].strip()
            rest = item[end_q + 1 :].strip()
        elif item.startswith("["):
            end_br = _find_matching_bracket(item, 0)
            if end_br == -1:
                raise self.err("E_PARSE_UNCLOSED_BRACKET", "Unclosed '[' in claim name", ln)
            head_raw = item[1:end_br].strip()
            rest = item[end_br + 1 :].strip()
        else:
            # Up to first `(` (if parameter/inline meta) or `:`
            idx_c = item.find(":")
            idx_p = item.find("(")
            if idx_p != -1 and (idx_c == -1 or idx_p < idx_c):
                end_p = _find_matching_paren(item, idx_p)
                if end_p == -1:
                    raise self.err("E_PARSE_EXPECTED", "Unclosed '(' in claim", ln)
                # Check if `(x: Type)` / `(arg)` belongs to claim name or inline metadata!
                inner_p = item[idx_p + 1 : end_p].strip()
                after_p = item[end_p + 1 :].strip()
                if after_p.startswith("(") or ":" in inner_p and not inner_p.lower().startswith(("source:", "conf:", "confidence:", "status:")):
                    # Check if inner_p looks like metadata vs params!
                    first_tok = inner_p.split(",")[0].strip().lower()
                    if first_tok in VALID_STATUSES or first_tok.startswith(("source:", "conf:", "confidence:", "status:")):
                        head_raw = item[:idx_p].strip()
                        rest = item[idx_p:].strip()
                    else:
                        head_raw = item[: end_p + 1].strip()
                        rest = after_p
                elif after_p.startswith(":"):
                    first_tok = inner_p.split(",")[0].strip().lower()
                    if first_tok in VALID_STATUSES or first_tok.startswith(("source:", "conf:", "confidence:", "status:")):
                        head_raw = item[:idx_p].strip()
                        rest = item[idx_p:].strip()
                    else:
                        head_raw = item[: end_p + 1].strip()
                        rest = after_p
                else:
                    head_raw = item[: end_p + 1].strip()
                    rest = after_p
            elif idx_c != -1:
                head_raw = item[:idx_c].strip()
                rest = item[idx_c:].strip()
            else:
                head_raw = item.strip()
                rest = ""

        # Check optional inline metadata `*(...)*`, `_(...)_`, or `(...)` in `rest` (supports nested parens)
        inl_status: StatusKind | None = forced_status
        inl_conf: float | None = None
        inl_source: str | None = None
        if (rest.startswith("*(") or rest.startswith("_(") or rest.startswith("(")) and (
            not head_raw.endswith(")") or rest.startswith(("*", "_", "("))
        ):
            p_start = 1 if rest.startswith(("*(" , "_(")) else 0
            p_end = _find_matching_paren(rest, p_start)
            if p_end == -1:
                raise self.err("E_PARSE_EXPECTED", "Unclosed '(' in inline claim metadata", ln)
            inner_meta = rest[p_start + 1 : p_end].strip()
            after_meta = rest[p_end + 1 :].lstrip()
            if rest.startswith("*(") and after_meta.startswith("*"):
                after_meta = after_meta[1:].strip()
            elif rest.startswith("_(") and after_meta.startswith("_"):
                after_meta = after_meta[1:].strip()
            st, cf, sr = self._parse_inline_meta_paren(inner_meta, ln)
            if st is not None:
                inl_status = st
            if cf is not None:
                inl_conf = cf
            if sr is not None:
                inl_source = sr
            rest = after_meta.strip()

        has_colon_stmt = False
        inline_stmt: str | None = None
        if rest.startswith(":"):
            has_colon_stmt = True
            inline_stmt = _strip_quotes(rest[1:].strip())
        elif rest:
            raise self.err("E_PARSE_TRAILING", f"Unexpected text after claim header: '{rest}'", ln)

        sub_meta, meta_end = self._parse_meta_bullets(min_indent=ln.indent + 1)
        # Merge inline metadata with sub-bullet metadata (error on conflicting duplicates)
        if inl_status and sub_meta.status and inl_status != sub_meta.status:
            raise self.err("E_PARSE_DUPLICATE_FIELD", "Conflicting inline and bullet 'status'", ln)
        if inl_conf is not None and sub_meta.confidence is not None:
            raise self.err("E_PARSE_DUPLICATE_FIELD", "Duplicate inline and bullet 'confidence'", ln)
        if inl_source is not None and sub_meta.source is not None:
            raise self.err("E_PARSE_DUPLICATE_FIELD", "Duplicate inline and bullet 'source'", ln)
        if inline_stmt is not None and sub_meta.statement is not None:
            raise self.err("E_PARSE_DUPLICATE_FIELD", "Duplicate inline and bullet 'statement'", ln)

        merged_meta = ClaimMeta(
            statement=sub_meta.statement,
            negation=sub_meta.negation,
            status=sub_meta.status or inl_status,
            source=sub_meta.source or inl_source,
            confidence=sub_meta.confidence if sub_meta.confidence is not None else inl_conf,
            contrary=sub_meta.contrary,
            field_spans=sub_meta.field_spans,
        )
        stmt = inline_stmt if inline_stmt is not None else merged_meta.statement
        end_sp = meta_end or Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text))
        full_sp = Span(self.file, ln.line_no, ln.col, end_sp.end_line, end_sp.end_col)

        return self._build_claim_or_premise(head_raw, has_colon_stmt, stmt, merged_meta, is_explicit_premise, full_sp, ln)

    def _parse_bracket_claim_or_premise(self) -> ClaimDecl | PremiseDecl:
        ln = self.advance()
        txt = ln.text
        is_explicit_premise = False
        if txt.lower().startswith("premise "):
            is_explicit_premise = True
            txt = txt[len("premise ") :].lstrip()

        if not txt.startswith("["):
            raise self.err("E_PARSE_EXPECTED", "Expected '[' after 'Premise'", ln)
        close_idx = _find_matching_bracket(txt, 0)
        if close_idx == -1:
            raise self.err("E_PARSE_UNCLOSED_BRACKET", "Unclosed '[' in claim declaration", ln)

        inner = txt[1:close_idx].strip()
        after = txt[close_idx + 1 :].strip()
        has_colon_stmt = False
        inline_stmt: str | None = None
        if after.startswith(":"):
            has_colon_stmt = True
            inline_stmt = _strip_quotes(after[1:].strip())
        elif after:
            raise self.err("E_PARSE_TRAILING", f"Expected ':' or end of line after ']', got '{after}'", ln)

        meta, meta_end = self._parse_meta_bullets(min_indent=0)
        if inline_stmt is not None and meta.statement is not None:
            raise self.err("E_PARSE_DUPLICATE_FIELD", "Claim specifies both inline statement and '- statement:' bullet", ln)
        stmt = inline_stmt if inline_stmt is not None else meta.statement
        end_sp = meta_end or Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text))
        full_sp = Span(self.file, ln.line_no, ln.col, end_sp.end_line, end_sp.end_col)

        return self._build_claim_or_premise(inner, has_colon_stmt, stmt, meta, is_explicit_premise, full_sp, ln)

    def _build_claim_or_premise(
        self,
        inner: str,
        has_colon_stmt: bool,
        stmt: str | None,
        meta: ClaimMeta,
        is_explicit_premise: bool,
        full_sp: Span,
        ln: SourceLine,
    ) -> ClaimDecl | PremiseDecl:
        paren_idx = inner.find("(")
        if paren_idx != -1 and inner.endswith(")"):
            cname = inner[:paren_idx].strip()
            pcontent = inner[paren_idx + 1 : -1].strip()
            if ":" in pcontent and not is_explicit_premise:
                params = _parse_params_str(pcontent, self.file, ln.line_no, ln.col + paren_idx + 1)
                return ClaimDecl(name=cname, params=params, statement=stmt, meta=meta, span=full_sp)
            if has_colon_stmt and not is_explicit_premise:
                raise self.err(
                    "E_PARSE_PREMISE_STATEMENT",
                    "Ground instance 'Claim(arg)' is a premise; declare the parameterized statement on 'Claim(x: Type): ...' instead",
                    ln,
                )
            cref = _parse_claim_ref_exact(inner, self.file, ln.line_no, ln.col)
            return PremiseDecl(claim=cref, meta=meta, span=full_sp)

        if is_explicit_premise:
            cref = _parse_claim_ref_exact(inner, self.file, ln.line_no, ln.col)
            return PremiseDecl(claim=cref, meta=meta, span=full_sp)

        if has_colon_stmt:
            if not stmt:
                raise self.err("E_PARSE_EMPTY_STATEMENT", f"Claim '{inner}' has empty statement after ':'", ln)
            return ClaimDecl(name=inner, params=(), statement=stmt, meta=meta, span=full_sp, implicit_statement=False)

        return ClaimDecl(
            name=inner,
            params=(),
            statement=stmt if stmt is not None else inner,
            meta=meta,
            span=full_sp,
            implicit_statement=(stmt is None),
        )

    def _parse_rule_section(self, header_rest: str, hlevel: int, ln: SourceLine) -> RuleDecl:
        self.advance()
        rest = header_rest.strip()
        kind: RuleKind = "defeasible"
        premises: list[ClaimRef] = []
        conclusion: ClaimRef | None = None

        # Support inline arrow syntax: `BirdsFly(x: Entity): Bird(x) ~> CanFly(x)` or `R: A => B`
        arrow_info = _find_top_level_arrow(rest)
        if arrow_info is not None:
            a_idx, arrow = arrow_info
            left_s = rest[:a_idx].strip()
            right_s = rest[a_idx + 2 :].strip()
            if arrow == "=>":
                kind = "strict"
            else:
                kind = "defeasible"
            if ":" in left_s:
                hdr_part, prem_part = left_s.split(":", 1)
                rest = hdr_part.strip()
                if prem_part.strip():
                    premises.extend(_parse_claim_ref_list(prem_part.strip(), self.file, ln.line_no, ln.col))
            else:
                rest = left_s
            # Right side may end with `[strict]` / `[defeasible]` or be the conclusion
            m_rtag = re.search(r"(\[|\()\s*(strict|defeasible)\s*(\]|\))\s*$", right_s, flags=re.IGNORECASE)
            if m_rtag:
                kind = m_rtag.group(2).lower()  # type: ignore[assignment]
                right_s = right_s[: m_rtag.start()].strip()
            conclusion = _parse_claim_ref_exact(right_s, self.file, ln.line_no, ln.col)

        m_tag = re.search(r"(\[|\()\s*(strict|defeasible)\s*(\]|\))\s*$", rest, flags=re.IGNORECASE)
        if m_tag:
            kind = m_tag.group(2).lower()  # type: ignore[assignment]
            rest = rest[: m_tag.start()].strip()

        rest = _strip_md_inline(rest)
        params: tuple[Param, ...] = ()
        if "(" in rest and rest.endswith(")"):
            pidx = rest.find("(")
            rname = _strip_md_inline(rest[:pidx])
            params = _parse_params_str(rest[pidx + 1 : -1], self.file, ln.line_no, ln.col)
        else:
            rname = rest
        if not rname:
            raise self.err("E_PARSE_EXPECTED", "Expected rule name after 'Rule:'", ln)

        statement: str | None = None
        unless_list: list[ClaimRef] = []
        confidence: float | None = None
        end_sp = Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text))

        while (cur := self.cur()) is not None:
            if HEADING_RE.match(cur.text) or cur.text.startswith(">") or cur.text.startswith("["):
                break
            if cur.after_blank and not BULLET_RE.match(cur.text):
                break
            bm = BULLET_RE.match(cur.text)
            if not bm:
                if cur.indent == 0 and not cur.after_blank:
                    raise self.err("E_PARSE_STMT", f"Expected '- field:' inside Rule '{rname}'", cur)
                break
            item = bm.group(1).strip()
            k_opt, v = _split_bullet_key_val(item)
            if k_opt is None:
                raise self.err("E_PARSE_EXPECTED", f"Expected ':' in rule field '{item}'", cur)
            k = k_opt
            self.advance()
            end_sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))

            if k in ("kind", "strength"):
                kl = v.lower()
                if kl not in ("strict", "defeasible"):
                    raise self.err("E_PARSE_RULE_KIND", f"Expected 'strict' or 'defeasible', got '{v}'", cur)
                kind = kl  # type: ignore[assignment]
            elif k in ("if", "premises"):
                if v:
                    premises.extend(_parse_claim_ref_list(v, self.file, cur.line_no, cur.col))
                premises.extend(self._parse_indented_claim_list(cur.indent))
            elif k in ("then", "conclusion"):
                conclusion = _parse_claim_ref_exact(v, self.file, cur.line_no, cur.col)
            elif k in ("summary", "statement"):
                statement = _strip_quotes(v)
            elif k == "unless":
                if v:
                    unless_list.extend(_parse_claim_ref_list(v, self.file, cur.line_no, cur.col))
                unless_list.extend(self._parse_indented_claim_list(cur.indent))
            elif k == "confidence":
                confidence = _parse_confidence_val(v, self.file, cur.line_no, cur.col)
            else:
                raise self.err(
                    "E_PARSE_UNKNOWN_META",
                    f"Unknown rule field '{k}'",
                    cur,
                    hint="Allowed fields: strength/kind, if/premises, then/conclusion, summary/statement, unless, confidence",
                )

        if conclusion is None:
            raise self.err("E_PARSE_MISSING_CONCLUSION", f"Rule '{rname}' is missing '- then:' / '- conclusion:'", ln)
        if kind == "strict" and unless_list:
            raise self.err("E_PARSE_STRICT_UNLESS", f"Strict rule '{rname}' cannot have 'unless' exceptions", ln)

        return RuleDecl(
            name=rname,
            kind=kind,
            params=params,
            premises=tuple(premises),
            conclusion=conclusion,
            statement=statement,
            unless=tuple(unless_list),
            confidence=confidence,
            span=Span(self.file, ln.line_no, ln.col, end_sp.end_line, end_sp.end_col),
        )

    def _parse_indented_claim_list(self, parent_indent: int) -> list[ClaimRef]:
        out: list[ClaimRef] = []
        while (cur := self.cur()) is not None and cur.indent > parent_indent:
            bm = BULLET_RE.match(cur.text)
            if not bm:
                break
            self.advance()
            out.append(_parse_claim_ref_exact(bm.group(1).strip(), self.file, cur.line_no, cur.col))
        return out

    def _parse_scheme_section(self, header_rest: str, hlevel: int, ln: SourceLine) -> SchemeDecl:
        self.advance()
        rest = header_rest.strip()
        kind: RuleKind = "defeasible"
        conclusion: ClaimRef | None = None

        m_tag = re.search(r"(\[|\()\s*(strict|defeasible)\s*(\]|\))\s*$", rest, flags=re.IGNORECASE)
        if m_tag:
            kind = m_tag.group(2).lower()  # type: ignore[assignment]
            rest = rest[: m_tag.start()].strip()

        arrow_info = _find_top_level_arrow(rest)
        if arrow_info is not None:
            a_idx, arrow = arrow_info
            if arrow == "=>":
                kind = "strict"
            conclusion = _parse_claim_ref_exact(rest[a_idx + 2 :].strip(), self.file, ln.line_no, ln.col)
            rest = rest[:a_idx].strip()

        rest = _strip_md_inline(rest)
        params: tuple[Param, ...] = ()
        if "(" in rest and rest.endswith(")"):
            pidx = rest.find("(")
            sname = _strip_md_inline(rest[:pidx])
            params = _parse_params_str(rest[pidx + 1 : -1], self.file, ln.line_no, ln.col)
        else:
            sname = rest
        if not sname:
            raise self.err("E_PARSE_EXPECTED", "Expected scheme name after 'Scheme:'", ln)

        premises: list[ClaimRef] = []
        statement: str | None = None
        confidence: float | None = None
        cqs: list[CriticalQuestion] = []
        end_sp = Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text))

        while (cur := self.cur()) is not None:
            if HEADING_RE.match(cur.text) or cur.text.startswith(">") or cur.text.startswith("["):
                break
            if cur.after_blank and not BULLET_RE.match(cur.text):
                break
            bm = BULLET_RE.match(cur.text)
            if not bm:
                break
            item = bm.group(1).strip()
            k_opt, v = _split_bullet_key_val(item)
            if k_opt is None:
                raise self.err("E_PARSE_EXPECTED", f"Expected ':' in scheme field '{item}'", cur)
            k = k_opt
            self.advance()
            end_sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))

            if k in ("kind", "strength"):
                kl = v.lower()
                if kl not in ("strict", "defeasible"):
                    raise self.err("E_PARSE_SCHEME_KIND", f"Expected 'strict' or 'defeasible', got '{v}'", cur)
                kind = kl  # type: ignore[assignment]
            elif k in ("premises", "if"):
                if v:
                    premises.extend(_parse_claim_ref_list(v, self.file, cur.line_no, cur.col))
                premises.extend(self._parse_indented_claim_list(cur.indent))
            elif k in ("conclusion", "then"):
                conclusion = _parse_claim_ref_exact(v, self.file, cur.line_no, cur.col)
            elif k in ("summary", "statement"):
                statement = _strip_quotes(v)
            elif k == "confidence":
                confidence = _parse_confidence_val(v, self.file, cur.line_no, cur.col)
            elif k in ("critical questions", "critical_questions"):
                while (sub := self.cur()) is not None and sub.indent > cur.indent:
                    sbm = BULLET_RE.match(sub.text)
                    if not sbm:
                        break
                    self.advance()
                    cq_line = sbm.group(1).strip()
                    cq_sp = Span(self.file, sub.line_no, sub.col, sub.line_no, sub.col + len(sub.text))
                    end_sp = cq_sp
                    # Support BOTH:
                    # 1. `**CQName** (Trigger): Question?` or `**CQName** (`Trigger`): Question?` (handles nested parens!)
                    # 2. `CQName: Trigger — Question?`
                    m_md_cq = re.match(r"^\*\*([^*]+)\*\*\s*\(", cq_line)
                    if m_md_cq:
                        p_start = cq_line.find("(", m_md_cq.end() - 1)
                        p_end = _find_matching_paren(cq_line, p_start)
                        if p_end != -1 and cq_line[p_end + 1 :].lstrip().startswith(":"):
                            cq_name = m_md_cq.group(1).strip()
                            trig_raw = cq_line[p_start + 1 : p_end].strip()
                            q_raw = cq_line[p_end + 1 :].lstrip()[1:].strip()
                            trig_ref = _parse_claim_ref_exact(trig_raw, self.file, sub.line_no, sub.col)
                            qtext: str | None = _strip_quotes(q_raw) or None
                            cqs.append(CriticalQuestion(cq_name, trig_ref, qtext, cq_sp))
                            continue

                    if ":" not in cq_line:
                        raise self.err(
                            "E_PARSE_EXPECTED",
                            "Expected '- **CQName** (TriggerClaim): question' or '- CQName: TriggerClaim — question'",
                            sub,
                        )
                    cq_name, cq_rest = cq_line.split(":", 1)
                    cq_name = _strip_md_inline(cq_name)
                    cq_rest_s = cq_rest.strip()
                    qtext = None
                    trig_str = cq_rest_s
                    for sep in (" — ", " -- "):
                        if sep in cq_rest_s:
                            trig_str, q_raw = cq_rest_s.split(sep, 1)
                            qtext = _strip_quotes(q_raw.strip())
                            break
                    if qtext is None:
                        mq = re.match(r'^(.*?)\s+"([^"]*)"\s*$', cq_rest_s)
                        if mq:
                            trig_str = mq.group(1).strip()
                            qtext = mq.group(2)
                    trig_ref = _parse_claim_ref_exact(trig_str.strip(), self.file, sub.line_no, sub.col)
                    cqs.append(CriticalQuestion(cq_name, trig_ref, qtext, cq_sp))
            else:
                raise self.err("E_PARSE_UNKNOWN_META", f"Unknown scheme field '{k}'", cur)

        if conclusion is None:
            raise self.err("E_PARSE_MISSING_CONCLUSION", f"Scheme '{sname}' is missing '- conclusion:' or '-> Conclusion'", ln)

        return SchemeDecl(
            name=sname,
            kind=kind,
            params=params,
            premises=tuple(premises),
            conclusion=conclusion,
            statement=statement,
            confidence=confidence,
            critical_questions=tuple(cqs),
            span=Span(self.file, ln.line_no, ln.col, end_sp.end_line, end_sp.end_col),
        )

    def _parse_arg_section(self, kw_l: str, header_rest: str, hlevel: int, ln: SourceLine) -> ArgDecl:
        self.advance()
        role = {"argument": "arg", "arg": "arg", "rebuttal": "rebut", "rebut": "rebut", "undercutter": "undercut", "undercut": "undercut"}[kw_l]
        rest = header_rest.strip()
        target_ref: str | None = None
        target_step: str | None = None
        conclusion: ClaimRef | None = None
        strength: RuleKind = "defeasible"

        # Extract optional `(against <Target>)` anywhere in header (before or after `-> Conclusion`)
        m_against = re.search(r"\(\s*against\s+(.+?)\s*\)", rest, flags=re.IGNORECASE)
        if m_against:
            target_ref = _parse_arg_or_claim_target(m_against.group(1))
            rest = (rest[: m_against.start()] + " " + rest[m_against.end() :]).strip()

        # Extract optional `-> Conclusion` (defeasible) or `=> Conclusion` (strict) in heading!
        arrow_info = _find_top_level_arrow(rest)
        if arrow_info is not None:
            a_idx, arrow = arrow_info
            if arrow == "=>":
                strength = "strict"
            conc_str = rest[a_idx + 2 :].strip()
            rest = rest[:a_idx].strip()
            if conc_str:
                conclusion = _parse_claim_ref_exact(conc_str, self.file, ln.line_no, ln.col)

        name = _parse_arg_or_claim_target(rest)
        if not name:
            raise self.err("E_PARSE_EXPECTED", "Expected argument name in heading", ln)

        unless_list: list[ClaimRef] = []
        confidence: float | None = None
        statement: str | None = None
        steps: list[ArgStmt] = []
        inline_just: Justification | None = None
        direct_reasons: list[str | ClaimRef] = []
        reason_claim_for_undercut: ClaimRef | None = None
        has_structured_steps = False
        by_just: Justification | None = None
        end_sp = Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text))

        while (cur := self.cur()) is not None:
            if HEADING_RE.match(cur.text) or cur.text.startswith(">") or cur.text.startswith("[") or cur.text.lower().startswith("premise "):
                break
            if self._looks_like_top_directive_bullet(cur.text):
                break
            if cur.indent == 0 and self._looks_like_top_claim_bullet(cur.text, False):
                # Avoid confusing `- **Therefore:**` / `- **Because:**` with a top-level claim!
                bm_peek = BULLET_RE.match(cur.text)
                if bm_peek:
                    pk, _ = _split_bullet_key_val(bm_peek.group(1).strip())
                    if pk not in ARG_FIELD_KEYS:
                        break
            bm = BULLET_RE.match(cur.text)
            if not bm:
                # In Literate Markdown, a blank line followed by plain prose terminates the Argument block!
                if cur.after_blank:
                    break
                raise self.err("E_PARSE_STMT", f"Expected '- ...' bullet inside {role} '{name}'", cur)

            item = bm.group(1).strip()

            # Check `TODO:` or `[TODO: ...]`
            if item.lower().startswith("[todo:") and item.endswith("]"):
                self.advance()
                desc = item[6:-1].strip()
                sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))
                end_sp = sp
                steps.append(HoleStmt(desc, sp))
                has_structured_steps = True
                continue
            if item.lower().startswith("todo:"):
                self.advance()
                desc = _strip_quotes(item.split(":", 1)[1].strip())
                sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))
                end_sp = sp
                steps.append(HoleStmt(desc, sp))
                has_structured_steps = True
                continue

            k_opt, v = _split_bullet_key_val(item)
            if k_opt is None:
                # Could be `- cases:`, `- assume ...`, `- step ...`, or direct reason bullet `- NoCommute`!
                stmt_parsed, reason_ref, is_struct, sp = self._parse_step_bullet(cur, item)
                end_sp = sp
                has_structured_steps = has_structured_steps or is_struct
                if stmt_parsed is not None:
                    steps.append(stmt_parsed)
                if reason_ref is not None:
                    direct_reasons.append(reason_ref)
                continue

            k = k_opt
            if k in ("therefore", "conclusion", "claims"):
                self.advance()
                conclusion = _parse_claim_ref_exact(v, self.file, cur.line_no, cur.col)
                end_sp = conclusion.span
            elif k == "against":
                self.advance()
                target_ref = _parse_arg_or_claim_target(v)
                end_sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))
            elif k in ("strength", "kind"):
                self.advance()
                vl = v.lower()
                if vl not in ("strict", "defeasible"):
                    raise self.err("E_PARSE_INVALID_STRENGTH", f"Expected 'strict' or 'defeasible', got '{v}'", cur)
                strength = vl  # type: ignore[assignment]
                end_sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))
            elif k == "unless":
                self.advance()
                if v:
                    unless_list.extend(_parse_claim_ref_list(v, self.file, cur.line_no, cur.col))
                unless_list.extend(self._parse_indented_claim_list(cur.indent))
                end_sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))
            elif k == "confidence":
                self.advance()
                confidence = _parse_confidence_val(v, self.file, cur.line_no, cur.col)
                end_sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))
            elif k in ("summary", "statement"):
                self.advance()
                statement = _strip_quotes(v)
                end_sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))
            elif k == "hole":
                self.advance()
                sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))
                end_sp = sp
                steps.append(HoleStmt(_strip_quotes(v), sp))
                has_structured_steps = True
            elif k == "reason":
                self.advance()
                rc = _parse_claim_ref_exact(v, self.file, cur.line_no, cur.col)
                reason_claim_for_undercut = rc
                direct_reasons.append(rc)
                end_sp = rc.span
            elif k == "by":
                self.advance()
                extra_from: str | None = None
                while (sub := self.cur()) is not None and sub.indent > cur.indent:
                    sbm = BULLET_RE.match(sub.text)
                    if sbm:
                        sk, sv = _split_bullet_key_val(sbm.group(1).strip())
                        if sk == "from":
                            self.advance()
                            extra_from = sv
                            continue
                    break
                by_just = self._parse_by_justification(v, extra_from, cur)
                end_sp = by_just.span
            elif k == "cases":
                cstmt = self._parse_cases_stmt()
                steps.append(cstmt)
                has_structured_steps = True
                end_sp = cstmt.span
            elif k == "because":
                self.advance()
                if v:
                    for piece, off in _split_top_level(v, ","):
                        sp_txt = piece.strip()
                        if not sp_txt:
                            continue
                        if sp_txt.lower().startswith("[todo:") and sp_txt.endswith("]"):
                            sp = Span(self.file, cur.line_no, cur.col + off, cur.line_no, cur.col + off + len(sp_txt))
                            steps.append(HoleStmt(sp_txt[6:-1].strip(), sp))
                            has_structured_steps = True
                        elif sp_txt.lower().startswith("todo:"):
                            sp = Span(self.file, cur.line_no, cur.col + off, cur.line_no, cur.col + off + len(sp_txt))
                            steps.append(HoleStmt(_strip_quotes(sp_txt.split(":", 1)[1].strip()), sp))
                            has_structured_steps = True
                        else:
                            direct_reasons.append(self._parse_reason_ref(sp_txt, cur.line_no, cur.col + off))
                    end_sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))
                child_stmts, child_reasons, child_has_struct, child_end = self._parse_because_children(cur.indent)
                steps.extend(child_stmts)
                direct_reasons.extend(child_reasons)
                has_structured_steps = has_structured_steps or child_has_struct
                if child_end is not None:
                    end_sp = child_end
            else:
                # Could be an `alias: ClaimRef` or `assume ...` / `step ...` or invalid key!
                stmt_parsed, reason_ref, is_struct, sp = self._parse_step_bullet(cur, item)
                if stmt_parsed is not None or reason_ref is not None:
                    end_sp = sp
                    has_structured_steps = has_structured_steps or is_struct
                    if stmt_parsed is not None:
                        steps.append(stmt_parsed)
                    if reason_ref is not None:
                        direct_reasons.append(reason_ref)
                else:
                    raise self.err(
                        "E_PARSE_STMT",
                        f"Unknown bullet field '{k}' in argument '{name}'",
                        cur,
                        hint="Allowed fields: therefore, against, strength, because, by, from, cases, hole, todo, reason, unless, confidence, summary",
                    )

        if role == "undercut" and not target_ref:
            raise self.err("E_PARSE_EXPECTED", f"Undercutter '{name}' must specify '(against <Target>)' or '- against: <Target>'", ln)
        if strength == "strict" and unless_list:
            raise self.err("E_PARSE_STRICT_UNLESS", f"Strict argument '{name}' cannot have 'unless' exceptions", ln)

        full_sp = Span(self.file, ln.line_no, ln.col, end_sp.end_line, end_sp.end_col)

        if role == "undercut" and conclusion is None:
            if reason_claim_for_undercut is not None:
                conclusion = reason_claim_for_undercut
            elif len(direct_reasons) == 1:
                dr0 = direct_reasons[0]
                conclusion = dr0 if isinstance(dr0, ClaimRef) else ClaimRef(dr0, (), False, full_sp)

        if by_just is not None and not steps and not direct_reasons:
            inline_just = by_just
        elif by_just is not None:
            prefix_stmts: list[ArgStmt] = []
            for dr in direct_reasons:
                if isinstance(dr, str):
                    prefix_stmts.append(UseStmt(alias=None, target_name=dr, claim_ref=None, span=full_sp))
                else:
                    prefix_stmts.append(UseStmt(alias=None, target_name=None, claim_ref=dr, span=dr.span))
            steps = prefix_stmts + steps + [ConcludeStmt(ref=None, justification=by_just, span=by_just.span)]
        elif direct_reasons and not has_structured_steps:
            inline_just = JustDirect(
                kind=strength,
                from_refs=tuple(direct_reasons),
                unless=tuple(unless_list),
                confidence=confidence,
                span=full_sp,
            )
        elif direct_reasons and has_structured_steps:
            prefix_stmts = []
            for dr in direct_reasons:
                if isinstance(dr, str):
                    prefix_stmts.append(UseStmt(alias=None, target_name=dr, claim_ref=None, span=full_sp))
                else:
                    prefix_stmts.append(UseStmt(alias=None, target_name=None, claim_ref=dr, span=dr.span))
            steps = prefix_stmts + steps

        return ArgDecl(
            name=name,
            role=role,  # type: ignore[arg-type]
            target_ref=target_ref,
            target_step=target_step,
            conclusion=conclusion,
            steps=tuple(steps),
            inline_just=inline_just,
            statement=statement,
            span=full_sp,
            strength=strength,
            unless=tuple(unless_list),
            confidence=confidence,
        )

    def _parse_reason_ref(self, text: str, line: int, col: int) -> str | ClaimRef:
        s = _strip_md_inline(text)
        if s.startswith("!") or s.lower().startswith("not ") or s.startswith("[") or "(" in s:
            return _parse_claim_ref_exact(s, self.file, line, col)
        return s

    def _parse_by_justification(self, text: str, extra_from: str | None, ln: SourceLine) -> Justification:
        s = text.strip()
        sp = Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text))
        lower = s.lower()
        if lower.startswith("hole:") or lower.startswith("todo:"):
            return JustHole(_strip_quotes(s.split(":", 1)[1].strip()), sp)
        if lower == "assumption":
            return JustAssumption(sp)
        if lower.startswith("[todo:") and s.endswith("]"):
            return JustHole(s[6:-1].strip(), sp)

        kind_hint = "any"
        if lower.startswith("rule "):
            kind_hint = "rule"
            s = s[5:].strip()
        elif lower.startswith("scheme "):
            kind_hint = "scheme"
            s = s[7:].strip()

        from_part = extra_from
        from_idx = _find_top_level_keyword(s, "from")
        if from_idx != -1:
            head_part = s[:from_idx].strip()
            from_txt = s[from_idx + 4 :].strip()
            from_part = f"{from_part}, {from_txt}" if from_part is not None else from_txt
            s = head_part

        s = _strip_md_inline(s)
        args: tuple[TermExpr, ...] = ()
        rname = s
        if "(" in s and s.endswith(")"):
            pidx = s.find("(")
            rname = _strip_md_inline(s[:pidx])
            args_str = s[pidx + 1 : -1].strip()
            if args_str:
                ip = InlineParser(f"({args_str})", self.file, ln.line_no, ln.col)
                args, _ = ip._parse_arg_tuple()

        from_refs: list[str | ClaimRef] = []
        if from_part:
            fp = from_part.strip()
            if fp.startswith("[") and _find_matching_bracket(fp, 0) == len(fp) - 1 and "," in fp:
                inner_fp = fp[1:-1]
                for piece, off in _split_top_level(inner_fp, ","):
                    ps = piece.strip()
                    if ps:
                        from_refs.append(self._parse_reason_ref(ps, ln.line_no, ln.col + off))
            else:
                for piece, off in _split_top_level(fp, ","):
                    ps = piece.strip()
                    if ps:
                        from_refs.append(self._parse_reason_ref(ps, ln.line_no, ln.col + off))

        return JustRule(
            kind_hint=kind_hint,  # type: ignore[arg-type]
            name=rname,
            args=args,
            from_refs=tuple(from_refs),
            span=sp,
        )

    def _parse_because_children(
        self, parent_indent: int
    ) -> tuple[list[ArgStmt], list[str | ClaimRef], bool, Span | None]:
        stmts: list[ArgStmt] = []
        reasons: list[str | ClaimRef] = []
        has_struct = False
        end_sp: Span | None = None

        while (cur := self.cur()) is not None and cur.indent > parent_indent:
            bm = BULLET_RE.match(cur.text)
            if not bm:
                break
            stmt, reason_ref, is_struct, sp = self._parse_step_bullet(cur, bm.group(1).strip())
            end_sp = sp
            has_struct = has_struct or is_struct
            if stmt is not None:
                stmts.append(stmt)
            if reason_ref is not None:
                reasons.append(reason_ref)

        return stmts, reasons, has_struct, end_sp

    def _parse_step_bullet(
        self, cur: SourceLine, item: str
    ) -> tuple[ArgStmt | None, str | ClaimRef | None, bool, Span]:
        sp = Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))
        lower = item.lower()

        if lower.startswith("[todo:") and item.endswith("]"):
            self.advance()
            return HoleStmt(item[6:-1].strip(), sp), None, True, sp

        if lower.startswith("todo:") or lower.startswith("hole:"):
            self.advance()
            return HoleStmt(_strip_quotes(item.split(":", 1)[1].strip()), sp), None, True, sp

        if lower.startswith("cases:"):
            cstmt = self._parse_cases_stmt()
            return cstmt, None, True, cstmt.span

        if lower.startswith("assume ") or lower.startswith("by_contradiction "):
            bstmt = self._parse_by_contradiction_stmt()
            return bstmt, None, True, bstmt.span

        k_opt, v_opt = _split_bullet_key_val(item)
        if k_opt in ("contradiction", "contradict"):
            self.advance()
            parts = [_strip_md_inline(p) for p in v_opt.split(",") if p.strip()]
            if len(parts) != 2:
                raise self.err("E_PARSE_EXPECTED", "Expected 'contradiction: step1, step2'", cur)
            return ContradictStmt(parts[0], parts[1], sp), None, True, sp

        if lower.startswith("conclude ") or k_opt == "conclude":
            self.advance()
            rhs = v_opt if k_opt == "conclude" else item[len("conclude") :].lstrip(" :").strip()
            if rhs.lower().startswith("by "):
                j = self._parse_by_justification(rhs[3:].strip(), None, cur)
                return ConcludeStmt(None, j, sp), None, True, sp
            return ConcludeStmt(_strip_md_inline(rhs), None, sp), None, True, sp

        if k_opt == "by":
            self.advance()
            extra_from: str | None = None
            while (sub := self.cur()) is not None and sub.indent > cur.indent:
                sbm = BULLET_RE.match(sub.text)
                if sbm:
                    sk, sv = _split_bullet_key_val(sbm.group(1).strip())
                    if sk == "from":
                        self.advance()
                        extra_from = sv
                        continue
                break
            j = self._parse_by_justification(v_opt, extra_from, cur)
            return ConcludeStmt(None, j, sp), None, True, sp

        if lower.startswith("step ") or lower.startswith("derive ") or lower.startswith("have "):
            self.advance()
            body = item.split(None, 1)[1].strip()
            if ":" not in body:
                raise self.err("E_PARSE_EXPECTED", "Expected 'step <name>: <Claim> [by ...]'", cur)
            sname, rest = body.split(":", 1)
            sname = _strip_md_inline(sname)
            rest_s = rest.strip()
            by_idx = _find_top_level_keyword(rest_s, "by")
            if by_idx != -1:
                cpart = rest_s[:by_idx].strip()
                bpart = rest_s[by_idx + 2 :].strip()
                hclaim = _parse_claim_ref_exact(cpart, self.file, cur.line_no, cur.col)
                just = self._parse_by_justification(bpart, None, cur)
                return HaveStmt(sname, hclaim, just, (), sp), None, True, sp

            hclaim = _parse_claim_ref_exact(rest_s, self.file, cur.line_no, cur.col)
            sub_stmts, sub_reasons, _, child_end = self._parse_because_children(cur.indent)
            if len(sub_stmts) == 1 and isinstance(sub_stmts[0], ConcludeStmt) and sub_stmts[0].justification is not None:
                return HaveStmt(sname, hclaim, sub_stmts[0].justification, (), sp), None, True, child_end or sp
            if sub_reasons and not sub_stmts:
                just_d = JustDirect("defeasible", tuple(sub_reasons), (), None, child_end or sp)
                return HaveStmt(sname, hclaim, just_d, (), sp), None, True, child_end or sp
            if sub_stmts:
                return HaveStmt(sname, hclaim, None, tuple(sub_stmts), sp), None, True, child_end or sp
            raise self.err("E_PARSE_EXPECTED", f"Step '{sname}' requires 'by ...' or indented sub-steps", cur)

        if lower.startswith("use "):
            self.advance()
            body = item[4:].strip()
            if ":" in body and not body.startswith("["):
                alias, tgt = body.split(":", 1)
                ref = self._parse_reason_ref(tgt.strip(), cur.line_no, cur.col)
                if isinstance(ref, str):
                    return UseStmt(_strip_md_inline(alias), ref, None, sp), None, True, sp
                return UseStmt(_strip_md_inline(alias), None, ref, sp), None, True, sp
            ref = self._parse_reason_ref(body, cur.line_no, cur.col)
            if isinstance(ref, str):
                return UseStmt(None, ref, None, sp), None, True, sp
            return UseStmt(None, None, ref, sp), None, True, sp

        if ":" in item and not item.startswith("[") and not item.startswith("!") and not lower.startswith("not "):
            alias_part, rhs_part = item.split(":", 1)
            alias_clean = _strip_md_inline(alias_part)
            if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", alias_clean):
                if alias_clean.lower() in ARG_FIELD_KEYS:
                    # Let outer loop handle known field error if not handled
                    return None, None, False, sp
                self.advance()
                ref = self._parse_reason_ref(rhs_part.strip(), cur.line_no, cur.col)
                if isinstance(ref, str):
                    return UseStmt(alias_clean, ref, None, sp), None, True, sp
                return UseStmt(alias_clean, None, ref, sp), None, True, sp

        self.advance()
        ref = self._parse_reason_ref(item, cur.line_no, cur.col)
        return None, ref, False, sp

    def _parse_cases_stmt(self) -> CasesStmt:
        ln = self.advance()
        bm = BULLET_RE.match(ln.text)
        assert bm is not None
        item = bm.group(1).strip()
        rhs = item.split(":", 1)[1].strip()
        subj: ClaimRef | None = None
        multi: list[ClaimRef] = []
        exh: str | ClaimRef | None = None

        by_idx = _find_top_level_keyword(rhs, "by")
        if by_idx != -1 and "," in rhs[:by_idx]:
            left_part = rhs[:by_idx].strip()
            if left_part.startswith("[") and left_part.endswith("]"):
                left_part = left_part[1:-1]
            multi = _parse_claim_ref_list(left_part, self.file, ln.line_no, ln.col)
            exh_str = rhs[by_idx + 2 :].strip()
            exh = self._parse_reason_ref(exh_str, ln.line_no, ln.col)
        else:
            subj = _parse_claim_ref_exact(rhs, self.file, ln.line_no, ln.col)

        branches: list[CaseBranch] = []
        end_sp = Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text))

        while (cur := self.cur()) is not None and cur.indent > ln.indent:
            cbm = BULLET_RE.match(cur.text)
            if not cbm:
                break
            citem = cbm.group(1).strip()
            if not citem.lower().startswith("case "):
                raise self.err("E_PARSE_EXPECTED", "Expected '- case <name>: <Claim>' inside cases", cur)
            self.advance()
            body = citem[5:].strip()
            if ":" not in body:
                raise self.err("E_PARSE_EXPECTED", "Expected 'case <name>: <Claim>'", cur)
            bname, bcond = body.split(":", 1)
            bname = _strip_md_inline(bname)
            bcond_s = bcond.strip()
            inline_branch_stmt: list[ArgStmt] = []
            # Support one-line `case h1: Claim -> by Rule from h1`
            arrow_info = _find_top_level_arrow(bcond_s)
            if arrow_info is not None:
                a_idx, _ = arrow_info
                right_act = bcond_s[a_idx + 2 :].strip()
                bcond_s = bcond_s[:a_idx].strip()
                if right_act.lower().startswith("by "):
                    j = self._parse_by_justification(right_act[3:].strip(), None, cur)
                    inline_branch_stmt.append(ConcludeStmt(None, j, cur.col and Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))))
                elif right_act.lower().startswith("todo:"):
                    inline_branch_stmt.append(HoleStmt(right_act[5:].strip(), Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))))
                else:
                    inline_branch_stmt.append(ConcludeStmt(_strip_md_inline(right_act), None, Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))))

            cond_ref = _parse_claim_ref_exact(bcond_s, self.file, cur.line_no, cur.col)
            bstmts, breasons, _, bend = self._parse_because_children(cur.indent)
            if breasons and not bstmts:
                for dr in breasons:
                    if isinstance(dr, str):
                        bstmts.append(UseStmt(None, dr, None, Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))))
                    else:
                        bstmts.append(UseStmt(None, None, dr, dr.span))
            all_bstmts = inline_branch_stmt + bstmts
            br_end = bend or Span(self.file, cur.line_no, cur.col, cur.line_no, cur.col + len(cur.text))
            end_sp = br_end
            branches.append(
                CaseBranch(
                    binding=bname,
                    condition=cond_ref,
                    steps=tuple(all_bstmts),
                    span=Span(self.file, cur.line_no, cur.col, br_end.end_line, br_end.end_col),
                )
            )

        return CasesStmt(
            subject_claim=subj,
            multi_claims=tuple(multi),
            exhaustiveness=exh,
            branches=tuple(branches),
            span=Span(self.file, ln.line_no, ln.col, end_sp.end_line, end_sp.end_col),
        )

    def _parse_by_contradiction_stmt(self) -> ByContradictionStmt:
        ln = self.advance()
        bm = BULLET_RE.match(ln.text)
        assert bm is not None
        item = bm.group(1).strip()
        body = item.split(None, 1)[1].strip()
        if ":" not in body:
            raise self.err("E_PARSE_EXPECTED", "Expected 'assume <name>: <Claim>'", ln)
        bname, bclaim = body.split(":", 1)
        bname = _strip_md_inline(bname)
        assumed = _parse_claim_ref_exact(bclaim.strip(), self.file, ln.line_no, ln.col)
        steps, reasons, _, child_end = self._parse_because_children(ln.indent)
        prefix: list[ArgStmt] = []
        for dr in reasons:
            if isinstance(dr, str):
                prefix.append(UseStmt(None, dr, None, assumed.span))
            else:
                prefix.append(UseStmt(None, None, dr, dr.span))
        end_sp = child_end or Span(self.file, ln.line_no, ln.col, ln.line_no, ln.col + len(ln.text))
        return ByContradictionStmt(
            binding=bname,
            assumed=assumed,
            steps=tuple(prefix + steps),
            span=Span(self.file, ln.line_no, ln.col, end_sp.end_line, end_sp.end_col),
        )


def parse_source(source: str, file: str = "<stdin>") -> Program:
    """Parse a Literate Markdown Dialectic source string into a Program AST."""
    lines = _preprocess_lines(source, file=file)
    return MarkdownParser(lines, file=file).parse_program()
