#!/usr/bin/env python3
from __future__ import annotations
import argparse, json, math, re, shutil, sys, tempfile, wave
from pathlib import Path
from rac.environment import EnvironmentError
from rac.rpp import parse; from rac.rpp.parser import RPPParseError; from rac.runner.pool import PoolBlocked

CLI_HELP = "reacli — REAPER project, scripting and audio verification tools\n\nUsage: reacli <command> [options]\n  rpp validate|inspect|diff|get ... | knowledge rpp|api|search ... | check SCRIPT.lua [--headless]\n  run [--project P] [--include F.lua] [--code|--ops ..] | render PROJECT.rpp OUT.wav [--srate N]\n  exec --project P --script S | pool exec --jobs JSON | verify audio FILE --expect K=V | init | doctor\n"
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
def _midi_note_count(src) -> int | None:
    if not hasattr(src, "events"): return None
    n = 0
    for ev in src.events:
        try: n += int(len(ev.values) >= 4 and (int(ev.values[1], 16) & 0xF0) == 0x90 and int(ev.values[3], 16) > 0)
        except ValueError: pass
    return n

def cmd_rpp_inspect(args):
    doc = parse(_req_rpp(args[0])); proj = doc.project
    rkeys = ("RENDER_FILE", "RENDER_PATTERN", "RENDER_SRATE", "RENDER_CHANNELS", "RENDER_BOUNDSFLAG", "RENDER_STARTPOS", "RENDER_ENDPOS", "RENDER_TAILFLAG", "RENDER_TAILMS")
    render_cfg = {k: ln.values for k in rkeys if (ln := doc.root.find_line(k)) and ln.values}
    markers = [{"id": m.values[0] if m.values else "", "pos": float(m.values[1]) if len(m.values) > 1 else 0.0, "name": m.values[2] if len(m.values) > 2 else "", "is_region": (len(m.values) > 3 and m.values[3] in {"1", "3", "5", "9"}), "values": m.values} for m in doc.markers()]
    mfx = [{"tag": fx.plugin.tag if fx.plugin else "", "name": fx.plugin.attrs[0] if fx.plugin and fx.plugin.attrs else "", "bypass": fx.bypass_state, "wet": fx.wet} for fx in (proj.master.fx_chain.fxs if proj.master.fx_chain else [])]
    tracks = []
    for i, tr in enumerate(proj.tracks):
        isb, ms = tr.node.find_line("ISBUS"), tr.node.find_line("MUTESOLO"); fdepth = int(isb.values[1]) if isb and len(isb.values) >= 2 and isb.values[0] != "0" else 0
        tracks.append({"index": i, "guid": tr.guid, "name": tr.name, "volume": tr.volume, "volume_db": round(20 * math.log10(tr.volume), 3) if tr.volume > 0 else -150.0, "pan": tr.pan, "muted": tr.muted, "solo": int(tr.raw("MUTESOLO", 1, "0")), "mutesolo": ms.values if ms else None, "folder_depth": fdepth, "receives": [{"src_track": int(ln.values[0]), "vol": float(ln.values[1]), "pan": float(ln.values[2]), "muted": ln.values[3] != "0"} for ln in tr.receives if len(ln.values) >= 4], "fx": [{"index": fi, "tag": fx.plugin.tag if fx.plugin else "", "name": fx.plugin.attrs[0] if fx.plugin and fx.plugin.attrs else "", "bypass": fx.bypass_state, "wet": fx.wet} for fi, fx in enumerate(tr.fx_chain.fxs)] if tr.fx_chain else [], "envelopes": [{"tag": ch.tag, "points": len(ch.find_lines("PT"))} for ch in tr.node.children if hasattr(ch, "tag") and ch.tag.endswith("ENV")], "items": [{"index": ii, "guid": it.guid, "pos": it.position, "len": it.length, "muted": it.raw("MUTE", 0, "0") != "0", "mute_values": (im.values if (im := it.node.find_line("MUTE")) else None), "fade_in": float(it.raw("FADEIN", 1, "0")), "fade_out": float(it.raw("FADEOUT", 1, "0")), "takes": [{"name": tk.name, "selected": tk.selected, "source_type": tk.source.type if tk.source else None, "file": tk.source.file_path if tk.source else None, "midi_notes": _midi_note_count(tk.source)} for tk in it.takes]} for ii, it in enumerate(tr.items)]})
    sr_ln, tp_ln = doc.root.find_line("SAMPLERATE"), doc.root.find_line("TEMPO")
    return _json_out({"ok": True, "samplerate": int(sr_ln.values[0]) if sr_ln and sr_ln.values else None, "tempo": [float(tp_ln.values[0]), int(tp_ln.values[1]), int(tp_ln.values[2])] if tp_ln and len(tp_ln.values) >= 3 else None, "render": render_cfg, "markers": markers, "master_fx": mfx, "track_count": len(tracks), "tracks": tracks})

