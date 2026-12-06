#!/usr/bin/env python3
from __future__ import annotations
import datetime, json, re, subprocess, sys
from pathlib import Path

SIMPLE_ESCAPES = {"n": "\n", "t": "\t", "r": "\r", "b": "\b", "f": "\f", "v": "\v", "\\": "\\", "'": "'", '"': '"', "`": "`", "0": "\0"}
FIELD_LABEL_RE = re.compile(r"field\s+(\d+)(?:\s*-\s*(\d+))?", re.I)

class TSLiteralParser:
    def __init__(self, text: str): self.s, self.i, self.n = text, 0, len(text)
    def error(self, msg: str): raise SyntaxError(f"TS literal parse error at line {self.s.count(chr(10), 0, self.i) + 1}: {msg}")
    peek = lambda self: self.s[self.i] if self.i < self.n else ""
    def skip_ws(self) -> None:
        while self.i < self.n:
            if self.s[self.i] in " \t\r\n": self.i += 1
            elif self.s.startswith("//", self.i): self.i = self.n if (end := self.s.find("\n", self.i)) == -1 else end
            elif self.s.startswith("/*", self.i):
                if (end := self.s.find("*/", self.i)) == -1: self.error("unterminated block comment")
                self.i = end + 2
            else: break
    def expect(self, ch: str) -> None:
        self.skip_ws()
        if self.peek() != ch: self.error(f"expected {ch!r}, got {self.peek()!r}")
        self.i += 1
    def parse_string(self) -> str:
        if (q := self.s[self.i]) not in "'\"`": self.error(f"expected string quote, got {q!r}")
        self.i += 1; buf = []
        while self.i < self.n:
            c = self.s[self.i]
            if c == "\\":
                if self.i + 1 >= self.n: self.error("unterminated escape sequence")
                nxt = self.s[self.i + 1]
                if nxt == "x":
                    if not re.fullmatch(r"[0-9a-fA-F]{2}", hx := self.s[self.i + 2 : self.i + 4]): self.error(f"invalid hex escape \\x{hx}")
                    buf.append(chr(int(hx, 16))); self.i += 4
                elif nxt == "u" and self.i + 2 < self.n and self.s[self.i + 2] == "{":
                    if (cl := self.s.find("}", self.i + 3)) == -1: self.error("unterminated unicode escape")
                    if not re.fullmatch(r"[0-9a-fA-F]{1,6}", hx := self.s[self.i + 3 : cl]) or int(hx, 16) > 0x10FFFF: self.error(f"invalid unicode escape \\u{{{hx}}}")
                    buf.append(chr(int(hx, 16))); self.i = cl + 1
                elif nxt == "u":
                    if not re.fullmatch(r"[0-9a-fA-F]{4}", hx := self.s[self.i + 2 : self.i + 6]): self.error(f"invalid unicode escape \\u{hx}")
                    buf.append(chr(int(hx, 16))); self.i += 6
                else: buf.append(SIMPLE_ESCAPES.get(nxt, nxt)); self.i += 2
            elif c == q: self.i += 1; return "".join(buf)
            else: buf.append(c); self.i += 1
        self.error("unterminated string")
    def parse_number(self):
        rest = self.s[self.i :]
        if mh := re.match(r"-?0[xX][0-9a-fA-F]+", rest): self.i += mh.end(); return int(mh.group(0), 16)
        if not (m := re.match(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", rest)) or m.group(0) in ("-", ".", "-."): self.error("bad number")
        self.i += m.end(); txt = m.group(0); return float(txt) if ("." in txt or "e" in txt.lower()) else int(txt)
    def parse_ident(self) -> str:
        if not (m := re.match(r"[A-Za-z_$][A-Za-z0-9_$]*", self.s[self.i :])): self.error(f"unexpected char {self.peek()!r}")
        self.i += m.end(); return m.group(0)
    def parse_value(self):
        self.skip_ws(); c = self.peek()
        if c in "{[": return self.parse_object() if c == "{" else self.parse_array()
        if c in "'\"`": return self.parse_string()
        if c in "-." or c.isdigit(): return self.parse_number()
        if (ident := self.parse_ident()) in ("true", "false", "null", "undefined"): return True if ident == "true" else False if ident == "false" else None
        self.error(f"unexpected identifier {ident!r}")
    def _seq(self, opn: str, cls: str, step):
        first = True; self.expect(opn)
        while True:
            self.skip_ws()
            if self.peek() == cls: self.i += 1; return
            if not first:
                self.expect(","); self.skip_ws()
                if self.peek() == cls: self.i += 1; return
            first = False; step()
    def parse_object(self) -> dict:
        obj = {}
        def step():
            pk = self.peek(); k = self.parse_string() if pk in "'\"`" else str(self.parse_number()) if (pk.isdigit() or pk == "-") else self.parse_ident()
            self.expect(":"); obj[k] = self.parse_value()
        self._seq("{", "}", step); return obj
    def parse_array(self) -> list:
        arr = []; self._seq("[", "]", lambda: arr.append(self.parse_value())); return arr

def extract_const(text: str, const_name: str):
    if not (m := re.search(r"^\s*(?:export\s+)?const\s+" + re.escape(const_name) + r"(?![A-Za-z0-9_$])\s*(?::[^=]+)?=\s*", text, flags=re.M)): raise ValueError(f"const {const_name} declaration not found")
    return TSLiteralParser(text[m.end() :]).parse_value()

def build_schema(doc_data: list, source_commit: str, generated: str) -> dict:
    keys, sections, collisions, seen = {}, [], [], set()
    for sec in doc_data:
        sections.append({"id": sec["id"], "title": sec.get("title", ""), "subtitle": sec.get("subtitle", ""), "entry_count": len(sec["entries"])})
        for e in sec["entries"]:
            name = e["name"]; collisions.extend([name] if name in seen else []); seen.add(name)
            fields = [{"index": int(m.group(1)) if (m := FIELD_LABEL_RE.search(lb := f.get("label", ""))) else None, "index_end": int(m.group(2)) if (m and m.group(2)) else None, "label": lb, "type": f.get("type"), "description": f.get("description", ""), "enum_candidates": (sub if (sub := f.get("subFields") or []) else None)} for f in e.get("fields", [])]
            keys[f"{sec['id']}:{name}"] = {"name": name, "section": sec["id"], "is_chunk": bool(e.get("isChunk")) or name.startswith("<"), "fields": fields, "tags": e.get("tags", []), "verified": "human-source", "source": "ReaperDoc"}
    return {"meta": {"source": f"ReaperDoc @ {source_commit}", "generated": generated, "generator": "rac/knowledge/extract_reaperdoc.py", "verified_default": "human-source", "verified_levels": "human-source < live < human", "section_count": len(sections), "key_count": len(keys), "key_format": "<section>:<KEY>", "colliding_names": sorted(set(collisions)), "note": "enum_candidates mirrors subFields; operation-grade contracts live in spec.json"}, "sections": sections, "keys": keys}

def render_tree(node: dict, lines: list, depth: int = 0) -> None:
    indent, rk, is_chunk = "  " * depth, node.get("key", "?"), node.get("children") is not None
    key = rk[:-1] if (is_chunk and rk.startswith("<") and rk.endswith(">")) else rk
    vals = v[:-1].rstrip() if (is_chunk and (v := node.get("values")) and v.endswith(">")) else node.get("values")
    lines.append(indent + key + (f" {vals}" if vals else "") + (f"  # {node['comment']}" if node.get("comment") else ""))
    for ch in node.get("children") or []: render_tree(ch, lines, depth + 1)
    if is_chunk and key.startswith("<"): lines.append(indent + ">")

def build_annotated_md(rpp_structure: dict, source_commit: str, generated: str) -> str:
    lines = ["# RPP 注释树（annotated_tree）", "", f"> 来源: ReaperDoc rppStructure @ {source_commit} | 生成: {generated}", "> ReaperDoc 注释树样例（上游人工维护的 RPP 结构示例，逐行注释）。", "> 读 RPP 时对照本文件理解结构；字段语义以 rpp_schema.json 为准。", "", "```"]
    render_tree(rpp_structure, lines); return "\n".join(lines + ["```", ""])

def load_reaperdoc_sources(doc_dir: Path) -> tuple[list, dict]:
    if (doc_dir / "constants.ts").is_file() and (doc_dir / "rppStructure.ts").is_file(): return extract_const((doc_dir / "constants.ts").read_text(encoding="utf-8"), "DOC_DATA"), extract_const((doc_dir / "rppStructure.ts").read_text(encoding="utf-8"), "RPP_STRUCTURE")
    if (gj := doc_dir / "generated.json").is_file(): p = json.loads(gj.read_text(encoding="utf-8")); return p["sections"], p["structure"]
    raise FileNotFoundError(f"ReaperDoc data files not found in {doc_dir}")

def main() -> None:
    doc_dir, out_dir = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser(); raw_dir = out_dir / "raw"; raw_dir.mkdir(parents=True, exist_ok=True)
    try: sc = subprocess.run(["git", "-C", str(doc_dir), "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception: sc = "unknown"
    gen, (doc_data, rpp_structure) = datetime.date.today().isoformat(), load_reaperdoc_sources(doc_dir); schema = build_schema(doc_data, sc, gen)
    todo, notclear = [k for k, v in schema["keys"].items() if "TODO" in v["tags"]], [k for k, v in schema["keys"].items() if any("NOT CLEAR" in (f["description"] or "") for f in v["fields"])]
    rep = {"source_commit": sc, "generated": gen, "section_count": len(schema["sections"]), "sections": {s["id"]: s["entry_count"] for s in schema["sections"]}, "key_count": schema["meta"]["key_count"], "todo_keys": todo, "not_clear_keys": notclear}
    for fn, obj in ((raw_dir / "reaperdoc_docdata.json", doc_data), (raw_dir / "reaperdoc_rppstructure.json", rpp_structure), (out_dir / "rpp_schema.json", schema), (out_dir / "extract_report.json", rep)): fn.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "annotated_tree.md").write_text(build_annotated_md(rpp_structure, sc, gen), encoding="utf-8")
    print(json.dumps({"commit": sc, "sections": rep["sections"], "keys": rep["key_count"], "todo": len(todo), "not_clear": len(notclear)}, ensure_ascii=False))

if __name__ == "__main__": main()
