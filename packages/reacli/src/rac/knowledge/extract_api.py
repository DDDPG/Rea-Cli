#!/usr/bin/env python3
from __future__ import annotations
from datetime import date
import html, json, re, sys
from pathlib import Path

FUNC_RE, LUA_RE = re.compile(r'<a name="([A-Za-z0-9_]+)"><hr></a><br>'), re.compile(r'<div class="l_func">.*?<code>(.*?)</code>', re.S)
ADJACENT_CLOSE_RE, BLOCK_BREAK_RE = re.compile(r"</(?:i|b|code|span|em)>(?=[A-Za-z0-9_])", re.I), re.compile(r"<(?:br\s*/?|/p|/div|/li|hr\s*/?)>", re.I)
SECTION_STOP_RE, TAG_RE = re.compile(r"<(?:a\s+name=|h[1-6]\b|hr\b)", re.I), re.compile(r"<[^>]+>")
clean = lambda s: html.unescape(re.sub(r"\s+", " ", TAG_RE.sub("", BLOCK_BREAK_RE.sub(" ", ADJACENT_CLOSE_RE.sub(" ", s))))).strip()

def parse_lua_sig(sig: str):
    sig = clean(sig)
    if not sig or "reaper." not in sig: return sig, [], []
    if "=" in sig:
        rp, cp = sig.split("=", 1); returns = [r.strip() for r in rp.split(",") if r.strip()]
    else:
        cp = sig; m0 = re.match(r"^(.*?)\s*(reaper\.[A-Za-z0-9_.]+\()", sig)
        returns = [m0.group(1).strip()] if (m0 and m0.group(1).strip()) else []
    m = re.search(r"reaper\.[A-Za-z0-9_.]+\((.*)\)", cp)
    params = [{"type": pm.group(1).strip(), "name": pm.group(2)} if (pm := re.match(r"^(.+?)\s+([A-Za-z_][A-Za-z0-9_.]*)$", p.strip())) else {"type": "", "name": p.strip()} for p in (re.split(r",\s*(?![^()]*\))", m.group(1)) if m and m.group(1).strip() else [])]
    return sig, returns, params

def extract_api_html(text: str, source_name: str = "reascripthelp.html", generated: str | None = None) -> dict:
    anchors, functions, with_lua = list(FUNC_RE.finditer(text)), {}, 0
    for i, a in enumerate(anchors):
        name, block = a.group(1), text[a.start() : (anchors[i + 1].start() if i + 1 < len(anchors) else len(text))]
        lua_sig, returns, params = parse_lua_sig(m.group(1)) if (m := LUA_RE.search(block)) else ("", [], [])
        has_lua = bool(lua_sig and "reaper." in lua_sig)
        if has_lua: with_lua += 1
        elif name.startswith("lua_"): continue
        p_end = block.find('class="p_func"'); dc = block.find("</div>", p_end) if p_end != -1 else -1
        desc = re.split(r"\s*ReaScript/[A-Za-z0-9/ _-]+Function List\b", clean(SECTION_STOP_RE.split(block[dc + 6 :], maxsplit=1)[0]), maxsplit=1)[0].strip() if dc != -1 else ""
        functions[name] = {"lua_signature": lua_sig if has_lua else "", "returns": returns if has_lua else [], "params": params if has_lua else [], "description": desc[:2000], "description_truncated": len(desc) > 2000, "has_lua": has_lua}
    return {"meta": {"source": f"{source_name} (REAPER v7.77 official documentation)", "generated": generated or str(date.today()), "function_count": len(functions), "with_lua_sig": with_lua}, "functions": functions}

def main() -> None:
    src, out_dir = Path(sys.argv[1]).expanduser(), Path(sys.argv[2]).expanduser(); out_dir.mkdir(parents=True, exist_ok=True)
    idx = extract_api_html(src.read_text(encoding="utf-8", errors="replace"), src.name)
    (out_dir / "api_index.json").write_text(json.dumps(idx, ensure_ascii=False, indent=1), encoding="utf-8")
    rep = {"function_count": idx["meta"]["function_count"], "with_lua_sig": idx["meta"]["with_lua_sig"], "samples": {k: idx["functions"].get(k, {}).get("lua_signature", "MISSING") for k in ["GetTrack", "SetMediaTrackInfo_Value", "InsertEnvelopePoint", "AddProjectMarker", "Main_OnCommand"]}}
    (out_dir / "extract_api_report.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=1))

if __name__ == "__main__": main()