def cmd_rpp_diff(args):
    from rac.verify.semantics import semantic_diff
    diff = semantic_diff(parse(_req_rpp(args[0])), parse(_req_rpp(args[1])))
    return _json_out({"ok": not diff, "mode": "semantic", "identical": not diff, "diff": diff[:200], "diff_count": len(diff)}, 0 if not diff else 2)

def cmd_rpp_get(args):
    doc, q = parse(_req_rpp(args[0])), args[1]
    if q == "tracks": return _json_out({"ok": True, "tracks": [{"index": i, "name": (n.values[0] if (n := tr.find_line("NAME")) and n.values else ""), "volume": (v.values[0] if (v := tr.find_line("VOLPAN")) and v.values else None), "items": len(tr.find_chunks("ITEM"))} for i, tr in enumerate(doc.tracks())]})
    if q == "markers": return _json_out({"ok": True, "markers": [{"index": m.values[0] if m.values else "", "pos": m.values[1] if len(m.values) > 1 else "", "name": m.values[2] if len(m.values) > 2 else ""} for m in doc.markers()]})
    if q.startswith(("project:", "/")): return _json_out({"ok": True, "values": line.values if (line := doc.root.find_line(q.split(":", 1)[1] if ":" in q else q[1:])) else None})
    if q.startswith("track:"):
        tracks = doc.tracks()
        if m := re.fullmatch(r"track:(-?\d+):item:(-?\d+):(.+)", q):
            if not (0 <= (ti := int(m.group(1))) < len(tracks)): raise IndexError(f"track index out of range: {ti}")
            if not (0 <= (ii := int(m.group(2))) < len(items := tracks[ti].find_chunks("ITEM"))): raise IndexError(f"item index out of range: {ii}")
            return _json_out({"ok": True, "values": line.values if (line := items[ii].find_line(m.group(3))) else None})
        parts = q.split(":", 2)
        if len(parts) != 3 or not parts[2]: return _json_out({"ok": False, "error": f"invalid track query {q!r}; expected track:N:KEY or track:N:item:M:KEY"}, 4)
        if not (0 <= (idx := int(parts[1])) < len(tracks)): raise IndexError(f"track index out of range: {idx} (count={len(tracks)})")
        return _json_out({"ok": True, "values": line.values if (line := tracks[idx].find_line(parts[2])) else None})
    return _json_out({"ok": False, "error": f"unknown query {q!r}"}, 4)

_bool_or_float = lambda raw: (True, None) if (low := raw.strip().lower()) in ("true", "1", "yes", "") else (False, None) if low in ("false", "0", "no") else (True, float(raw))
def cmd_verify_audio(args):
    from rac.verify import expect_audio; from rac.verify.audio import AudioExpectError
    if not args: raise ValueError("usage: rac verify audio <FILE> [--expect K=V ...]")
    if args[0] in ("-h", "--help", "help"): print("usage: rac verify audio <FILE> [--expect K=V ...]"); return 0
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

def cmd_check(args):
    from rac.luagen import check_api, validate
    p = argparse.ArgumentParser(prog="reacli check"); p.add_argument("script"); p.add_argument("--headless", action="store_true"); a = p.parse_args(args)
    target = Path(a.script).expanduser().resolve()
    try: validate(target, check_reaper_api=False)
    except SyntaxError as exc: return _json_out({"ok": False, "error": str(exc), "issues": [{"code": "syntax_error", "message": str(exc)}]}, 2)
    issues = check_api(target, allow_defer=not a.headless)
    return _json_out({"ok": not issues, "file": str(target), "issues": issues}, 0 if not issues else 2)

