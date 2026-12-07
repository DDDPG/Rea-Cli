from __future__ import annotations
import argparse, ast, hashlib, importlib.util, json, shutil, stat, subprocess, sys, tarfile, zipfile
from email.parser import BytesParser
from pathlib import Path, PurePosixPath, PureWindowsPath
try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
run = lambda *args: subprocess.run(args, cwd=ROOT, check=True) and None

def _unsafe_archive_member(name: str) -> bool:
    if not isinstance(name, str) or not name or "\\" in name or name in (".", "./"): return True
    px, wn = PurePosixPath(name), PureWindowsPath(name)
    return bool(px.anchor or wn.anchor) or not px.parts or "." in name.split("/") or ".." in px.parts or ".." in wn.parts

def _copy_regular(src: Path, dst: Path) -> None:
    if src.is_symlink() or not src.is_file(): raise ValueError(f"Release copy source must be a regular non-symlink file: {src}")
    shutil.copyfile(src, dst, follow_symlinks=False)

def zip_files(path: Path, files, roots=()) -> None:
    raw_roots = tuple(Path(r) for r in roots)
    if any(r.is_symlink() for r in raw_roots): raise ValueError("ZIP source root must not be a symlink")
    res_roots, seen, staged = tuple(r.resolve() for r in raw_roots), set(), sorted(files, key=lambda pair: pair[0])
    for name, p in staged:
        if _unsafe_archive_member(name): raise ValueError(f"Unsafe ZIP member path: {name}")
        if name in seen: raise ValueError(f"Duplicate ZIP member path: {name}")
        seen.add(name)
        if p.is_symlink() or not p.is_file(): raise ValueError(f"ZIP source must be a regular non-symlink file: {p}")
        if res_roots and not any((rp := p.resolve()) == r or r in rp.parents for r in res_roots): raise ValueError(f"ZIP source escapes its source root: {p}")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, p in staged:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0)); info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())

def _source_files(root: Path):
    if (req := Path(root)).is_symlink(): raise ValueError(f"Release source root must not be a symlink: {req}")
    for p in req.resolve().rglob("*"):
        if p.is_symlink(): raise ValueError(f"Release source root contains a symlink: {p}")
        if p.is_file(): yield p

