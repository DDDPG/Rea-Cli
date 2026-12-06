#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, sys, tempfile, wave
from pathlib import Path
from rac.environment import EnvironmentError
from rac.rpp import parse
from rac.rpp.parser import RPPParseError
from rac.runner.pool import PoolBlocked

CLI_HELP = "\n".join([
    "reacli — REAPER project, scripting and audio verification tools", "",
    "Usage: reacli <command> [options]", "",
    "  rpp validate|diff|get ...         Validate, diff or query RPP projects",
    "  knowledge rpp KEY | api NAME      Look up RPP fields or ReaScript APIs",
    "  resources --output DIR            Export Lua templates and a minimal project",
    "  verify audio FILE --expect K=V    Check duration, level, frequency or loudness",
    "  exec --project P --script S       Run a script; optionally --save-as OUTPUT",
    "  pool exec --jobs JSON             Run independent jobs with isolated workers",
    "  init [--resource DIR]             Initialize dedicated REAPER resources",
    "  doctor [--json] [--smoke|--render] Check dependencies and optional live behavior",
    "  --version                         Show the installed version", "",
])

def _json_out(obj, code=0): print(json.dumps(obj, ensure_ascii=False)); return code
def _req_rpp(raw_path: str) -> Path:
    p = Path(raw_path).expanduser()
    if not p.exists(): raise FileNotFoundError(f"RPP file not found: {p}")
    if p.is_dir(): raise IsADirectoryError(f"Expected RPP file, got directory: {p}")
    return p

def cmd_rpp_validate(args):
    f = _req_rpp(args[0])
    try: doc = parse(f)
    except RPPParseError as e: return _json_out({"ok": False, "error": str(e)}, 2)
    return _json_out({"ok": True, "tracks": len(doc.tracks()), "markers": len(doc.markers())})

def cmd_rpp_diff(args):
    from rac.verify.semantics import semantic_diff
    diff = semantic_diff(parse(_req_rpp(args[0])), parse(_req_rpp(args[1])))
    return _json_out({"ok": not diff, "mode": "semantic", "identical": not diff, "diff": diff[:200], "diff_count": len(diff)}, 0 if not diff else 2)

def cmd_rpp_get(args):
    doc, q = parse(_req_rpp(args[0])), args[1]
    if q == "tracks": return _json_out({"ok": True, "tracks": [{"index": i, "name": (n.values[0] if (n := tr.find_line("NAME")) and n.values else ""), "volume": (v.values[0] if (v := tr.find_line("VOLPAN")) and v.values else None), "items": len(tr.find_chunks("ITEM"))} for i, tr in enumerate(doc.tracks())]})
    if q == "markers": return _json_out({"ok": True, "markers": [{"index": m.values[0] if m.values else "", "pos": m.values[1] if len(m.values) > 1 else "", "name": m.values[2] if len(m.values) > 2 else ""} for m in doc.markers()]})
    if q.startswith("track:"):
        parts = q.split(":", 2)
        if len(parts) != 3 or not parts[2]: return _json_out({"ok": False, "error": f"invalid track query {q!r}; expected track:N:KEY"}, 4)
        idx, tracks = int(parts[1]), doc.tracks()
        if idx < 0 or idx >= len(tracks): raise IndexError(f"track index out of range: {idx} (count={len(tracks)})")
        return _json_out({"ok": True, "values": line.values if (line := tracks[idx].find_line(parts[2])) else None})
    return _json_out({"ok": False, "error": f"unknown query {q!r}"}, 4)

_bool_or_float = lambda raw: (True, None) if (low := raw.strip().lower()) in ("true", "1", "yes", "") else (False, None) if low in ("false", "0", "no") else (True, float(raw))