def _render_to(rpp, out_wav, *, srate=48000, channels=2, time_range=None, tail=0.0, reaper_bin=None, resource=None, timeout=60.0):
    from rac.media import render as media_render
    with tempfile.TemporaryDirectory(prefix="reacli_rnd_") as td:
        wav_dst = Path(out_wav).expanduser().resolve(); wav_dst.parent.mkdir(parents=True, exist_ok=True)
        mr = media_render(rpp, work_dir=Path(td) / "work", sample_rate=srate, channels=channels, time_range=time_range, tail_seconds=tail, reaper_bin=reaper_bin, resource=resource, timeout=timeout)
        shutil.copy2(mr.path, wav_dst); return {"path": str(wav_dst), "sample_rate": mr.metadata["sample_rate"], "channels": mr.metadata["channels"], "frames": mr.metadata["frames"], "duration": round(mr.metadata["frames"] / mr.metadata["sample_rate"], 4)}
def cmd_render(args):
    from rac.media import MediaError
    p = argparse.ArgumentParser(prog="reacli render"); p.add_argument("project"); p.add_argument("output")
    for fl, kw in (("--srate", {"type": int, "default": 48000}), ("--channels", {"type": int, "default": 2}), ("--start", {"type": float}), ("--end", {"type": float}), ("--tail", {"type": float, "default": 0.0}), ("--timeout", {"type": float, "default": 60.0}), ("--reaper-bin", {}), ("--resource", {})): p.add_argument(fl, **kw)
    a = p.parse_args(args); tr = (a.start, a.end) if (a.start is not None and a.end is not None) else None
    try: return _json_out({"ok": True, **_render_to(a.project, a.output, srate=a.srate, channels=a.channels, time_range=tr, tail=a.tail, reaper_bin=a.reaper_bin, resource=a.resource, timeout=a.timeout)}, 0)
    except MediaError as exc: return _json_out({"ok": False, "code": exc.code, "error": str(exc)}, 2)
def cmd_exec(args):
    from rac.runner import run
    p = argparse.ArgumentParser(prog="reacli exec")
    for fl, kw in (("--project", {"required": True}), ("--script", {"required": True}), ("--save-as", {}), ("--timeout", {"type": float, "default": 60}), ("--reaper-bin", {}), ("--resource", {}), ("--run-root", {"default": "runs"})): p.add_argument(fl, **kw)
    a = p.parse_args(args); pr = run(a.project, a.script, timeout=a.timeout, save_as=a.save_as, reaper_bin=a.reaper_bin, resource=a.resource, run_root=a.run_root)
    return _json_out({k: v for k, v in pr.to_dict().items() if k != "state"}, 0 if pr.ok else (3 if pr.retriable else 2))

def cmd_run(args):
    from rac.luagen import BODY_PAT, generate, validate; from rac.resources import read_text; from rac.runner import run
    p = argparse.ArgumentParser(prog="reacli run")
    for fl, kw in (("--project", {}), ("--include", {"action": "append", "default": []}), ("--code", {}), ("--body", {}), ("--ops", {}), ("--script", {}), ("--save-as", {}), ("--render", {}), ("--srate", {"type": int, "default": 48000}), ("--channels", {"type": int, "default": 2}), ("--timeout", {"type": float, "default": 60}), ("--reaper-bin", {}), ("--resource", {}), ("--run-root", {})): p.add_argument(fl, **kw)
    a = p.parse_args(args)
    if sum(x is not None for x in (a.code, a.body, a.ops, a.script)) != 1: raise ValueError("Supply exactly one of --code, --body, --ops, or --script")
    with tempfile.TemporaryDirectory(prefix="reacli_run_") as tmp:
        tdir = Path(tmp); rroot = Path(a.run_root).expanduser().resolve() if a.run_root else (tdir / "runs")
        proj_in = a.project if (a.project and a.project != "minimal") else str((p_min := tdir / "minimal.rpp", p_min.write_text(read_text("examples/minimal.rpp"), encoding="utf-8"))[0])
        if a.script: scr = Path(a.script).expanduser().resolve(); validate(scr, allow_defer=False)
        elif a.ops: scr = generate({"ops": json.loads(a.ops)}, tdir / "gen.lua")
        else:
            inc = "\n".join(Path(f).expanduser().read_text(encoding="utf-8") for f in a.include); raw = Path(a.body).expanduser().read_text(encoding="utf-8") if a.body else a.code
            wrapped = (inc + "\n" if inc else "") + (raw if re.search(r"local\s+function\s+body\s*\(", raw) else f"local function body()\n{raw}\nend")
            txt, cnt = BODY_PAT.subn(lambda _: wrapped.rstrip(), read_text("lua/entry.lua"))
            if cnt != 1: raise RuntimeError("entry.lua body boundary missing")
            scr = tdir / "composed.lua"; scr.write_text(txt, encoding="utf-8"); validate(scr, allow_defer=False)
        target_rpp = Path(a.save_as).expanduser().resolve() if a.save_as else ((tdir / "staged.rpp") if a.render else None)
        if target_rpp: target_rpp.parent.mkdir(parents=True, exist_ok=True)
        pr = run(proj_in, scr, timeout=a.timeout, save_as=target_rpp, reaper_bin=a.reaper_bin, resource=a.resource, run_root=rroot, state_dir=tdir / "state")
        out = {"ok": pr.ok, "reason_code": pr.reason_code, "result": pr.result, "save": pr.save if a.save_as else None, "error": pr.error, "log": pr.log, "summary": {"tempo": pr.state.get("tempo"), "tracks": pr.state.get("track_count"), "markers": pr.state.get("marker_count"), "regions": pr.state.get("region_count")}}
        if pr.ok and a.render: out["rendered"] = _render_to(target_rpp, a.render, srate=a.srate, channels=a.channels, reaper_bin=a.reaper_bin, resource=a.resource, timeout=a.timeout)
        return _json_out(out, 0 if pr.ok else (3 if pr.retriable else 2))