def _parser_expected_version(pkg_root: Path) -> str:
    proj_ver = tomllib.loads((pkg_root / "pyproject.toml").read_text(encoding="utf-8")).get("project", {}).get("version")
    init_ver = None
    for node in ast.parse((pkg_root / "src/reaper_parser/__init__.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets): init_ver = ast.literal_eval(node.value)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "__version__" and node.value is not None: init_ver = ast.literal_eval(node.value)
    if not proj_ver or proj_ver != init_ver: raise ValueError(f"reaper-parser version mismatch: pyproject={proj_ver!r} __init__={init_ver!r}")
    if (cp := ROOT / "integrations/agents/reaper-agent-cli/compatibility.json").is_file() and (cv := json.loads(cp.read_text(encoding="utf-8")).get("reaper-parser")) and cv != proj_ver:
        raise ValueError(f"compatibility.json reaper-parser={cv!r} != {proj_ver!r}")
    return proj_ver

def _verify_core_headers(raw_meta: bytes, expected_version: str) -> None:
    parsed = BytesParser().parsebytes(raw_meta)
    if parsed["Name"] != "reaper-parser" or parsed["Version"] != expected_version: raise ValueError(f"Parser metadata mismatch: {parsed['Name']} {parsed['Version']} != reaper-parser {expected_version}")
    if bad := [req for req in (parsed.get_all("Requires-Dist") or []) if "extra ==" not in req and "extra==" not in req]: raise ValueError(f"Parser core has unwanted runtime dependency: {bad[0]}")

def verify_parser(directory: Path, pkg_root: Path | None = None) -> dict:
    pkg_root = pkg_root or (ROOT / "packages/reaper-parser"); ver = _parser_expected_version(pkg_root)
    wheels, sdists = sorted(directory.glob("*.whl")), sorted(directory.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1: raise ValueError("Expected one parser wheel and sdist")
    if wheels[0].name != f"reaper_parser-{ver}-py3-none-any.whl": raise ValueError(f"Unexpected parser wheel filename: {wheels[0].name}")
    if sdists[0].name != f"reaper_parser-{ver}.tar.gz": raise ValueError(f"Unexpected parser sdist filename: {sdists[0].name}")
    source, runtime = pkg_root / "src", {}
    for p in (pkg_root / "src/reaper_parser").rglob("*"):
        if p.is_symlink(): raise ValueError(f"Parser source contains symlink: {p}")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc": runtime[p.relative_to(source).as_posix()] = p.read_bytes()
    with zipfile.ZipFile(wheels[0]) as z:
        names = z.namelist()
        if any(_unsafe_archive_member(n.rstrip("/")) for n in names if n.rstrip("/")): raise ValueError("Unsafe wheel path")
        if any((mf := stat.S_IFMT(i.external_attr >> 16)) and mf not in (stat.S_IFREG, stat.S_IFDIR) for i in z.infolist()): raise ValueError("Parser wheel contains special/link entry")
        if {n: z.read(n) for n in names if n.startswith("reaper_parser/") and not n.endswith("/")} != runtime: raise ValueError("Parser wheel runtime differs from source")
        if len(me := [n for n in names if n.endswith(".dist-info/METADATA")]) != 1: raise ValueError("Parser wheel missing METADATA")
        _verify_core_headers(z.read(me[0]), ver)
    with tarfile.open(sdists[0], "r:gz") as tar:
        members, pfx = tar.getmembers(), f"reaper_parser-{ver}/"
        if not members or any(not (m.isfile() or m.isdir()) or _unsafe_archive_member(m.name.rstrip("/")) or not (m.name == pfx[:-1] or m.name.startswith(pfx)) for m in members): raise ValueError("Unsafe parser sdist")
        if (pi := tar.extractfile(pfx + "PKG-INFO")) is None: raise ValueError("Parser sdist missing PKG-INFO")
        _verify_core_headers(pi.read(), ver)
        actual = {m.name[len(pfx + "src/") :]: (ex := tar.extractfile(m)).read() for m in members if m.isfile() and m.name.startswith(pfx + "src/reaper_parser/") and tar.extractfile(m) is not None}
        if actual != runtime: raise ValueError("Parser sdist runtime differs from source")
    return {"version": ver, "runtime_files_verified": len(runtime)}

def main() -> None:
    p = argparse.ArgumentParser(); p.add_argument("--output", required=True, type=Path); out = p.parse_args().output.expanduser().resolve()
    sc = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = bool(subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip())
    out.mkdir(parents=True, exist_ok=False)
    run(sys.executable, "tools/generate_schema.py", "--check"); run("npm", "run", "check", "--prefix", "apps/reaperdoc"); run("npm", "run", "build", "--prefix", "apps/reaperdoc")
    for pkg in ("reaper-parser", "reacli"):
        run(sys.executable, "-m", "build", str(ROOT / "packages" / pkg), "--outdir", str(out / pkg))
        run(sys.executable, "-m", "twine", "check", *[str(i) for i in sorted((out / pkg).iterdir())])
    spec = importlib.util.spec_from_file_location("checker", ROOT / "scripts/check_dist.py"); assert spec and spec.loader
    checker = importlib.util.module_from_spec(spec); spec.loader.exec_module(checker)
    checks = {"reaper-parser": verify_parser(out / "reaper-parser"), "reacli": checker.check_dist(out / "reacli", ROOT / "packages/reacli")}
    agent = (ROOT / "integrations/agents/reaper-agent-cli").resolve()
    files = [("reaper-agent-cli/" + i.relative_to(agent).as_posix(), i) for i in _source_files(agent) if "__pycache__" not in i.parts and i.suffix != ".pyc" and i.name != "runtime.json"]
    files += [("reaper-agent-cli/examples/" + n, ROOT / "examples" / n) for n in ("create_project.py", "data_roundtrip.py", "fastpath_020.py")]
    zip_files(out / "reaper-agent-cli.zip", files, [agent, ROOT / "examples"])
    site = ROOT / "apps/reaperdoc/dist"
    if not (site / "index.html").is_file(): raise ValueError("Build ReaperDoc before building a candidate")
    site_entries = {i.relative_to(site).as_posix(): i for i in _source_files(site)}
    for n in ("LICENSE", "THIRD_PARTY_NOTICES.md"): site_entries.setdefault(n, ROOT / "apps/reaperdoc" / n)
    zip_files(out / "reaperdoc-site.zip", list(site_entries.items()), [site, ROOT / "apps/reaperdoc"])
    _copy_regular(ROOT / "schema/rpp/generated/runtime.json", out / "rpp-schema.json")
    for n in ("LICENSE", "THIRD_PARTY_NOTICES.md"): _copy_regular(ROOT / "schema/rpp" / n, out / ("rpp-schema-" + n))
    _copy_regular(ROOT / "docs/ecosystem/publication.json", out / "publication.json")
    zip_files(out / "examples.zip", [(i.name, i) for i in [ROOT / "examples/data_roundtrip.py", ROOT / "examples/create_project.py", ROOT / "examples/fastpath_020.py"]], [ROOT / "examples"])
    if (ROOT / "docs/ecosystem/README.md").exists(): _copy_regular(ROOT / "docs/ecosystem/README.md", out / "README.md")
    checksums = "".join(f"{digest(i)}  {i.relative_to(out).as_posix()}\n" for i in sorted(out.rglob("*")) if i.is_file())
    (out / "SHA256SUMS.txt").write_text(checksums, encoding="utf-8")
    manifest = {"status": "candidate; publication prerequisites recorded separately", "source_commit": sc, "working_tree_dirty": dirty, "schema": json.loads((out / "rpp-schema.json").read_text(encoding="utf-8"))["meta"], "compatibility": json.loads((agent / "compatibility.json").read_text(encoding="utf-8")), "checks": checks, "artifacts": [{"file": i.relative_to(out).as_posix(), "bytes": i.stat().st_size, "sha256": digest(i)} for i in sorted(out.rglob("*")) if i.is_file()]}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("Candidate verified:", out)

if __name__ == "__main__": main()
