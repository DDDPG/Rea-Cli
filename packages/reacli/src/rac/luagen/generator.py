from __future__ import annotations
import math, re, subprocess, tempfile
from pathlib import Path
from rac.environment import find_luac
from rac.resources import asset

ENTRY, STDLIB = asset("lua/entry.lua"), asset("lua/stdlib")
BODY_PAT = re.compile(r"local function body\(\).*?\r?\nend(?=\r?\n(?:\r?\nlocal ok, err = pcall\(body\)|local ok, err = pcall\(body\)|-- ={10,}))", re.S)
LUA_INT_MIN, LUA_INT_MAX = -(1 << 63), (1 << 63) - 1
RENDER_INT_KEYS, RENDER_FLOAT_KEYS, RENDER_STR_KEYS = {"bounds", "channels", "srate", "tail_flag", "tail_ms", "dither"}, {"t0", "t1"}, {"output_file", "pattern"}
RENDER_ALL_KEYS = RENDER_INT_KEYS | RENDER_FLOAT_KEYS | RENDER_STR_KEYS

OP_REGISTRY = {
    "track.create": ("track", "create", (int, str)), "track.set_volume_db": ("track", "set_volume_db", (int, float)),
    "track.set_pan": ("track", "set_pan", (int, float)), "track.set_mute": ("track", "set_mute", (int, bool)),
    "track.set_name": ("track", "set_name", (int, str)), "track.set_color": ("track", "set_color", (int, int, int, int)),
    "marker.add": ("marker", "add", (int, float, str)), "marker.add_batch": ("marker", "add_batch", (list,)),
    "marker.add_region": ("marker", "add_region", (int, float, float, str)), "item.insert_media": ("item", "insert_media", (int, str, float)),
    "item.set_position": ("item", "set_position", (int, int, float)), "item.set_length": ("item", "set_length", (int, int, float)),
    "item.set_fade": ("item", "set_fade", (int, int, float, float)), "item.set_mute": ("item", "set_mute", (int, int, bool)),
    "item.split_at": ("item", "split_at", (int, int, float)), "env.set_points_db": ("env", "set_points_db", (int, str, list)),
    "fx.add_by_name": ("fx", "add_by_name", (int, str)), "fx.set_param_normalized": ("fx", "set_param_normalized", (int, int, int, float)),
    "fx.set_enabled": ("fx", "set_enabled", (int, int, bool)), "midi.create_item": ("midi", "create_item", (int, float, float)),
    "midi.insert_note": ("midi", "insert_note", (int, int, int, int, float, float)), "render.set_config": ("render", "set_config", (dict,)),
    "project.set_tempo": ("project", "set_tempo", (float,)), "project.set_notes": ("project", "set_notes", (str,)),
    "routing.create_send": ("routing", "create_send", (int, int)),
}

_is_int = lambda v: isinstance(v, int) and not isinstance(v, bool)
_is_i64 = lambda v: _is_int(v) and LUA_INT_MIN <= v <= LUA_INT_MAX

def _is_fin(v) -> bool:
    try: return not isinstance(v, bool) and isinstance(v, (int, float)) and math.isfinite(float(v))
    except OverflowError: return False

def _lua_literal(v) -> str:
    if v is None: return "nil"
    if isinstance(v, bool): return "true" if v else "false"
    if _is_int(v):
        if not _is_i64(v): raise ValueError("Lua integer arguments must fit signed 64-bit range")
        return repr(v)
    if isinstance(v, float):
        if not math.isfinite(v): raise ValueError("Lua numeric arguments must be finite")
        return repr(v)
    if isinstance(v, str): return '"' + "".join("\\" + c if c in '\\"' else f"\\{ord(c):03d}" if ord(c) < 32 or ord(c) == 127 else c for c in v) + '"'
    if isinstance(v, list): return "{" + ", ".join(_lua_literal(x) for x in v) + "}"
    if isinstance(v, dict):
        for k in v:
            if k is None or (isinstance(k, float) and not math.isfinite(k)): raise ValueError("Lua table keys cannot be nil or non-finite")
        return "{" + ", ".join(f"[{_lua_literal(k)}] = {_lua_literal(val)}" for k, val in v.items()) + "}"
    raise TypeError(f"unsupported arg type: {type(v)}")

