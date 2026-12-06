from __future__ import annotations

import ast
import io
from pathlib import Path
import subprocess
import tokenize

ROOT = Path(__file__).resolve().parents[1]
CODE_EXTS = {".py", ".lua", ".sh", ".ts", ".tsx", ".js", ".cjs"}
BASELINE_PROD_LINES = 10232
MAX_PROD_LINES = BASELINE_PROD_LINES // 2
BASELINE_PKG_LINES = 5448
MAX_PKG_LINES = BASELINE_PKG_LINES // 2


def _tracked_code_files() -> list[str]:
    out = subprocess.check_output(["git", "-C", str(ROOT), "ls-files"], text=True)
    result = []
    for rel in out.splitlines():
        if not rel or not (ROOT / rel).is_file():
            continue
        if Path(rel).suffix in CODE_EXTS or rel == "scripts/xvfb-run":
            result.append(rel)
    return sorted(result)


def _scan_python_comments(text: str) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    reader = io.StringIO(text).readline
    for tok_type, tok_str, (lineno, _), _, _ in tokenize.generate_tokens(reader):
        if tok_type == tokenize.COMMENT:
            if lineno == 1 and tok_str.startswith("#!"):
                continue
            hits.append((lineno, tok_str.strip()[:60]))
    tree = ast.parse(text)
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.body and isinstance(node.body[0], ast.Expr):
                val = node.body[0].value
                if isinstance(val, ast.Constant) and isinstance(val.value, str):
                    hits.append((node.body[0].lineno, f"docstring: {val.value.strip().splitlines()[0][:45] if val.value.strip() else ''}"))
    return sorted(set(hits))


def _match_lua_long_open(text: str, pos: int) -> tuple[int, int] | None:
    n = len(text)
    if pos >= n or text[pos] != "[":
        return None
    j = pos + 1
    while j < n and text[j] == "=":
        j += 1
    if j < n and text[j] == "[":
        return j - pos - 1, j + 1
    return None


def _scan_lua_comments(text: str) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    i = 0
    n = len(text)
    while i < n:
        c = text[i]
        if c in ("'", '"'):
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                elif text[i] == c:
                    i += 1
                    break
                else:
                    i += 1
            continue
        long_str = _match_lua_long_open(text, i)
        if long_str is not None:
            eq_count, start = long_str
            close_pat = "]" + ("=" * eq_count) + "]"
            end = text.find(close_pat, start)
            i = n if end == -1 else end + len(close_pat)
            continue
        if text.startswith("--", i):
            lineno = text.count("\n", 0, i) + 1
            if i == 0 and text.startswith("#!"):
                pass
            long_cmt = _match_lua_long_open(text, i + 2)
            if long_cmt is not None:
                eq_count, start = long_cmt
                close_pat = "]" + ("=" * eq_count) + "]"
                end = text.find(close_pat, start)
                snippet = text[i : (n if end == -1 else end + len(close_pat))].splitlines()[0][:60]
                hits.append((lineno, snippet))
                i = n if end == -1 else end + len(close_pat)
            else:
                end = text.find("\n", i)
                snippet = text[i : (n if end == -1 else end)].strip()[:60]
                hits.append((lineno, snippet))
                i = n if end == -1 else end + 1
            continue
        i += 1
    return hits


def _scan_jsts_comments(text: str) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    i = 0
    n = len(text)
    prev_non_ws = ""
    tmpl_stack: list[int] = []
    while i < n:
        if i == 0 and text.startswith("#!"):
            end = text.find("\n")
            i = n if end == -1 else end + 1
            continue
        c = text[i]
        if tmpl_stack and tmpl_stack[-1] == 0:
            if c == "\\":
                i += 2
                continue
            if c == "`":
                tmpl_stack.pop()
                prev_non_ws = "`"
                i += 1
                continue
            if text.startswith("${", i):
                tmpl_stack[-1] = 1
                prev_non_ws = "{"
                i += 2
                continue
            i += 1
            continue
        if c in ("'", '"'):
            i += 1
            while i < n:
                if text[i] == "\\":
                    i += 2
                elif text[i] == c:
                    i += 1
                    break
                else:
                    i += 1
            prev_non_ws = c
            continue
        if c == "`":
            tmpl_stack.append(0)
            i += 1
            continue
        if tmpl_stack and c == "{":
            tmpl_stack[-1] += 1
            prev_non_ws = c
            i += 1
            continue
        if tmpl_stack and c == "}":
            tmpl_stack[-1] -= 1
            prev_non_ws = c
            i += 1
            continue
        if text.startswith("//", i):
            lineno = text.count("\n", 0, i) + 1
            end = text.find("\n", i)
            hits.append((lineno, text[i : (n if end == -1 else end)].strip()[:60]))
            i = n if end == -1 else end + 1
            continue
        if text.startswith("/*", i):
            lineno = text.count("\n", 0, i) + 1
            end = text.find("*/", i + 2)
            snippet = text[i : (n if end == -1 else end + 2)].splitlines()[0][:60]
            hits.append((lineno, snippet))
            i = n if end == -1 else end + 2
            continue
        if c == "/" and prev_non_ws in ("", "=", "(", ",", "[", "!", "&", "|", "?", ":", ";", "{"):
            j = i + 1
            in_cls = False
            matched_regex = False
            while j < n and text[j] != "\n":
                if text[j] == "\\":
                    j += 2
                    continue
                if text[j] == "[":
                    in_cls = True
                elif text[j] == "]":
                    in_cls = False
                elif text[j] == "/" and not in_cls:
                    j += 1
                    while j < n and text[j].isalpha():
                        j += 1
                    i = j
                    prev_non_ws = "/"
                    matched_regex = True
                    break
                j += 1
            if matched_regex:
                continue
        if not c.isspace():
            prev_non_ws = c
        i += 1
    return hits


