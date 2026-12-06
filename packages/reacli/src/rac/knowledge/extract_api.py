#!/usr/bin/env python3
from __future__ import annotations

import html
import json
import re
import sys
from datetime import date
from pathlib import Path

FUNC_RE = re.compile(r'<a name="([A-Za-z0-9_]+)"><hr></a><br>')
LUA_RE = re.compile(r'<div class="l_func">.*?<code>(.*?)</code>', re.S)
ADJACENT_CLOSE_RE = re.compile(r"</(?:i|b|code|span|em)>(?=[A-Za-z0-9_])", re.I)
BLOCK_BREAK_RE = re.compile(r"<(?:br\s*/?|/p|/div|/li|hr\s*/?)>", re.I)
SECTION_STOP_RE = re.compile(r"<(?:a\s+name=|h[1-6]\b|hr\b)", re.I)
TAG_RE = re.compile(r"<[^>]+>")


def clean(s: str) -> str:
    s = ADJACENT_CLOSE_RE.sub(" ", s)
    s = BLOCK_BREAK_RE.sub(" ", s)
    s = TAG_RE.sub("", s)
    return html.unescape(re.sub(r"\s+", " ", s)).strip()


def parse_lua_sig(sig: str):
    sig = clean(sig)
    if not sig or "reaper." not in sig:
        return sig, [], []
    if "=" in sig:
        ret_part, call_part = sig.split("=", 1)
        returns = [r.strip() for r in ret_part.split(",") if r.strip()]
    else:
        call_part = sig
        m0 = re.match(r"^(.*?)\s*(reaper\.[A-Za-z0-9_.]+\()", sig)
        returns = [m0.group(1).strip()] if (m0 and m0.group(1).strip()) else []
    m = re.search(r"reaper\.[A-Za-z0-9_.]+\((.*)\)", call_part)
    params = []
    if m and m.group(1).strip():
        for p in re.split(r",\s*(?![^()]*\))", m.group(1)):
            p = p.strip()
            pm = re.match(r"^(.+?)\s+([A-Za-z_][A-Za-z0-9_.]*)$", p)
            if pm:
                params.append({"type": pm.group(1).strip(), "name": pm.group(2)})
            else:
                params.append({"type": "", "name": p})
    return sig, returns, params


def extract_api_html(text: str, source_name: str = "reascripthelp.html", generated: str | None = None) -> dict:
    anchors = list(FUNC_RE.finditer(text))
    functions = {}
    with_lua = 0
    for i, a in enumerate(anchors):
        name = a.group(1)
        end = anchors[i + 1].start() if i + 1 < len(anchors) else len(text)
        block = text[a.start():end]
        lua_m = LUA_RE.search(block)
        lua_sig, returns, params = ("", [], [])
        has_lua = False
        if lua_m:
            lua_sig, returns, params = parse_lua_sig(lua_m.group(1))
            has_lua = bool(lua_sig and "reaper." in lua_sig)
            if has_lua:
                with_lua += 1
        if name.startswith("lua_") and not has_lua:
            continue
        p_end = block.find('class="p_func"')
        desc = ""
        if p_end != -1:
            div_close = block.find("</div>", p_end)
            if div_close != -1:
                tail = SECTION_STOP_RE.split(block[div_close + 6:], maxsplit=1)[0]
                desc = re.split(r"\s*ReaScript/[A-Za-z0-9/ _-]+Function List\b", clean(tail), maxsplit=1)[0].strip()
        functions[name] = {
            "lua_signature": lua_sig if has_lua else "",
            "returns": returns if has_lua else [],
            "params": params if has_lua else [],
            "description": desc[:2000],
            "description_truncated": len(desc) > 2000,
            "has_lua": has_lua,
        }
    return {
        "meta": {
            "source": f"{source_name} (REAPER v7.77 official documentation)",
            "generated": generated or str(date.today()),
            "function_count": len(functions),
            "with_lua_sig": with_lua,
        },
        "functions": functions,
    }


def main() -> None:
    src = Path(sys.argv[1]).expanduser()
    out_dir = Path(sys.argv[2]).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    text = src.read_text(encoding="utf-8", errors="replace")
    index = extract_api_html(text, src.name)
    functions = index["functions"]
    (out_dir / "api_index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=1),
        encoding="utf-8",
    )
    report = {
        "function_count": index["meta"]["function_count"],
        "with_lua_sig": index["meta"]["with_lua_sig"],
        "samples": {
            k: functions.get(k, {}).get("lua_signature", "MISSING")
            for k in [
                "GetTrack",
                "SetMediaTrackInfo_Value",
                "InsertEnvelopePoint",
                "AddProjectMarker",
                "Main_OnCommand",
            ]
        },
    }
    (out_dir / "extract_api_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
