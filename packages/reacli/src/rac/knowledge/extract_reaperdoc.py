#!/usr/bin/env python3
from __future__ import annotations

import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

SIMPLE_ESCAPES = {
    "n": "\n",
    "t": "\t",
    "r": "\r",
    "b": "\b",
    "f": "\f",
    "v": "\v",
    "\\": "\\",
    "'": "'",
    '"': '"',
    "`": "`",
    "0": "\0",
}


class TSLiteralParser:
    def __init__(self, text: str):
        self.s = text
        self.i = 0
        self.n = len(text)

    def error(self, msg: str):
        line = self.s.count("\n", 0, self.i) + 1
        raise SyntaxError(f"TS literal parse error at line {line}: {msg}")

    def skip_ws(self) -> None:
        while self.i < self.n:
            c = self.s[self.i]
            if c in " \t\r\n":
                self.i += 1
            elif self.s.startswith("//", self.i):
                end = self.s.find("\n", self.i)
                self.i = self.n if end == -1 else end
            elif self.s.startswith("/*", self.i):
                end = self.s.find("*/", self.i)
                if end == -1:
                    self.error("unterminated block comment")
                self.i = end + 2
            else:
                break

    def peek(self) -> str:
        return self.s[self.i] if self.i < self.n else ""

    def expect(self, ch: str) -> None:
        self.skip_ws()
        if self.peek() != ch:
            self.error(f"expected {ch!r}, got {self.peek()!r}")
        self.i += 1

    def parse_string(self) -> str:
        quote = self.s[self.i]
        if quote not in "'\"`":
            self.error(f"expected string quote, got {quote!r}")
        self.i += 1
        buf = []
        while self.i < self.n:
            c = self.s[self.i]
            if c == "\\":
                if self.i + 1 >= self.n:
                    self.error("unterminated escape sequence")
                nxt = self.s[self.i + 1]
                if nxt == "x":
                    hx = self.s[self.i + 2 : self.i + 4]
                    if len(hx) != 2 or not re.fullmatch(r"[0-9a-fA-F]{2}", hx):
                        self.error(f"invalid hex escape \\x{hx}")
                    buf.append(chr(int(hx, 16)))
                    self.i += 4
                elif nxt == "u":
                    if self.i + 2 < self.n and self.s[self.i + 2] == "{":
                        close = self.s.find("}", self.i + 3)
                        if close == -1:
                            self.error("unterminated unicode escape")
                        hx = self.s[self.i + 3 : close]
                        if not re.fullmatch(r"[0-9a-fA-F]{1,6}", hx):
                            self.error(f"invalid unicode escape \\u{{{hx}}}")
                        codepoint = int(hx, 16)
                        if codepoint > 0x10FFFF:
                            self.error(f"unicode codepoint out of range: {codepoint:#x}")
                        buf.append(chr(codepoint))
                        self.i = close + 1
                    else:
                        hx = self.s[self.i + 2 : self.i + 6]
                        if len(hx) != 4 or not re.fullmatch(r"[0-9a-fA-F]{4}", hx):
                            self.error(f"invalid unicode escape \\u{hx}")
                        buf.append(chr(int(hx, 16)))
                        self.i += 6
                else:
                    buf.append(SIMPLE_ESCAPES.get(nxt, nxt))
                    self.i += 2
            elif c == quote:
                self.i += 1
                return "".join(buf)
            else:
                buf.append(c)
                self.i += 1
        self.error("unterminated string")

    def parse_number(self):
        rest = self.s[self.i :]
        m_hex = re.match(r"-?0[xX][0-9a-fA-F]+", rest)
        if m_hex:
            self.i += m_hex.end()
            return int(m_hex.group(0), 16)
        m = re.match(r"-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?", rest)
        if not m or m.group(0) in ("-", ".", "-."):
            self.error("bad number")
        self.i += m.end()
        txt = m.group(0)
        return float(txt) if ("." in txt or "e" in txt.lower()) else int(txt)

    def parse_ident(self) -> str:
        m = re.match(r"[A-Za-z_$][A-Za-z0-9_$]*", self.s[self.i :])
        if not m:
            self.error(f"unexpected char {self.peek()!r}")
        self.i += m.end()
        return m.group(0)

    def parse_value(self):
        self.skip_ws()
        c = self.peek()
        if c == "{":
            return self.parse_object()
        if c == "[":
            return self.parse_array()
        if c in "'\"`":
            return self.parse_string()
        if c in "-." or c.isdigit():
            return self.parse_number()
        ident = self.parse_ident()
        if ident == "true":
            return True
        if ident == "false":
            return False
        if ident in ("null", "undefined"):
            return None
        self.error(f"unexpected identifier {ident!r}")

    def parse_object(self) -> dict:
        obj = {}
        self.expect("{")
        first = True
        while True:
            self.skip_ws()
            if self.peek() == "}":
                self.i += 1
                return obj
            if not first:
                self.expect(",")
                self.skip_ws()
                if self.peek() == "}":
                    self.i += 1
                    return obj
            first = False
            pk = self.peek()
            if pk in "'\"`":
                key = self.parse_string()
            elif pk.isdigit() or pk == "-":
                key = str(self.parse_number())
            else:
                key = self.parse_ident()
            self.expect(":")
            obj[key] = self.parse_value()

    def parse_array(self) -> list:
        arr = []
        self.expect("[")
        first = True
        while True:
            self.skip_ws()
            if self.peek() == "]":
                self.i += 1
                return arr
            if not first:
                self.expect(",")
                self.skip_ws()
                if self.peek() == "]":
                    self.i += 1
                    return arr
            first = False
            arr.append(self.parse_value())