def cmd_verify_audio(args):
    from rac.verify import expect_audio; from rac.verify.audio import AudioExpectError
    if not args: raise ValueError("usage: rac verify audio <FILE> [--expect K=V ...]")
    f, expects = str(Path(args[0]).expanduser()), {}
    for item in (a for a in args[1:] if a != "--expect"):
        if "=" in item: expects.__setitem__(*item.split("=", 1))
        elif item in ("not_silent", "no_clipping"): expects[item] = "true"
        else: raise ValueError(f"Invalid audio expectation {item!r}; expected KEY=VALUE")
    if unknown := set(expects) - {"duration", "tol", "not_silent", "rms_above", "rms_below", "dominant_freq", "freq_tol", "lufs", "lufs_tol", "no_clipping"}: raise ValueError(f"Unknown audio expectations: {sorted(unknown)}")
    try:
        e = expect_audio(f)
        if "duration" in expects: e.duration(float(expects["duration"]), tol=float(expects.get("tol", 0.1)))
        for k, fn in (("not_silent", lambda fl: e.not_silent() if fl is None else e.not_silent(rms_floor=fl)), ("no_clipping", lambda pk: e.no_clipping() if pk is None else e.no_clipping(peak=pk))):
            if k in expects and (bf := _bool_or_float(expects[k]))[0]: fn(bf[1])
        for k, fn in (("rms_above", lambda v: e.rms_above(v)), ("rms_below", lambda v: e.rms_below(v)), ("dominant_freq", lambda v: e.dominant_freq(v, tol=float(expects.get("freq_tol", 10)))), ("lufs", lambda v: e.lufs(v, tol=float(expects.get("lufs_tol", 1.5))))):
            if k in expects: fn(float(expects[k]))
    except (AudioExpectError, wave.Error, EOFError) as ex: return _json_out({"ok": False, "error": str(ex)}, 2)
    return _json_out({"ok": True, "file": f, "rms": round(e.rms, 6), "duration": round(e.frames / e.sr, 3)})

def cmd_exec(args):
    from rac.runner import run
    p = argparse.ArgumentParser(prog="reacli exec")
    for fl, kw in (("--project", {"required": True}), ("--script", {"required": True}), ("--save-as", {}), ("--timeout", {"type": float, "default": 60}), ("--reaper-bin", {}), ("--resource", {}), ("--run-root", {"default": "runs"})): p.add_argument(fl, **kw)
    a = p.parse_args(args); pr = run(a.project, a.script, timeout=a.timeout, save_as=a.save_as, reaper_bin=a.reaper_bin, resource=a.resource, run_root=a.run_root)
    return _json_out({k: v for k, v in pr.to_dict().items() if k != "state"}, 0 if pr.ok else (3 if pr.retriable else 2))

def cmd_pool_exec(args):
    from rac.runner.pool import MAX_JOBS, Pool
    p = argparse.ArgumentParser(prog="reacli pool exec")
    for fl, kw in (("--jobs", {"required": True}), ("--workers", {"type": int, "default": 2}), ("--timeout", {"type": float, "default": 120}), ("--workers-root", {}), ("--seed-config", {})): p.add_argument(fl, **kw)
    a = p.parse_args(args); jp = Path(a.jobs).expanduser().resolve()
    if jp.stat().st_size > 4 * 1024 * 1024: raise PoolBlocked("blocked:jobs_file_too_large (maximum 4 MiB)")
    if not isinstance(jobs := json.loads(jp.read_text(encoding="utf-8")), list) or len(jobs) > MAX_JOBS: raise PoolBlocked(f"blocked:too_many_jobs (maximum {MAX_JOBS})")
    if a.workers_root: proofs = Pool(a.workers_root, a.workers, seed_config_dir=a.seed_config).map(jobs, timeout=a.timeout)
    else:
        with tempfile.TemporaryDirectory(prefix="reacli_pool_") as root: proofs = Pool(root, a.workers, seed_config_dir=a.seed_config).map(jobs, timeout=a.timeout)
    failed = [pr for pr in proofs if not pr.ok]
    return _json_out({"ok": not failed, "results": [{**{k: v for k, v in pr.to_dict().items() if k != "state"}, "retriable": pr.retriable} for pr in proofs]}, 0 if not failed else (3 if all(pr.retriable for pr in failed) else 2))

def cmd_knowledge(args):
    if not args: print("usage: rac knowledge rpp <KEY> | api <fn>", file=sys.stderr); return 4
    domain, query = args[0], " ".join(args[1:])
    if domain == "rpp":
        from rac.rpp import schema as rpp_schema
        meta = rpp_schema.key_meta(*(query.split(":", 1) if ":" in query else ("track", query)))
        return _json_out({"ok": meta is not None, "entry": meta}, 0 if meta else 2)
    if domain == "api":
        from rac.resources import read_text
        fn = json.loads(read_text("knowledge/api_index.json"))["functions"].get(query)
        return _json_out({"ok": fn is not None, "entry": fn}, 0 if fn else 2)
    return _json_out({"ok": False, "error": f"unknown domain {domain}"}, 4)

