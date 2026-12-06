#!/usr/bin/env python3
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

SKILL = Path(__file__).resolve().parents[1]
BODY_BOUNDARY = re.compile(
    r"local function body\(\).*?\r?\nend(?=\r?\n(?:\r?\nlocal ok, err = pcall\(body\)|local ok, err = pcall\(body\)|-- ={10,}))",
    re.S,
)


def compose(body_path, output):
    from rac.resources import read_text
    from rac.luagen import validate

    src = Path(body_path).expanduser()
    out = Path(output).expanduser()
    body = src.read_text(encoding="utf-8")
    if not re.search(r"local\s+function\s+body\s*\(", body):
        raise ValueError("Supply a local function body() ... end; see assets/inspect.body.lua")
    script, count = BODY_BOUNDARY.subn(lambda _: body.rstrip(), read_text("lua/entry.lua"))
    if count != 1:
        raise ValueError("Runtime entry boundary changed; review composition contract")
    with tempfile.TemporaryDirectory(prefix="rac-compose-") as temp:
        staged = Path(temp) / "script.lua"
        staged.write_text(script, encoding="utf-8")
        validate(staged)
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("x", encoding="utf-8") as stream:
            stream.write(script)
    return str(out.resolve())


def main():
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print("toolkit.py doctor [rac doctor options] | rac ARGS | python ARGS | compose BODY OUTPUT | templates NEW_DIR")
        return 0
    config_file = SKILL / "runtime.json"
    if config_file.exists():
        config = json.loads(config_file.read_text(encoding="utf-8"))
        python = (SKILL / config["python"]).absolute()
        os.environ.setdefault("RAC_REAPER_RESOURCE", str((SKILL / config["resource"]).resolve()))
        if "--bound" not in args:
            return subprocess.call([str(python), str(Path(__file__).resolve()), "--bound", *args])
    elif "--bound" not in args:
        raise RuntimeError("Toolkit is not installed; run scripts/install.py first")
    if args[0] == "--bound":
        args.pop(0)
    if not args:
        raise ValueError("Unknown command or invalid arguments; use --help")
    command, *rest = args
    if command == "python":
        return subprocess.call([sys.executable, *rest])
    if command in ("rac", "doctor"):
        return subprocess.call([sys.executable, "-m", "rac", *(["doctor"] if command == "doctor" else []), *rest])
    if command == "compose" and len(rest) == 2:
        print(json.dumps({"ok": True, "script": compose(*rest)}))
        return 0
    if command == "templates" and len(rest) == 1:
        from rac.resources import export_resources

        target = Path(rest[0]).expanduser()
        if target.exists() or target.is_symlink():
            raise FileExistsError(target)
        export_resources(target)
        shutil.copytree(SKILL / "assets", target / "coding")
        print(json.dumps({"ok": True, "directory": str(target.resolve())}))
        return 0
    raise ValueError("Unknown command or invalid arguments; use --help")


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, ValueError, RuntimeError, SyntaxError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}), file=sys.stderr)
        raise SystemExit(1)