def extract_const(text: str, const_name: str):
    pattern = (
        r"^\s*(?:export\s+)?const\s+"
        + re.escape(const_name)
        + r"(?![A-Za-z0-9_$])\s*(?::[^=]+)?=\s*"
    )
    m = re.search(pattern, text, flags=re.M)
    if not m:
        raise ValueError(f"const {const_name} declaration not found")
    p = TSLiteralParser(text[m.end() :])
    return p.parse_value()


FIELD_LABEL_RE = re.compile(r"field\s+(\d+)(?:\s*-\s*(\d+))?", re.I)


def build_schema(doc_data: list, source_commit: str, generated: str) -> dict:
    keys = {}
    sections = []
    collisions = []
    seen_names = set()
    for sec in doc_data:
        sections.append(
            {
                "id": sec["id"],
                "title": sec.get("title", ""),
                "subtitle": sec.get("subtitle", ""),
                "entry_count": len(sec["entries"]),
            }
        )
        for entry in sec["entries"]:
            name = entry["name"]
            fields = []
            for f in entry.get("fields", []):
                label = f.get("label", "")
                m = FIELD_LABEL_RE.search(label)
                idx = int(m.group(1)) if m else None
                idx_end = int(m.group(2)) if (m and m.group(2)) else None
                sub = f.get("subFields") or []
                fields.append(
                    {
                        "index": idx,
                        "index_end": idx_end,
                        "label": label,
                        "type": f.get("type"),
                        "description": f.get("description", ""),
                        "enum_candidates": sub if sub else None,
                    }
                )
            qname = f"{sec['id']}:{name}"
            if name in seen_names:
                collisions.append(name)
            seen_names.add(name)
            keys[qname] = {
                "name": name,
                "section": sec["id"],
                "is_chunk": bool(entry.get("isChunk")) or name.startswith("<"),
                "fields": fields,
                "tags": entry.get("tags", []),
                "verified": "human-source",
                "source": "ReaperDoc",
            }
    return {
        "meta": {
            "source": f"ReaperDoc @ {source_commit}",
            "generated": generated,
            "generator": "rac/knowledge/extract_reaperdoc.py",
            "verified_default": "human-source",
            "verified_levels": "human-source < live < human",
            "section_count": len(sections),
            "key_count": len(keys),
            "key_format": "<section>:<KEY>",
            "colliding_names": sorted(set(collisions)),
            "note": "enum_candidates mirrors subFields; operation-grade contracts live in spec.json",
        },
        "sections": sections,
        "keys": keys,
    }


