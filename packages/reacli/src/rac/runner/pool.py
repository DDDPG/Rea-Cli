from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import subprocess
import threading

from rac.runner import platform
from .runner import Proof, run

IS_MAC = platform.IS_MAC
IS_LINUX = platform.IS_LINUX

PLUGIN_CACHE_FILES = [
    "reaper.ini",
    "reaper-vstplugins_arm64.ini",
    "reaper-vstplugins64.ini",
    "reaper-jsfx.ini",
    "reaper-clap-macos-aarch64.ini",
    "reaper-fxtags.ini",
]
MAX_WORKERS = 32
MAX_JOBS = 256


def _reject_tree_symlinks(root: Path, label: str) -> None:
    for path in root.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"{label} contains a symlink: {path}")


def _resource_seed(seed_dir: str | Path | None, *destinations: Path) -> Path | None:
    if not seed_dir:
        return None
    seed = Path(seed_dir).expanduser().resolve()
    if not seed.is_dir():
        raise FileNotFoundError(f"REAPER seed resource directory not found: {seed}")
    for destination in destinations:
        target = destination.resolve()
        if seed == target or seed in target.parents or target in seed.parents:
            raise ValueError("REAPER seed resource directory and worker directory must not overlap")
    return seed


def _make_worker_linux(worker_dir: Path, *, seed_resource_dir: str | Path | None, force_rebuild: bool) -> Path:
    raw_worker_dir = Path(worker_dir).expanduser()
    worker_dir = raw_worker_dir.resolve()
    res = worker_dir / "resource"
    seed = _resource_seed(seed_resource_dir, worker_dir, res)
    if raw_worker_dir.is_symlink() or res.is_symlink():
        raise ValueError("REAPER worker/resource directory must not be a symlink")
    if seed is not None:
        _reject_tree_symlinks(seed, "REAPER seed resource directory")
    if res.exists():
        _reject_tree_symlinks(res, "REAPER worker resource directory")
    if res.exists() and force_rebuild:
        shutil.rmtree(res)
    if not res.exists():
        worker_dir.mkdir(parents=True, exist_ok=True)
        if seed is not None:
            shutil.copytree(seed, res)
        else:
            res.mkdir(parents=True, exist_ok=True)
    platform.ensure_resource(res)
    return res


class PoolBlocked(Exception):
    def __init__(self, reason: str):
        self.reason = reason
        super().__init__(reason)


def make_worker(
    worker_dir: str | Path,
    *,
    source_app: str = "/Applications/REAPER.app",
    seed_config_dir: str | Path | None = None,
    force_rebuild: bool = False,
    seed_resource_dir: str | Path | None = None,
    copy_app: bool = False,
) -> Path:
    if platform.IS_LINUX:
        return _make_worker_linux(
            Path(worker_dir),
            seed_resource_dir=seed_resource_dir or seed_config_dir,
            force_rebuild=force_rebuild,
        )
    if not platform.IS_MAC:
        raise PoolBlocked("blocked:unsupported_platform")
    raw_worker_dir = Path(worker_dir).expanduser()
    seed = _resource_seed(seed_resource_dir, raw_worker_dir)
    if seed_config_dir and seed is None:
        _resource_seed(seed_config_dir, raw_worker_dir)
    if raw_worker_dir.is_symlink():
        raise ValueError("REAPER worker directory must not be a symlink")
    worker_dir = raw_worker_dir.resolve()
    if seed is not None:
        _reject_tree_symlinks(seed, "REAPER seed resource directory")
    source = Path(source_app).expanduser().resolve()
    bin_path = source / "Contents" / "MacOS" / "REAPER"
    if not bin_path.is_file():
        raise FileNotFoundError(f"REAPER app binary not found: {bin_path}")
    if force_rebuild and worker_dir.exists():
        for existing in list(worker_dir.iterdir()):
            if not copy_app and existing.name.casefold() == "reaper.app":
                continue
            if existing.is_symlink() or existing.is_file():
                existing.unlink()
            elif existing.is_dir():
                shutil.rmtree(existing)
    worker_dir.mkdir(parents=True, exist_ok=True)
    if copy_app:
        app = worker_dir / "REAPER.app"
        bin_path = app / "Contents" / "MacOS" / "REAPER"
        if app.exists() and (force_rebuild or not bin_path.exists()):
            shutil.rmtree(app)
        if not bin_path.exists():
            try:
                shutil.copytree(source, app, symlinks=True)
                subprocess.run(["codesign", "--force", "--deep", "--sign", "-", str(app)], check=True, capture_output=True)
            except Exception:
                if app.exists():
                    shutil.rmtree(app)
                raise
    if seed is not None:
        for src in seed.iterdir():
            if src.name.casefold() == "reaper.app":
                continue
            dst = worker_dir / src.name
            if src.is_dir():
                shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                shutil.copy2(src, dst)
    elif seed_config_dir:
        for f in PLUGIN_CACHE_FILES:
            src = Path(seed_config_dir).expanduser() / f
            dst = worker_dir / f
            if src.exists():
                if src.is_symlink():
                    raise ValueError(f"REAPER seed cache must not be a symlink: {src}")
                shutil.copy(src, dst)
    platform.ensure_resource(worker_dir)
    return bin_path


