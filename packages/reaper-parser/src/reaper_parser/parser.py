from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path

class RPPParseError(SyntaxError): pass
MAX_RPP_BYTES, MAX_RPP_LINES, MAX_RPP_NESTING = 64 * 1024 * 1024, 1_000_000, 256
_indent_of = lambda raw: raw[: len(raw) - len(raw.lstrip())]

def _validate_identifier(token: str, kind: str) -> str:
    if not isinstance(token, str) or not token: raise ValueError(f"RPP {kind} must be a non-empty string")
    if any(ch in token for ch in " \t\r\n\x00") or token[0] in "<>\"'`": raise ValueError(f"Invalid RPP {kind}: {token!r}")
    return token

def tokenize(text: str) -> list[str]:
    tokens, i, n = [], 0, len(text)
    while i < n:
        if text[i] in " \t": i += 1
        elif text[i] in "\"'`":
            if (end := text.find(text[i], i + 1)) < 0: raise RPPParseError(f"unterminated quote in line: {text!r}")
            if end + 1 < n and text[end + 1] not in " \t": raise RPPParseError(f"adjacent characters after closing quote in line: {text!r}")
            tokens.append(text[i + 1 : end]); i = end + 1
        else:
            end = i
            while end < n and text[end] not in " \t": end += 1
            tokens.append(text[i:end]); i = end
    return tokens

def quote_value(v: str) -> str:
    v = v if isinstance(v, str) else str(v)
    if "\x00" in v: raise ValueError("NUL byte is invalid in RPP token value")
    if "\n" in v or "\r" in v: raise ValueError("Multiline value requires a text chunk")
    if v and not any(c in " \t\"'`" for c in v): return v
    for d in "\"'`":
        if d not in v: return d + v + d
    if v and v[0] not in "\"'`" and not any(c in " \t" for c in v): return v
    raise ValueError("Value contains every REAPER quote delimiter; cannot emit losslessly")

@dataclass
class Line:
    key: str; values: list[str]; raw: str; dirty: bool = False; _eol: str | None = field(default=None, repr=False)
    def serialize(self) -> str:
        indent = _indent_of(self.raw)
        return indent if (not self.key and not self.values) else indent + " ".join([_validate_identifier(self.key, "line key")] + [quote_value(v) for v in self.values])

@dataclass
class Element:
    tag: str; attrs: list[str]; children: list[Element | Line] = field(default_factory=list)
    raw_open: str = ""; raw_close: str | None = None; dirty: bool = False
    _open_eol: str | None = field(default=None, repr=False); _close_eol: str | None = field(default=None, repr=False)
    find_chunks = lambda self, tag: [c for c in self.children if isinstance(c, Element) and c.tag == tag]
    find_chunk = lambda self, tag: next(iter(self.find_chunks(tag)), None)
    find_lines = lambda self, key: [c for c in self.children if isinstance(c, Line) and c.key == key]
    find_line = lambda self, key: next(iter(self.find_lines(key)), None)
    def iter_chunks(self, tag: str | None = None):
        for c in self.children:
            if isinstance(c, Element):
                if tag is None or c.tag == tag: yield c
                yield from c.iter_chunks(tag)
    def serialize(self) -> list[str]:
        indent = _indent_of(self.raw_open)
        out = [indent + "<" + " ".join([_validate_identifier(self.tag, "chunk tag")] + [quote_value(a) for a in self.attrs]) if (self.dirty or not self.raw_open) else self.raw_open]
        for c in self.children: out.extend(c.serialize()) if isinstance(c, Element) else out.append(c.serialize() if c.dirty else c.raw)
        return out + [self.raw_close if not self.dirty and self.raw_close is not None else indent + ">"]

@dataclass
class Document:
    root: Element; _original_text: str; _dirty: bool = False; _newline: str = "\n"
    _trailing: list[str] = field(default_factory=list); _trailing_newline: bool = True
    source_path: Path | None = None; _bom: str = ""; _tail_raw: str = ""
    tracks, markers = lambda self: self.root.find_chunks("TRACK"), lambda self: self.root.find_lines("MARKER")
    @property
    def project(self): from .model import Project; return Project(self, self.root)
    def touch(self): self._dirty = True
    def save(self, path: str | Path, *, overwrite: bool = False) -> Path:
        target = Path(path).expanduser()
        with target.open("wb" if overwrite else "xb") as f: f.write(self.text().encode("utf-8", errors="surrogateescape"))
        return target
    def text(self) -> str:
        if not self._dirty: return self._original_text
        eol = lambda v: self._newline if v is None else v
        def walk(node: Element):
            yield (node.serialize()[0] if node.dirty or not node.raw_open else node.raw_open) + eol(node._open_eol)
            for c in node.children: (yield from walk(c)) if isinstance(c, Element) else (yield (c.serialize() if c.dirty else c.raw) + eol(c._eol))
            yield (node.raw_close if node.raw_close is not None and not node.dirty else _indent_of(node.raw_open) + ">") + eol(node._close_eol)
        return self._bom + "".join(walk(self.root)) + self._tail_raw