def _scan_shell_comments(text: str) -> list[tuple[int, str]]:
    hits: list[tuple[int, str]] = []
    i = 0
    n = len(text)
    in_single = False
    in_double = False
    while i < n:
        if i == 0 and text.startswith("#!"):
            end = text.find("\n")
            i = n if end == -1 else end + 1
            continue
        c = text[i]
        if in_single:
            if c == "'":
                in_single = False
            i += 1
            continue
        if in_double:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_double = False
            i += 1
            continue
        if c == "\\":
            i += 2
            continue
        if c == "'":
            in_single = True
            i += 1
            continue
        if c == '"':
            in_double = True
            i += 1
            continue
        if c == "#" and (i == 0 or text[i - 1] in " \t\r\n;|&()"):
            lineno = text.count("\n", 0, i) + 1
            end = text.find("\n", i)
            hits.append((lineno, text[i : (n if end == -1 else end)].strip()[:60]))
            i = n if end == -1 else end + 1
            continue
        i += 1
    return hits


def test_gate_zero_code_comments() -> None:
    violations: list[str] = []
    for rel in _tracked_code_files():
        text = (ROOT / rel).read_text(encoding="utf-8")
        suffix = Path(rel).suffix
        if suffix == ".py":
            hits = _scan_python_comments(text)
        elif suffix == ".lua":
            hits = _scan_lua_comments(text)
        elif suffix in {".ts", ".tsx", ".js", ".cjs"}:
            hits = _scan_jsts_comments(text)
        elif suffix == ".sh" or rel == "scripts/xvfb-run":
            hits = _scan_shell_comments(text)
        else:
            hits = []
        for lineno, snippet in hits[:5]:
            violations.append(f"{rel}:{lineno} -> {snippet}")
    assert not violations, (
        f"[GATE-NO-COMMENTS] Found {len(violations)} comment/docstring violations (showing up to 25): "
        f"{violations[:25]} | Hint: Remove all code comments and docstrings; rely on clear self-documenting names."
    )


def test_gate_max_1000_lines_per_file() -> None:
    oversized: list[str] = []
    for rel in _tracked_code_files():
        line_count = len((ROOT / rel).read_text(encoding="utf-8").splitlines())
        if line_count > 1000:
            oversized.append(f"{rel} ({line_count} lines)")
    assert not oversized, (
        f"[GATE-MAX-1000-LINES] Coding files exceeding 1000 lines: {oversized} | "
        "Hint: Refactor or split modules so every coding file has <= 1000 lines."
    )


def test_gate_production_code_halved() -> None:
    prod_lines = 0
    pkg_lines = 0
    for rel in _tracked_code_files():
        if rel.startswith("tests/"):
            continue
        n = len((ROOT / rel).read_text(encoding="utf-8").splitlines())
        prod_lines += n
        if rel.startswith("packages/"):
            pkg_lines += n
    assert prod_lines <= MAX_PROD_LINES and pkg_lines <= MAX_PKG_LINES, (
        f"[GATE-HALVE-LOC] Production LOC={prod_lines} (limit <={MAX_PROD_LINES}, 50% of {BASELINE_PROD_LINES}), "
        f"Packages LOC={pkg_lines} (limit <={MAX_PKG_LINES}, 50% of {BASELINE_PKG_LINES}) | "
        "Hint: Compact redundant boilerplate while keeping 100% functional parity."
    )