class Pool:
    def __init__(
        self,
        workers_root: str | Path,
        n_workers: int = 2,
        *,
        source_app: str = "/Applications/REAPER.app",
        seed_config_dir: str | Path | None = None,
        seed_resource_dir: str | Path | None = None,
        copy_app: bool = False,
    ):
        if isinstance(n_workers, bool) or not isinstance(n_workers, int) or n_workers < 1:
            raise ValueError("n_workers must be a positive integer")
        if n_workers > MAX_WORKERS:
            raise ValueError(f"n_workers must be at most {MAX_WORKERS}")
        self.workers_root = Path(workers_root).expanduser().resolve()
        self.source_app = source_app
        self.seed_config_dir = seed_config_dir
        self.seed_resource_dir = seed_resource_dir
        self.copy_app = copy_app
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._free: list[tuple[int, str, str | None]] = []
        self._broken: set[int] = set()
        for i in range(n_workers):
            made = make_worker(
                self.workers_root / f"w{i}",
                source_app=source_app,
                seed_config_dir=seed_config_dir,
                seed_resource_dir=seed_resource_dir,
                copy_app=copy_app,
            )
            if platform.IS_LINUX:
                self._free.append((i, platform.find_reaper(), str(made)))
            else:
                self._free.append((i, str(made), str(self.workers_root / f"w{i}")))

    def _checkout(self) -> tuple[int, str, str | None]:
        with self._cond:
            while not self._free:
                self._cond.wait(timeout=0.2)
            widx, b, res = self._free.pop(0)
        if widx in self._broken:
            b, res = self._rebuild(widx)
            with self._lock:
                self._broken.discard(widx)
        return widx, b, res

    def _checkin(self, w: tuple[int, str, str | None]):
        with self._cond:
            self._free.append(w)
            self._cond.notify()

    def _rebuild(self, worker_idx: int) -> tuple[str, str | None]:
        made = make_worker(
            self.workers_root / f"w{worker_idx}",
            source_app=self.source_app,
            seed_config_dir=self.seed_config_dir,
            seed_resource_dir=self.seed_resource_dir,
            copy_app=self.copy_app,
            force_rebuild=True,
        )
        if platform.IS_LINUX:
            return platform.find_reaper(), str(made)
        return str(made), str(self.workers_root / f"w{worker_idx}")

    def map(self, jobs: list[dict], *, timeout: float = 120, run_root: str = "runs", state_dir: str = ".state") -> list[Proof]:
        if not isinstance(jobs, list):
            raise PoolBlocked("blocked:invalid_jobs")
        if len(jobs) > MAX_JOBS:
            raise PoolBlocked(f"blocked:too_many_jobs (maximum {MAX_JOBS})")
        for job in jobs:
            if not isinstance(job, dict) or not job.get("project") or not job.get("script"):
                raise PoolBlocked("blocked:invalid_job")
        inputs = {str(Path(j["project"]).expanduser().resolve()) for j in jobs} | {
            str(Path(j["script"]).expanduser().resolve()) for j in jobs
        }
        outs = [str(Path(j["save_as"]).expanduser().resolve()) for j in jobs if j.get("save_as")]
        if len(outs) != len(set(outs)) or (set(outs) & inputs):
            raise PoolBlocked("blocked:output_conflict")
        if not jobs:
            return []
        results: list[Proof | None] = [None] * len(jobs)

        def work(i, job):
            try:
                widx, b, res = self._checkout()
            except Exception as e:
                results[i] = Proof(
                    run_id="r_unknown",
                    status="error",
                    reason_code="fatal",
                    duration_ms=0,
                    log=[],
                    state={},
                    state_hash=None,
                    result=None,
                    error={"class": "pool", "message": str(e), "retriable": False},
                )
                return
            try:
                proof = run(
                    job["project"],
                    job["script"],
                    timeout=timeout,
                    save_as=job.get("save_as"),
                    reaper_bin=b,
                    resource=res,
                    run_root=run_root,
                    state_dir=state_dir,
                )
                if proof.reason_code in ("reaper_crash", "proof_missing"):
                    with self._lock:
                        self._broken.add(widx)
                    b, res = self._rebuild(widx)
                    with self._lock:
                        self._broken.discard(widx)
                    proof = run(
                        job["project"],
                        job["script"],
                        timeout=timeout,
                        save_as=job.get("save_as"),
                        reaper_bin=b,
                        resource=res,
                        run_root=run_root,
                        state_dir=state_dir,
                    )
                results[i] = proof
            except Exception as e:
                results[i] = Proof(
                    run_id="r_unknown",
                    status="error",
                    reason_code="fatal",
                    duration_ms=0,
                    log=[],
                    state={},
                    state_hash=None,
                    result=None,
                    error={"class": "pool", "message": str(e), "retriable": False},
                )
            finally:
                self._checkin((widx, b, res))

        with ThreadPoolExecutor(max_workers=min(len(self._free), len(jobs)), thread_name_prefix="reacli-pool") as executor:
            futures = [executor.submit(work, i, j) for i, j in enumerate(jobs)]
            for future in futures:
                future.result()
        return results