def cmd_pool_exec(args):
    from rac.runner.pool import MAX_JOBS, Pool
    p = argparse.ArgumentParser(prog="reacli pool exec")
    for fl, kw in (("--jobs", {"required": True}), ("--workers", {"type": int, "default": 2}), ("--timeout", {"type": float, "default": 120}), ("--workers-root", {}), ("--seed-config", {})): p.add_argument(fl, **kw)
    a = p.parse_args(args); jp = Path(a.jobs).expanduser().resolve()
    if jp.stat().st_size > 4 * 1024 * 1024: raise PoolBlocked("blocked:jobs_file_too_large (maximum 4 MiB)")
    if not isinstance(jobs := json.loads(jp.read_text(encoding="utf-8")), list) or len(jobs) > MAX_JOBS: raise PoolBlocked(f"blocked:too_many_jobs (maximum {MAX_JOBS})")
    with tempfile.TemporaryDirectory(prefix="reacli_pool_") as tmp_r: proofs = Pool(a.workers_root or tmp_r, a.workers, seed_config_dir=a.seed_config).map(jobs, timeout=a.timeout)
    failed = [pr for pr in proofs if not pr.ok]
    return _json_out({"ok": not failed, "results": [{**{k: v for k, v in pr.to_dict().items() if k != "state"}, "retriable": pr.retriable} for pr in proofs]}, 0 if not failed else (3 if all(pr.retriable for pr in failed) else 2))
def cmd_knowledge(args):
    from rac.luagen import suggest_api; from rac.resources import read_text; from rac.rpp import schema as rpp_schema
    if not args or args[0] in ("-h", "--help", "help") or "--help" in args or "-h" in args: print("usage: rac knowledge rpp <KEY> | api <FN...> [--compact] | search <QUERY>"); return 0 if args else 4
    domain, rest = args[0], [x for x in args[1:] if x not in ("--compact", "--json")]; compact = "--compact" in args[1:]
    if not rest: print("usage: rac knowledge rpp <KEY> | api <FN...> [--compact] | search <QUERY>", file=sys.stderr); return 4
    if domain == "rpp":
        query = " ".join(rest); all_keys = rpp_schema.load().get("keys", {})
        meta = rpp_schema.key_meta(*query.split(":", 1)) if ":" in query else (rpp_schema.key_meta("track", query) or next((all_keys[k] for k in all_keys if k.split(":", 1)[1].upper() == query.upper()), None))
        if meta: return _json_out({"ok": True, "entry": meta}, 0)
        ql = query.lower(); hits = [{"key": k, "section": v.get("section"), "fields": [f.get("description", "")[:80] for f in v.get("fields", [])[:3]]} for k, v in all_keys.items() if ql in k.lower() or any(ql in (f.get("description") or "").lower() for f in v.get("fields", []))]
        return _json_out({"ok": False, "entry": None, "matches": hits[:8]}, 2)
    if domain == "api":
        funcs = json.loads(read_text("knowledge/api_index.json"))["functions"]; ci = {k.lower(): k for k in funcs}
        if len(rest) == 1 and not compact:
            q = rest[0].removeprefix("reaper."); fn = funcs.get(q) or funcs.get(ci.get(q.lower(), ""))
            return _json_out({"ok": True, "entry": fn}, 0) if fn else _json_out({"ok": False, "entry": None, "suggestions": suggest_api(q)}, 2)
        entries, sugg = {}, {}
        for raw_q in rest:
            q = raw_q.removeprefix("reaper."); fn = funcs.get(q) or funcs.get(ci.get(q.lower(), ""))
            if fn: entries[ci.get(q.lower(), q)] = {"lua_signature": fn.get("lua_signature"), "description": (fn.get("description") or "")[:200]}
            else: sugg[q] = suggest_api(q, 5)
        return _json_out({"ok": not sugg, "entries": entries, "suggestions": sugg}, 0 if not sugg else 2)
    if domain == "search":
        q = " ".join(rest); ql = q.lower(); all_keys = rpp_schema.load().get("keys", {})
        rpp_hits = [{"key": k, "fields": [f.get("description", "")[:80] for f in v.get("fields", [])[:2]]} for k, v in all_keys.items() if ql in k.lower() or any(ql in (f.get("description") or "").lower() for f in v.get("fields", []))][:6]
        return _json_out({"ok": True, "api": suggest_api(q, 8), "rpp": rpp_hits}, 0)
    return _json_out({"ok": False, "error": f"unknown domain {domain}"}, 4)

