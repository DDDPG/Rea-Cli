#!/usr/bin/env python3
from __future__ import annotations
import argparse, hashlib, json, os, shutil, subprocess, sys, venv
from pathlib import Path

BUNDLE = Path(__file__).resolve().parents[1]
LOCATIONS = {"claude": ".claude", "codex": ".agents", "qwen": ".qwen"}
inventory = lambda root: {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"}

def install(project, harnesses, source=None, wheels=None, runtime_python=None):
    dedup = list(dict.fromkeys(harnesses))
    if not dedup or any(h not in LOCATIONS for h in dedup): raise ValueError(f"Unsupported or empty harnesses: {harnesses!r}")
    project, bundle_res = Path(project).expanduser().resolve(), BUNDLE.resolve()
    if project == bundle_res or bundle_res in project.parents: raise ValueError(f"Refusing to install inside skill bundle directory: {project}")
    project.mkdir(parents=True, exist_ok=True)
    targets, state = [project / LOCATIONS[h] / "skills/reaper-agent-cli" for h in dedup], project / ".reacli-toolkit"
    for p in [state, *targets]:
        if p.exists() or p.is_symlink(): raise FileExistsError(f"Refusing to overwrite {p}; choose a fresh project or remove the prior toolkit explicitly")
    if source:
        source = Path(source).expanduser().resolve()
        if any(not (source / "packages" / pkg / "pyproject.toml").is_file() for pkg in ("reaper-parser", "reacli")): raise ValueError(f"Not an ecosystem source checkout: {source}")
    selected = []
    if wheels:
        wheels = Path(wheels).expanduser().resolve()
        for n in ("reaper_parser", "reacli"):
            if len(found := list(wheels.rglob(n + "-*.whl"))) != 1: raise ValueError(f"Expected exactly one {n} wheel")
            selected.append(str(found[0]))
    created = []; state.mkdir()
    try:
        if runtime_python:
            python = Path(os.path.abspath(Path(runtime_python).expanduser()))
            if not python.is_file(): raise ValueError(f"Python not found: {python}")
        else:
            venv.EnvBuilder(with_pip=True).create(state / "venv")
            python = state / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            pkgs = [str(source / "packages/reaper-parser"), str(source / "packages/reacli") + "[audio]"] if source else [*selected, "numpy>=1.24", "soundfile>=0.12"]
            with (state / "install.log").open("w", encoding="utf-8") as log:
                subprocess.run([str(python), "-m", "pip", "install", *pkgs], stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, check=True, timeout=600)
        probe = subprocess.run([str(python), "-m", "rac", "doctor", "--profile", "offline", "--json"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=30)
        doctor = json.loads(probe.stdout)
        if probe.returncode or not doctor.get("ok"): raise RuntimeError(f"Offline doctor failed: {doctor}")
        subprocess.run([str(python), "-c", "import numpy, soundfile, reaper_parser"], stdin=subprocess.DEVNULL, check=True, timeout=30)
        versions = {}
        for h, target in zip(dedup, targets):
            if exe := shutil.which("claude" if h == "claude" else h):
                try: r = subprocess.run([exe, "--version"], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=15); versions[h] = {"available": r.returncode == 0, "version": r.stdout.strip()}
                except subprocess.TimeoutExpired: versions[h] = {"available": False, "reason": "version_probe_timeout"}
            else: versions[h] = {"available": False, "reason": "not_on_path"}
            target.parent.mkdir(parents=True, exist_ok=True); created.append(target)
            shutil.copytree(BUNDLE, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "runtime.json"))
            (target / "runtime.json").write_text(json.dumps({"python": os.path.relpath(python, target), "resource": os.path.relpath(state / "resource", target)}, indent=2) + "\n", encoding="utf-8")
        report = {"ok": True, "harnesses": versions, "doctor": doctor, "skills": {h: str(t) for h, t in zip(dedup, targets)}, "python": str(python), "source_mode": "checkout" if source else "wheels" if wheels else "existing-runtime", "files": {h: inventory(t) for h, t in zip(dedup, targets)}, "host_checked": False, "permissions_changed": False}
        (state / "installation.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8"); return report
    except BaseException:
        for t in created:
            if t.exists(): shutil.rmtree(t)
        (state / "FAILED").write_text("Installation failed; inspect install.log and rerun in a fresh target.\n", encoding="utf-8"); raise

def main():
    p = argparse.ArgumentParser(); p.add_argument("--project", required=True, type=Path); p.add_argument("--harness", choices=[*LOCATIONS, "all"], default="all")
    m = p.add_mutually_exclusive_group(required=True); m.add_argument("--source", type=Path); m.add_argument("--wheels", type=Path); m.add_argument("--runtime-python", type=Path)
    a = p.parse_args()
    if sys.version_info < (3, 10): p.error("Python 3.10+ required")
    try: res = install(a.project, list(LOCATIONS) if a.harness == "all" else [a.harness], a.source, a.wheels, a.runtime_python)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc: print(json.dumps({"ok": False, "error": str(exc)})); return 1
    print(json.dumps(res, indent=2)); return 0

if __name__ == "__main__": raise SystemExit(main())
