from __future__ import annotations
import argparse, json, math, os, re, shutil, signal, subprocess, time
from dataclasses import dataclass
from pathlib import Path
from rac.runner import platform

REASON_CODES = {"completed", "completed_noop", "lua_error", "save_failed", "timeout", "reaper_crash", "proof_missing", "proof_invalid", "validation_failed", "fatal"}
RETRIABLE = {"timeout", "reaper_crash", "proof_missing"}
REQUIRED_FIELDS = {"status", "reason_code", "duration_ms", "log", "state", "state_hash", "result", "error"}
_reason_known = lambda code: isinstance(code, str) and (code in REASON_CODES or code.startswith("blocked:"))

@dataclass
class Proof:
    run_id: str; status: str; reason_code: str; duration_ms: int; log: list; state: dict
    state_hash: str | None; result: object; error: object; save: object = None
    run_dir: Path | None = None; teardown_killed: bool = False
    ok = property(lambda self: self.status == "ok")
    retriable = property(lambda self: self.reason_code in RETRIABLE)
    def to_dict(self) -> dict: return {"run_id": self.run_id, "status": self.status, "reason_code": self.reason_code, "duration_ms": self.duration_ms, "log": self.log, "state": self.state, "state_hash": self.state_hash, "result": self.result, "save": self.save, "error": self.error, "teardown_killed": self.teardown_killed, "run_dir": str(self.run_dir) if self.run_dir else None}

_err_proof = lambda run_id, reason, duration, msg, *, run_dir=None, retriable=False: Proof(run_id, "error", reason, duration, [], {}, None, None, {"class": "runner", "message": msg, "retriable": retriable}, run_dir=run_dir)

def _alloc_run_id(state_dir: Path, run_root: Path) -> tuple[str, Path]:
    run_root.mkdir(parents=True, exist_ok=True); n = 1
    while True:
        try: (d := run_root / f"r_{n:06d}").mkdir(parents=False); return f"r_{n:06d}", d
        except FileExistsError: n += 1

def _validate_proof(data: dict, *, require_save: bool = False) -> str | None:
    if not isinstance(data, dict): return "proof is not an object"
    if missing := REQUIRED_FIELDS - data.keys(): return f"missing fields: {sorted(missing)}"
    if "save" not in data: return "missing field: save"
    if data.get("status") not in ("ok", "error"): return f"bad status: {data.get('status')}"
    if not _reason_known(data.get("reason_code")): return f"unknown reason_code: {data.get('reason_code')}"
    if (data["status"] == "ok") != (data["reason_code"] in {"completed", "completed_noop"}): return f"status/reason inconsistent: {data['status']}+{data['reason_code']}"
    if isinstance(dur := data.get("duration_ms"), bool) or not isinstance(dur, (int, float)) or not math.isfinite(float(dur)) or dur < 0: return f"bad duration_ms: {dur!r}"
    if not isinstance(data.get("log"), list): return "log is not array"
    if not isinstance(data.get("state"), dict): return "state is not object"
    sh, sv = data.get("state_hash"), data["save"]
    if sh is not None and not (isinstance(sh, str) and re.fullmatch(r"[0-9a-f]{8}", sh)): return f"bad state_hash format: {sh!r}"
    if sv is not None and not isinstance(sv, dict): return "save is neither null nor object"
    if data["status"] == "ok" and isinstance(sv, dict) and sv.get("saved") is False: return "status is ok while save.saved is false"
    if require_save and data["status"] == "ok" and (not isinstance(sv, dict) or sv.get("saved") is not True): return "save_as requested yet proof did not record saved=true"
    return None

def _kill_proc(proc: subprocess.Popen) -> None:
    try: os.killpg(proc.pid, signal.SIGKILL); proc.wait(timeout=2)
    except (ProcessLookupError, subprocess.TimeoutExpired): pass

def run(project: str | Path, script: str | Path, *, timeout: float = 60, save_as: str | Path | None = None, expect_state_hash: str | None = None, run_root: str | Path = "runs", state_dir: str | Path = ".state", reaper_bin: str | None = None, kill_grace: float = 5.0, resource: str | Path | None = None) -> Proof:
    try:
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)): raise TypeError(f"timeout must be a finite positive number, got {timeout!r}")
        if isinstance(kill_grace, bool) or not isinstance(kill_grace, (int, float)): raise TypeError(f"kill_grace must be a finite nonnegative number, got {kill_grace!r}")
        timeout, kill_grace = float(timeout), float(kill_grace)
        if not math.isfinite(timeout) or timeout <= 0: raise ValueError("timeout must be positive and finite")
        if not math.isfinite(kill_grace) or kill_grace < 0: raise ValueError("kill_grace must be nonnegative and finite")
        return _run_impl(project, script, timeout=timeout, save_as=save_as, expect_state_hash=expect_state_hash, run_root=run_root, state_dir=state_dir, reaper_bin=reaper_bin, kill_grace=kill_grace, resource=resource)
    except Exception as e: return _err_proof("r_unknown", "fatal", 0, str(e))