def cmd_doctor(args):
    import reaper_parser; from rac.environment import doctor
    p = argparse.ArgumentParser(prog="reacli doctor"); p.add_argument("--profile", choices=["offline", "lua", "runner", "full"], default="full"); p.add_argument("--timeout", type=float, default=60)
    for fl in ("--json", "--smoke", "--render"): p.add_argument(fl, action="store_true")
    for fl in ("--reaper-bin", "--resource", "--work-dir"): p.add_argument(fl)
    a = p.parse_args(args)
    if (a.smoke or a.render) and a.profile in {"offline", "lua"}: p.error("--smoke/--render requires --profile runner or full")
    report = doctor(profile=a.profile, reaper_bin=a.reaper_bin, resource=a.resource); report["ecosystem"] = {"parser_version": reaper_parser.__version__, **reaper_parser.schema.load()["meta"]}
    if a.smoke or a.render:
        from rac.smoke import smoke_check
        ck = smoke_check(reaper_bin=a.reaper_bin, seed_resource=a.resource, render=a.render, timeout=a.timeout, work_dir=a.work_dir) if report["ok"] else {"name": "smoke", "status": "skipped", "detail": "Fix prerequisite errors first", "hint": ""}
        report["checks"].append(ck); report["ok"] = report["ok"] and ck["status"] == "ok"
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
        if cmd in ("doctor", "init", "resources", "exec", "run", "render", "check", "knowledge"): return {"doctor": cmd_doctor, "init": cmd_init, "resources": cmd_resources, "exec": cmd_exec, "run": cmd_run, "render": cmd_render, "check": cmd_check, "knowledge": cmd_knowledge}[cmd](args)
        if cmd in {"rpp", "verify", "pool", "media"} and args and (args[0] in ("-h", "--help", "help") or "--help" in args or "-h" in args): print(CLI_HELP); return 0
        if cmd == "media" and args and args[0] == "render": return cmd_render(args[1:])
        if cmd == "rpp":
            if (args[0] if args else "", len(args)) in {("validate", 2), ("inspect", 2), ("diff", 3), ("get", 3)}: return {"validate": cmd_rpp_validate, "inspect": cmd_rpp_inspect, "diff": cmd_rpp_diff, "get": cmd_rpp_get}[args[0]](args[1:])
            print("usage: rac rpp validate|inspect|diff|get ...", file=sys.stderr); return 4
        if cmd == "verify" and args and args[0] == "audio": return cmd_verify_audio(args[1:])
        if cmd == "pool" and args and args[0] == "exec": return cmd_pool_exec(args[1:])
        print(f"unknown command: {cmd}", file=sys.stderr); return 4
    except (EnvironmentError, OSError, PoolBlocked) as e: return _json_out({"ok": False, "error": f"{type(e).__name__}: {e}"}, 4)
    except (RPPParseError, RecursionError, IndexError, KeyError, ValueError, TypeError, SyntaxError) as e: return _json_out({"ok": False, "error": f"{type(e).__name__}: {e}"}, 2)

if __name__ == "__main__": sys.exit(main())
