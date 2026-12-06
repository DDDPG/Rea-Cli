from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil, subprocess, threading
from rac.runner import platform
from .runner import Proof, run

IS_MAC, IS_LINUX = platform.IS_MAC, platform.IS_LINUX
PLUGIN_CACHE_FILES = ["reaper.ini", "reaper-vstplugins_arm64.ini", "reaper-vstplugins64.ini", "reaper-jsfx.ini", "reaper-clap-macos-aarch64.ini", "reaper-fxtags.ini"]
MAX_WORKERS, MAX_JOBS = 32, 256

def _reject_tree_symlinks(root: Path, label: str) -> None:
    if bad := next((p for p in root.rglob("*") if p.is_symlink()), None): raise ValueError(f"{label} contains a symlink: {bad}")

def _resource_seed(seed_dir: str | Path | None, *destinations: Path) -> Path | None:
    if not seed_dir: return None
    if not (seed := Path(seed_dir).expanduser().resolve()).is_dir(): raise FileNotFoundError(f"REAPER seed resource directory not found: {seed}")
    if any(seed == (t := d.resolve()) or seed in t.parents or t in seed.parents for d in destinations): raise ValueError("REAPER seed resource directory and worker directory must not overlap")
    return seed

class PoolBlocked(Exception):
    def __init__(self, reason: str): self.reason = reason; super().__init__(reason)

def make_worker(worker_dir: str | Path, *, source_app: str = "/Applications/REAPER.app", seed_config_dir: str | Path | None = None, force_rebuild: bool = False, seed_resource_dir: str | Path | None = None, copy_app: bool = False) -> Path:
    raw_w = Path(worker_dir).expanduser()
    if platform.IS_LINUX:
        w = raw_w.resolve(); res = w / "resource"; seed = _resource_seed(seed_resource_dir or seed_config_dir, w, res)
        if raw_w.is_symlink() or res.is_symlink(): raise ValueError("REAPER worker/resource directory must not be a symlink")
        if seed is not None: _reject_tree_symlinks(seed, "REAPER seed resource directory")
        if res.exists():
            _reject_tree_symlinks(res, "REAPER worker resource directory")
            if force_rebuild: shutil.rmtree(res)
        if not res.exists(): w.mkdir(parents=True, exist_ok=True); shutil.copytree(seed, res) if seed is not None else res.mkdir(parents=True, exist_ok=True)
        platform.ensure_resource(res); return res
    if not platform.IS_MAC: raise PoolBlocked("blocked:unsupported_platform")
    seed = _resource_seed(seed_resource_dir, raw_w)
    if seed_config_dir and seed is None: _resource_seed(seed_config_dir, raw_w)
    if raw_w.is_symlink(): raise ValueError("REAPER worker directory must not be a symlink")
    w = raw_w.resolve()
    if seed is not None: _reject_tree_symlinks(seed, "REAPER seed resource directory")
    if not (bin_path := Path(source_app).expanduser().resolve() / "Contents/MacOS/REAPER").is_file(): raise FileNotFoundError(f"REAPER app binary not found: {bin_path}")
    if force_rebuild and w.exists():
        for ex in list(w.iterdir()):
            if not copy_app and ex.name.casefold() == "reaper.app": continue
            ex.unlink() if (ex.is_symlink() or ex.is_file()) else shutil.rmtree(ex) if ex.is_dir() else None
    w.mkdir(parents=True, exist_ok=True)
    if copy_app:
        source, app, bin_path = bin_path.parents[2], w / "REAPER.app", w / "REAPER.app/Contents/MacOS/REAPER"
        if app.exists() and (force_rebuild or not bin_path.exists()): shutil.rmtree(app)
        if not bin_path.exists():
            try: shutil.copytree(source, app, symlinks=True); subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True, capture_output=True)
            except Exception:
                if app.exists(): shutil.rmtree(app)
                raise
    if seed is not None:
        for src in seed.iterdir():
            if src.name.casefold() != "reaper.app": shutil.copytree(src, w / src.name, dirs_exist_ok=True) if src.is_dir() else shutil.copy2(src, w / src.name)
    elif seed_config_dir:
        for f in PLUGIN_CACHE_FILES:
            if (src := Path(seed_config_dir).expanduser() / f).exists():
                if src.is_symlink(): raise ValueError(f"REAPER seed cache must not be a symlink: {src}")
                shutil.copy(src, w / f)
    platform.ensure_resource(w); return bin_path