def render_tree(node: dict, lines: list, depth: int = 0) -> None:
    indent = "  " * depth
    raw_key = node.get("key", "?")
    is_chunk = "children" in node and node["children"] is not None
    key = raw_key[:-1] if (is_chunk and raw_key.startswith("<") and raw_key.endswith(">")) else raw_key
    values = node.get("values")
    if is_chunk and values and values.endswith(">"):
        values = values[:-1].rstrip()
    comment = node.get("comment")
    line = indent + key
    if values:
        line += " " + values
    if comment:
        line += "  # " + comment
    lines.append(line)
    for ch in node.get("children") or []:
        render_tree(ch, lines, depth + 1)
    if is_chunk and depth >= 0 and key.startswith("<"):
        lines.append(indent + ">")


def build_annotated_md(rpp_structure: dict, source_commit: str, generated: str) -> str:
    lines = [
        "# RPP 注释树（annotated_tree）",
        "",
        f"> 来源: ReaperDoc rppStructure @ {source_commit} | 生成: {generated}",
        "> ReaperDoc 注释树样例（上游人工维护的 RPP 结构示例，逐行注释）。",
        "> 读 RPP 时对照本文件理解结构；字段语义以 rpp_schema.json 为准。",
        "",
        "```",
    ]
    render_tree(rpp_structure, lines)
    lines.extend(["```", ""])
    return "\n".join(lines)


def load_reaperdoc_sources(doc_dir: Path) -> tuple[list, dict]:
    gen_json = doc_dir / "generated.json"
    constants_ts = doc_dir / "constants.ts"
    structure_ts = doc_dir / "rppStructure.ts"
    if constants_ts.is_file() and structure_ts.is_file():
        doc_data = extract_const(constants_ts.read_text(encoding="utf-8"), "DOC_DATA")
        rpp_structure = extract_const(structure_ts.read_text(encoding="utf-8"), "RPP_STRUCTURE")
        return doc_data, rpp_structure
    if gen_json.is_file():
        payload = json.loads(gen_json.read_text(encoding="utf-8"))
        return payload["sections"], payload["structure"]
    raise FileNotFoundError(f"ReaperDoc data files not found in {doc_dir}")


def main() -> None:
    doc_dir = Path(sys.argv[1]).expanduser()
    out_dir = Path(sys.argv[2]).expanduser()
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    try:
        source_commit = subprocess.run(
            ["git", "-C", str(doc_dir), "rev-parse", "--short", "HEAD"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
    except Exception:
        source_commit = "unknown"
    generated = datetime.date.today().isoformat()
    doc_data, rpp_structure = load_reaperdoc_sources(doc_dir)

    (raw_dir / "reaperdoc_docdata.json").write_text(
        json.dumps(doc_data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    (raw_dir / "reaperdoc_rppstructure.json").write_text(
        json.dumps(rpp_structure, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    schema = build_schema(doc_data, source_commit, generated)
    (out_dir / "rpp_schema.json").write_text(
        json.dumps(schema, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    md = build_annotated_md(rpp_structure, source_commit, generated)
    (out_dir / "annotated_tree.md").write_text(md, encoding="utf-8")

    todo_keys = [k for k, v in schema["keys"].items() if "TODO" in v["tags"]]
    notclear = [
        k
        for k, v in schema["keys"].items()
        if any("NOT CLEAR" in (f["description"] or "") for f in v["fields"])
    ]
    report = {
        "source_commit": source_commit,
        "generated": generated,
        "section_count": len(schema["sections"]),
        "sections": {s["id"]: s["entry_count"] for s in schema["sections"]},
        "key_count": schema["meta"]["key_count"],
        "todo_keys": todo_keys,
        "not_clear_keys": notclear,
    }
    (out_dir / "extract_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "commit": source_commit,
                "sections": report["sections"],
                "keys": report["key_count"],
                "todo": len(todo_keys),
                "not_clear": len(notclear),
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