def cmd_doctor(args):
    import reaper_parser; from rac.environment import doctor
    p = argparse.ArgumentParser(prog="reacli doctor"); p.add_argument("--profile", choices=["offline", "lua", "runner", "full"], default="full")
    for fl in ("--json", "--smoke", "--render"): p.add_argument(fl, action="store_true")
    for fl in ("--reaper-bin", "--resource", "--work-dir"): p.add_argument(fl)
    p.add_argument("--timeout", type=float, default=60); a = p.parse_args(args)
    if (a.smoke or a.render) and a.profile in {"offline", "lua"}: p.error("--smoke/--render requires --profile runner or full")
    report = doctor(profile=a.profile, reaper_bin=a.reaper_bin, resource=a.resource); report["ecosystem"] = {"parser_version": reaper_parser.__version__, **reaper_parser.schema.load()["meta"]}
    if a.smoke or a.render:
        if report["ok"]:
            from rac.smoke import smoke_check
            ck = smoke_check(reaper_bin=a.reaper_bin, seed_resource=a.resource, render=a.render, timeout=a.timeout, work_dir=a.work_dir); report["checks"].append(ck); report["ok"] = ck["status"] == "ok"
        else: report["checks"].append({"name": "smoke", "status": "skipped", "detail": "Fix prerequisite errors first", "hint": ""})
    if a.json: return _json_out(report, 0 if report["ok"] else 4)
    for c in report["checks"]:
        print(f"[{c['status'].upper()}] {c['name']}: {c['detail']}")
        if c.get("hint") and c["status"] != "ok": print(f"  {c['hint']}")
    return 0 if report["ok"] else 4

def cmd_init(args):
    from rac.runner import platform
    p = argparse.ArgumentParser(prog="reacli init"); p.add_argument("--resource"); a = p.parse_args(args)
    if not (platform.IS_LINUX or platform.IS_MAC): raise EnvironmentError("REAPER resource initialization supports Linux and macOS")
    t = platform.ensure_resource(platform.resource_dir(a.resource)); return _json_out({"ok": True, "resource": str(t), "ini": str(t / "reaper.ini")})

def cmd_resources(args):
    from rac.resources import export_resources
    p = argparse.ArgumentParser(prog="reacli resources"); p.add_argument("--output", required=True); return _json_out({"ok": True, "output": str(export_resources(p.parse_args(args).output))})

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"): print(CLI_HELP); return 0 if argv else 4
    if argv[0] in ("--version", "-V"): from rac import __version__; print(f"reacli {__version__} (import rac)"); return 0
    cmd, args = argv[0], argv[1:]
    try:
        if cmd in ("doctor", "init", "resources", "exec", "knowledge"): return {"doctor": cmd_doctor, "init": cmd_init, "resources": cmd_resources, "exec": cmd_exec, "knowledge": cmd_knowledge}[cmd](args)
        if cmd == "rpp":
            if (args[0] if args else "", len(args)) in {("validate", 2), ("diff", 3), ("get", 3)}: return {"validate": cmd_rpp_validate, "diff": cmd_rpp_diff, "get": cmd_rpp_get}[args[0]](args[1:])
            print("usage: rac rpp validate|diff|get ...", file=sys.stderr); return 4
        if cmd == "verify" and args and args[0] == "audio": return cmd_verify_audio(args[1:])
        if cmd == "pool" and args and args[0] == "exec": return cmd_pool_exec(args[1:])
        print(f"unknown command: {cmd}", file=sys.stderr); return 4
    except (EnvironmentError, OSError, PoolBlocked) as e: return _json_out({"ok": False, "error": f"{type(e).__name__}: {e}"}, 4)
    except (RPPParseError, RecursionError, IndexError, KeyError, ValueError, TypeError) as e: return _json_out({"ok": False, "error": f"{type(e).__name__}: {e}"}, 2)

if __name__ == "__main__": sys.exit(main())
