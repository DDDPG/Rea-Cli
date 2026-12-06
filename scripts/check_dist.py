#!/usr/bin/env python3
from __future__ import annotations
import argparse, ast, hashlib, json, stat, tarfile, zipfile
from email.parser import BytesParser
from pathlib import Path, PurePosixPath, PureWindowsPath

FORBIDDEN_PARTS = {"reference", ".git", "__pycache__", ".pytest_cache", ".state", "runs", "workers", "smoke-artifacts", ".DS_Store", "REAPER.app"}
SUPPLEMENTAL_FILES = {"actions_index.json", "api_pitfalls.json", "jsfx_reference.json", "source-manifest.json", "inspect_project.body.lua", "build_inspector.py", "gain_simple.jsfx", "delay_basic.jsfx", "midi_monitor.jsfx"}
RUNTIME_SUFFIXES = {".py", ".lua", ".json", ".ini", ".rpp", ".typed"}
_is_excluded_rel = lambda p: bool(FORBIDDEN_PARTS.intersection(p.parts) or any(pt.startswith((".venv", ".env")) for pt in p.parts) or p.name in SUPPLEMENTAL_FILES or p.suffix in {".pyc", ".pyo"})

def check_members(names: list[str]) -> None:
    if len(names) != len(set(names)): raise ValueError("Duplicate archive members")
    for n in names:
        p, wp = PurePosixPath(n), PureWindowsPath(n)
        if p.anchor or wp.anchor or ".." in p.parts or ".." in wp.parts or "\\" in n: raise ValueError(f"Unsafe archive path: {n}")
        if _is_excluded_rel(p): raise ValueError(f"Excluded payload in archive: {n}")

def source_version(root: Path) -> str:
    for node in ast.parse((root / "src/rac/__init__.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets) and isinstance(v := ast.literal_eval(node.value), str): return v
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "__version__" and node.value is not None and isinstance(v := ast.literal_eval(node.value), str): return v
    raise ValueError("src/rac/__init__.py must define a literal __version__")

def check_metadata(content: bytes, version: str) -> None:
    m = BytesParser().parsebytes(content)
    if m["Name"] != "reacli" or m["Version"] != version: raise ValueError(f"Metadata mismatch: {m['Name']} {m['Version']}; expected reacli {version}")

def check_dist(directory: Path, root: Path) -> dict:
    wheels, sdists = sorted(directory.glob("*.whl")), sorted(directory.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1: raise ValueError("Expected exactly one wheel and one sdist; use a fresh output directory")
    version, runtime, src_root = source_version(root), {}, root / "src"
    for f in (src_root / "rac").rglob("*"):
        if _is_excluded_rel(rel := PurePosixPath(f.relative_to(src_root).as_posix())): continue
        if f.is_symlink(): raise ValueError(f"Runtime source contains symlink: {f}")
        if f.is_file() and f.suffix in RUNTIME_SUFFIXES: runtime[rel.as_posix()] = f.read_bytes()
    if not runtime: raise ValueError("No runtime files found in source checkout")
    wheel, sdist = wheels[0], sdists[0]
    if wheel.name != f"reacli-{version}-py3-none-any.whl" or sdist.name != f"reacli-{version}.tar.gz": raise ValueError("Distribution filenames do not match the source version/platform-independent package")
    with zipfile.ZipFile(wheel) as arc:
        check_members(arc.namelist())
        if any((mf := stat.S_IFMT(i.external_attr >> 16)) and mf not in (stat.S_IFREG, stat.S_IFDIR) for i in arc.infolist()): raise ValueError("Wheel contains links or special files")
        pfx = f"reacli-{version}.dist-info/"; check_metadata(arc.read(pfx + "METADATA"), version)
        if {n for n in arc.namelist() if n.startswith("rac/") and not n.endswith("/")} != set(runtime): raise ValueError("Wheel runtime file set differs from source checkout")
        for n, c in runtime.items():
            if arc.read(n) != c: raise ValueError(f"Wheel differs from source: {n}")
        for n in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
            if arc.read(pfx + "licenses/" + n) != (root / n).read_bytes(): raise ValueError(f"Wheel license differs from source: {n}")
    with tarfile.open(sdist, "r:gz") as arc:
        members, pfx = arc.getmembers(), f"reacli-{version}/"; check_members([m.name for m in members])
        if any(not (m.name == pfx.rstrip("/") or m.name.startswith(pfx)) or not (m.isfile() or m.isdir()) for m in members): raise ValueError("sdist contains unexpected roots, links or special files")
        def read(n: str) -> bytes:
            if (s := arc.extractfile(pfx + n)) is None: raise ValueError(f"Missing file in sdist: {n}")
            return s.read()
        check_metadata(read("PKG-INFO"), version)
        if {m.name[len(pfx + "src/") :] for m in members if m.isfile() and m.name.startswith(pfx + "src/rac/")} != set(runtime): raise ValueError("sdist runtime file set differs from source checkout")
        for n, c in runtime.items():
            if read("src/" + n) != c: raise ValueError(f"sdist differs from source: {n}")
        for req in ("pyproject.toml", "LICENSE", "THIRD_PARTY_NOTICES.md", "README.md"):
            if not (root / req).is_file(): raise ValueError(f"Source checkout missing required metadata file: {req}")
            if read(req) != (root / req).read_bytes(): raise ValueError(f"sdist differs from source: {req}")
        for opt in ("README.zh-CN.md", "CONTRIBUTING.md", "SECURITY.md"):
            if (root / opt).is_file() and read(opt) != (root / opt).read_bytes(): raise ValueError(f"sdist differs from source: {opt}")
    return {"ok": True, "version": version, "runtime_files_verified": len(runtime), "supplemental_reference_included": False, "artifacts": [{"file": p.name, "bytes": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest()} for p in (wheel, sdist)]}

def main(argv=None) -> int:
    p = argparse.ArgumentParser(); p.add_argument("directory", nargs="?", type=Path, default=Path("dist")); a = p.parse_args(argv)
    try:
        root = Path(__file__).resolve().parents[1]; result = check_dist(a.directory.expanduser(), root / "packages/reacli" if (root / "packages/reacli").exists() else root)
    except (OSError, ValueError, KeyError, SyntaxError, tarfile.TarError, zipfile.BadZipFile) as exc: print(json.dumps({"ok": False, "error": str(exc)})); return 1
    print(json.dumps(result, indent=2)); return 0

if __name__ == "__main__": raise SystemExit(main())