def _read_source(source: str | Path) -> tuple[str, Path | None]:
    if isinstance(source, Path):
        if (p := source.expanduser()).stat().st_size > MAX_RPP_BYTES: raise RPPParseError(f"RPP input exceeds the {MAX_RPP_BYTES} byte safety limit")
        return p.read_bytes().decode("utf-8", errors="surrogateescape"), p
    if not isinstance(source, str): raise TypeError(f"Expected str or Path, got {type(source).__name__}")
    if "\n" not in source and "\r" not in source and not source.lstrip("\ufeff \t").startswith("<"):
        p = Path(source).expanduser()
        try: exists = p.is_file()
        except OSError: exists = False
        if exists:
            if p.stat().st_size > MAX_RPP_BYTES: raise RPPParseError(f"RPP input exceeds the {MAX_RPP_BYTES} byte safety limit")
            return p.read_bytes().decode("utf-8", errors="surrogateescape"), p
        if ("/" in source or "\\" in source or source.lower().endswith((".rpp", ".rpp-bak"))) and len(source) <= 4096: p.stat()
    if len(source.encode("utf-8", errors="surrogateescape")) > MAX_RPP_BYTES: raise RPPParseError(f"RPP input exceeds the {MAX_RPP_BYTES} byte safety limit")
    return source, None

def parse(source: str | Path) -> Document:
    text, path = _read_source(source); bom = "\ufeff" if text.startswith("\ufeff") else ""
    if text.count("\n") + text.count("\r") - text.count("\r\n") > MAX_RPP_LINES: raise RPPParseError(f"RPP input exceeds the {MAX_RPP_LINES} line safety limit")
    chunks = text[len(bom):].splitlines(keepends=True)
    endings = ["\r\n" if c.endswith("\r\n") else c[-1:] if c.endswith(("\n", "\r")) else "" for c in chunks]
    lines = [c[: -len(e)] if e else c for c, e in zip(chunks, endings)]
    if not lines or not lines[0].lstrip().startswith("<"): raise RPPParseError("not an RPP file (missing <REAPER_PROJECT header)")
    if not (toks := tokenize(lines[0].strip()[1:])) or toks[0] != "REAPER_PROJECT": raise RPPParseError("missing <REAPER_PROJECT header")
    root = Element(toks[0], toks[1:], raw_open=lines[0], _open_eol=endings[0]); root._line_no = 1; stack, end = [root], None
    for i in range(1, len(lines)):
        raw, s = lines[i], lines[i].strip()
        if s == ">":
            node = stack.pop(); node.raw_close, node._close_eol = raw, endings[i]
            if not stack: end = i + 1; break
        elif s.startswith("<"):
            if len(stack) >= MAX_RPP_NESTING: raise RPPParseError(f"RPP nesting exceeds the {MAX_RPP_NESTING} level safety limit")
            if not (toks := tokenize(s[1:])): raise RPPParseError(f"empty chunk opener at line {i + 1}")
            node = Element(toks[0], toks[1:], raw_open=raw, _open_eol=endings[i]); node._line_no = i + 1; stack[-1].children.append(node); stack.append(node)
        else:
            toks = [s] if stack[-1].tag == "NOTES" else tokenize(s); stack[-1].children.append(Line(toks[0] if toks else "", toks[1:], raw, _eol=endings[i]))
    if stack: raise RPPParseError(f"unclosed chunk <{stack[-1].tag}> (opened at line {stack[-1]._line_no})")
    for j in range(end, len(lines)):
        if (s := lines[j].strip()) == ">" or s.startswith("<"): raise RPPParseError(f"unexpected chunk token after root closure at line {j + 1}")
        elif s: tokenize(s)
    return Document(root, text, _newline=next((e for e in endings if e), "\n"), _trailing=lines[end:], _trailing_newline=bool(endings[-1]), source_path=path.resolve() if path else None, _bom=bom, _tail_raw="".join(chunks[end:]))

emit = lambda doc: doc.text()