class Pool:
    def __init__(self, workers_root: str | Path, n_workers: int = 2, *, source_app: str = "/Applications/REAPER.app", seed_config_dir: str | Path | None = None, seed_resource_dir: str | Path | None = None, copy_app: bool = False):
        if isinstance(n_workers, bool) or not isinstance(n_workers, int) or n_workers < 1: raise ValueError("n_workers must be a positive integer")
        if n_workers > MAX_WORKERS: raise ValueError(f"n_workers must be at most {MAX_WORKERS}")
        self.workers_root = Path(workers_root).expanduser().resolve(); self.source_app, self.seed_config_dir, self.seed_resource_dir, self.copy_app = source_app, seed_config_dir, seed_resource_dir, copy_app
        self._lock = threading.Lock(); self._cond = threading.Condition(self._lock); self._broken: set[int] = set()
        self._free: list[tuple[int, str, str | None]] = [(i, *self._build(i, False)) for i in range(n_workers)]
    def _build(self, idx: int, rebuild: bool) -> tuple[str, str | None]:
        made = make_worker(self.workers_root / f"w{idx}", source_app=self.source_app, seed_config_dir=self.seed_config_dir, seed_resource_dir=self.seed_resource_dir, copy_app=self.copy_app, force_rebuild=rebuild)
        return (platform.find_reaper(), str(made)) if platform.IS_LINUX else (str(made), str(self.workers_root / f"w{idx}"))
    _rebuild = lambda self, worker_idx: self._build(worker_idx, True)
    def _checkout(self) -> tuple[int, str, str | None]:
        with self._cond:
            while not self._free: self._cond.wait(timeout=0.2)
            widx, b, res = self._free.pop(0)
        if widx in self._broken:
            b, res = self._rebuild(widx)
            with self._lock: self._broken.discard(widx)
        return widx, b, res
    def _checkin(self, w: tuple[int, str, str | None]):
        with self._cond: self._free.append(w); self._cond.notify()
    def map(self, jobs: list[dict], *, timeout: float = 120, run_root: str = "runs", state_dir: str = ".state") -> list[Proof]:
        if not isinstance(jobs, list): raise PoolBlocked("blocked:invalid_jobs")
        if len(jobs) > MAX_JOBS: raise PoolBlocked(f"blocked:too_many_jobs (maximum {MAX_JOBS})")
        if any(not isinstance(j, dict) or not j.get("project") or not j.get("script") for j in jobs): raise PoolBlocked("blocked:invalid_job")
        inputs = {str(Path(j[k]).expanduser().resolve()) for j in jobs for k in ("project", "script")}; outs = [str(Path(j["save_as"]).expanduser().resolve()) for j in jobs if j.get("save_as")]
        if len(outs) != len(set(outs)) or (set(outs) & inputs): raise PoolBlocked("blocked:output_conflict")
        if not jobs: return []
        results: list[Proof | None] = [None] * len(jobs)
        fatal = lambda m: Proof("r_unknown", "error", "fatal", 0, [], {}, None, None, {"class": "pool", "message": m, "retriable": False})
        def work(i, job):
            try: widx, b, res = self._checkout()
            except Exception as e: results[i] = fatal(str(e)); return
            try:
                kw = dict(timeout=timeout, save_as=job.get("save_as"), run_root=run_root, state_dir=state_dir); proof = run(job["project"], job["script"], reaper_bin=b, resource=res, **kw)
                if proof.reason_code in ("reaper_crash", "proof_missing"):
                    with self._lock: self._broken.add(widx)
                    b, res = self._rebuild(widx)
                    with self._lock: self._broken.discard(widx)
                    proof = run(job["project"], job["script"], reaper_bin=b, resource=res, **kw)
                results[i] = proof
            except Exception as e: results[i] = fatal(str(e))
            finally: self._checkin((widx, b, res))
        with ThreadPoolExecutor(max_workers=min(len(self._free), len(jobs)), thread_name_prefix="reacli-pool") as ex:
            for fut in [ex.submit(work, i, j) for i, j in enumerate(jobs)]: fut.result()
        return results
