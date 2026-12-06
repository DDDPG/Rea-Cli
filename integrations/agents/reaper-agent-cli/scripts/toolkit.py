#!/usr/bin/env python3
from __future__ import annotations
import json, os, re, shutil, subprocess, sys, tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
BODY_BOUNDARY = re.compile(r"local function body\(\).*?\r?\nend(?=\r?\n(?:\r?\nlocal ok, err = pcall\(body\)|local ok, err = pcall\(body\)|-- ={10,}))", re.S)

def compose(body_path, output, *, overwrite: bool = False):
    from rac.luagen import validate; from rac.resources import read_text
    src, out = Path(body_path).expanduser(), Path(output).expanduser(); body = src.read_text(encoding="utf-8")
    if not re.search(r"local\s+function\s+body\s*\(", body): raise ValueError("Supply a local function body() ... end; see assets/inspect.body.lua")
    script, count = BODY_BOUNDARY.subn(lambda _: body.rstrip(), read_text("lua/entry.lua"))
    if count != 1: raise ValueError("Runtime entry boundary changed; review composition contract")
    with tempfile.TemporaryDirectory(prefix="rac-compose-") as temp:
        staged = Path(temp) / "script.lua"; staged.write_text(script, encoding="utf-8"); validate(staged, allow_defer=False)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("w" if overwrite else "x", encoding="utf-8") as s: s.write(script)
    return str(out.resolve())

def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"): print("toolkit.py run ARGS | render PROJECT.rpp OUT.wav [ARGS] | check SCRIPT.lua [--headless] | rac ARGS | python ARGS | compose [--force] BODY OUTPUT | doctor [ARGS] | templates NEW_DIR"); return 0
    if (cfg_file := SKILL / "runtime.json").exists():
        cfg = json.loads(cfg_file.read_text(encoding="utf-8")); os.environ.setdefault("RAC_REAPER_RESOURCE", str((SKILL / cfg["resource"]).resolve()))
        if "--bound" not in args: return subprocess.call([str((SKILL / cfg["python"]).absolute()), str(Path(__file__).resolve()), "--bound", *args])
    elif "--bound" not in args: raise RuntimeError("Toolkit is not installed; run scripts/install.py first")
    if args[0] == "--bound": args.pop(0)
    if not args: raise ValueError("Unknown command or invalid arguments; use --help")
    cmd, *rest = args
    if cmd == "python": return subprocess.call([sys.executable, *rest])
    if cmd in ("rac", "doctor", "check", "run", "render"): return subprocess.call([sys.executable, "-m", "rac", *([cmd] if cmd != "rac" else []), *rest])
    if cmd == "compose":
        force = "--force" in rest; pos = [x for x in rest if x != "--force"]
        if len(pos) != 2: raise ValueError("usage: toolkit.py compose [--force] BODY OUTPUT")
        print(json.dumps({"ok": True, "script": compose(pos[0], pos[1], overwrite=force)})); return 0
    if cmd == "templates" and len(rest) == 1:
        from rac.resources import export_resources
        if (target := Path(rest[0]).expanduser()).exists() or target.is_symlink(): raise FileExistsError(target)
        export_resources(target); shutil.copytree(SKILL / "assets", target / "coding"); print(json.dumps({"ok": True, "directory": str(target.resolve())})); return 0
    raise ValueError("Unknown command or invalid arguments; use --help")

if __name__ == "__main__":
    try: raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, SyntaxError) as exc: print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr); raise SystemExit(1)