def _run_impl(project: str | Path, script: str | Path, *, timeout: float = 60, save_as: str | Path | None = None, expect_state_hash: str | None = None, run_root: str | Path = "runs", state_dir: str | Path = ".state", reaper_bin: str | None = None, kill_grace: float = 5.0, resource: str | Path | None = None) -> Proof:
    from rac.environment import resolve_executable
    project, script = Path(project).expanduser().resolve(), Path(script).expanduser().resolve()
    if not project.is_file(): raise FileNotFoundError(f"Project file not found: {project}")
    if not script.is_file(): raise FileNotFoundError(f"Script file not found: {script}")
    save_as = Path(save_as).expanduser().resolve() if save_as else None
    bin_path, res = resolve_executable(platform.find_reaper(reaper_bin)), platform.resource_dir(resource)
    if res is not None: platform.ensure_resource(res)
    cmd = platform.build_command(bin_path, "-nosplash", "-ignoreerrors", str(project), str(script), resource=res)
    run_id, run_dir = _alloc_run_id(Path(state_dir).expanduser().resolve(), Path(run_root).expanduser().resolve())
    shutil.copy(project, run_dir / "input.rpp"); shutil.copy(script, run_dir / "script.lua")
    env = {**{k: v for k, v in os.environ.items() if k not in {"RAC_SAVE_AS", "RAC_EXPECT_STATE_HASH"}}, "RAC_RUN_DIR": str(run_dir)}
    pre_stat = None
    if save_as:
        env["RAC_SAVE_AS"] = str(save_as)
        if save_as.exists(): st = save_as.stat(); pre_stat = (st.st_mtime_ns, st.st_size)
    if expect_state_hash: env["RAC_EXPECT_STATE_HASH"] = expect_state_hash
    t0 = time.monotonic()
    with open(run_dir / "stdout.log", "w") as out_f, open(run_dir / "stderr.log", "w") as err_f: proc = subprocess.Popen(cmd, stdout=out_f, stderr=err_f, env=env, start_new_session=True)
    proof_path, reason, teardown_killed = run_dir / "proof.json", None, False
    while not proof_path.exists():
        if (rc := proc.poll()) is not None: reason = "reaper_crash" if rc != 0 else "proof_missing"; break
        if time.monotonic() - t0 > timeout: reason = "timeout"; _kill_proc(proc); break
        time.sleep(0.2)
    if reason is None:
        t_exit = time.monotonic()
        while proc.poll() is None and time.monotonic() - t_exit < kill_grace: time.sleep(0.2)
        if proc.poll() is None: teardown_killed = True; _kill_proc(proc)
    duration, stale = int((time.monotonic() - t0) * 1000), False
    if save_as and save_as.exists():
        st = save_as.stat()
        if pre_stat and pre_stat == (st.st_mtime_ns, st.st_size): stale = True; (run_dir / "output.rpp.STALE_WARNING").write_text("save_as existed before run with identical mtime+size; output may be stale (script did not save)\n", encoding="utf-8")
        else: shutil.copy(save_as, run_dir / "output.rpp")
    if reason is not None: return _err_proof(run_id, reason, duration, reason, run_dir=run_dir, retriable=reason in RETRIABLE)
    try: data = json.loads(proof_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as e: return _err_proof(run_id, "proof_invalid", duration, f"proof parse failed: {e}", run_dir=run_dir)
    if invalid := _validate_proof(data, require_save=bool(save_as)): return _err_proof(run_id, "proof_invalid", duration, invalid, run_dir=run_dir)
    if stale or (save_as and data["status"] == "ok" and not save_as.is_file()):
        return Proof(run_id, "error", "save_failed", int(data.get("duration_ms", duration)), data["log"], data["state"], data.get("state_hash"), data.get("result"), {"class": "runner", "message": "save_as output missing or unchanged", "retriable": False}, data.get("save"), run_dir, teardown_killed)
    return Proof(run_id, data["status"], data["reason_code"], int(data.get("duration_ms", duration)), data["log"], data["state"], data.get("state_hash"), data.get("result"), data.get("error"), data.get("save"), run_dir, teardown_killed)

def main():
    p = argparse.ArgumentParser(prog="rac.runner")
    for fl, kw in (("--project", {"required": True}), ("--script", {"required": True}), ("--save-as", {}), ("--timeout", {"type": float, "default": 60}), ("--reaper-bin", {}), ("--resource", {}), ("--run-root", {"default": "runs"}), ("--state-dir", {"default": ".state"})): p.add_argument(fl, **kw)
    a = p.parse_args(); pr = run(a.project, a.script, timeout=a.timeout, save_as=a.save_as, run_root=a.run_root, state_dir=a.state_dir, reaper_bin=a.reaper_bin, resource=a.resource)
    print(json.dumps(pr.to_dict(), ensure_ascii=False)); raise SystemExit(0 if pr.ok else (3 if pr.retriable else 2))

if __name__ == "__main__": main()