def _check_types(op: str, args: list) -> None:
    if not isinstance(args, list): raise TypeError(f"{op}: args must be a list, got {type(args).__name__}")
    expected = OP_REGISTRY[op][2]
    if len(args) != len(expected): raise ValueError(f"{op}: expects {len(expected)} args, got {len(args)}")
    for i, (a, t) in enumerate(zip(args, expected)):
        if t is float:
            if not _is_fin(a):
                if isinstance(a, (int, float)) and not isinstance(a, bool): raise ValueError(f"{op} arg{i}: number must be finite")
                raise TypeError(f"{op} arg{i}: expect float, got {type(a).__name__}")
            if _is_int(a) and not _is_i64(a): raise ValueError(f"{op} arg{i}: integer exceeds 64-bit range")
        elif t is int:
            if not _is_int(a): raise TypeError(f"{op} arg{i}: expect int, got {type(a).__name__}")
            if not _is_i64(a): raise ValueError(f"{op} arg{i}: integer exceeds 64-bit range")
        elif (t is bool and not isinstance(a, bool)) or (t not in (float, int, bool) and not isinstance(a, t)):
            raise TypeError(f"{op} arg{i}: expect {t.__name__}, got {type(a).__name__}")
    if op == "env.set_points_db":
        for i, pt in enumerate(args[2]):
            if not isinstance(pt, list) or len(pt) not in (2, 3): raise ValueError(f"{op} point[{i}]: expect [time, db] or [time, db, shape]")
            if not (_is_fin(pt[0]) and _is_fin(pt[1])): raise TypeError(f"{op} point[{i}]: time and db must be finite numbers")
            if len(pt) == 3 and (not _is_int(pt[2]) or not (0 <= pt[2] <= 5)): raise ValueError(f"{op} point[{i}]: shape must be integer in 0..5")
    elif op == "marker.add_batch":
        for i, mk in enumerate(args[0]):
            if not isinstance(mk, list) or len(mk) != 3: raise ValueError(f"{op} marker[{i}]: expect [index, pos, name]")
            if not _is_i64(mk[0]) or not _is_fin(mk[1]) or not isinstance(mk[2], str): raise TypeError(f"{op} marker[{i}]: expect [64-bit int, finite number, str]")
    elif op == "render.set_config":
        if bad := [k for k in args[0] if not isinstance(k, str) or k not in RENDER_ALL_KEYS]: raise ValueError(f"{op}: unsupported config keys: {bad}")
        for k, val in args[0].items():
            if val is not None and ((k in RENDER_INT_KEYS and not _is_i64(val)) or (k in RENDER_FLOAT_KEYS and not _is_fin(val)) or (k in RENDER_STR_KEYS and not isinstance(val, str))):
                raise TypeError(f"{op}.{k}: invalid type for {val!r}")

def generate(intent: dict, out_path: str | Path | None = None) -> Path:
    if not isinstance(intent, dict): raise TypeError("intent must be a dict")
    ops, raw_modules = intent.get("ops", []), intent.get("modules", [])
    if not isinstance(ops, list) or not isinstance(raw_modules, list): raise TypeError("intent.ops and intent.modules must be lists")
    avail, modules = {p.name[:-4] for p in STDLIB.iterdir() if p.name.endswith(".lua")}, []
    for m in raw_modules:
        if not isinstance(m, str) or m not in avail: raise ValueError("Unknown Lua module; select a bundled stdlib module")
        if m not in modules: modules.append(m)
    for o in ops:
        if not isinstance(o, dict): raise TypeError("each op entry must be a dict")
        if not isinstance((op_name := o.get("op")), str) or op_name not in OP_REGISTRY: raise ValueError(f"op not whitelisted: {op_name}")
        _check_types(op_name, o.get("args", []))
        if (mod := OP_REGISTRY[op_name][0]) not in modules: modules.append(mod)
    lines = []
    for i, o in enumerate(ops):
        mod, fn, _ = OP_REGISTRY[o["op"]]; args = ", ".join(_lua_literal(a) for a in o.get("args", []))
        lines += ["  do", f"  local r_{i} = std_{mod}.{fn}({args}{', ' if args else ''}log)", f'  if not r_{i}.ok then RUN.result = RUN.result or {{}}; RUN.result["op_{i}_error"] = r_{i}.reason; log("error", "op {o["op"]} blocked: " .. tostring(r_{i}.reason)) end', "  end"]
    lines.append("  RUN.result = RUN.result or { ok = true }")
    lib = "\n".join(STDLIB.joinpath(f"{m}.lua").read_text(encoding="utf-8") for m in modules)
    script, count = BODY_PAT.subn(lambda _: (lib + "\n" if lib else "") + "local function body()\n" + "\n".join(lines) + "\nend", ENTRY.read_text(encoding="utf-8"))
    if count != 1: raise RuntimeError("entry.lua body boundary missing")
    created_temp = out_path is None
    if created_temp:
        with tempfile.NamedTemporaryFile(prefix="reacli_", suffix=".lua", delete=False) as s: target = Path(s.name)
    else: target = Path(out_path).expanduser()
    try: target.write_text(script, encoding="utf-8"); validate(target)
    except Exception:
        if created_temp: target.unlink(missing_ok=True)
        raise
    return target

def validate(script: str | Path, *, luac_bin: str | None = None) -> None:
    target = Path(script).expanduser().resolve()
    if not target.is_file(): raise FileNotFoundError(f"Lua script not found: {target}")
    r = subprocess.run([find_luac(luac_bin), "-p", str(target)], capture_output=True, text=True, timeout=15)
    if r.returncode != 0: raise SyntaxError(f"lua syntax error in {script}: {r.stderr.strip()}")
