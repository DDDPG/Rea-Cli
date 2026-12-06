from __future__ import annotations

import argparse
import ast
from email.parser import BytesParser
import hashlib
import importlib.util
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import stat
import subprocess
import sys
import tarfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def digest(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run(*args: str) -> None:
    subprocess.run(args, cwd=ROOT, check=True)


def _unsafe_archive_member(name: str) -> bool:
    if not isinstance(name, str) or not name or "\\" in name or name in (".", "./"):
        return True
    posix = PurePosixPath(name)
    windows = PureWindowsPath(name)
    return (
        bool(posix.anchor or windows.anchor)
        or not posix.parts
        or "." in name.split("/")
        or ".." in posix.parts
        or ".." in windows.parts
    )


def _copy_regular(src: Path, dst: Path) -> None:
    if src.is_symlink() or not src.is_file():
        raise ValueError(f"Release copy source must be a regular non-symlink file: {src}")
    shutil.copyfile(src, dst, follow_symlinks=False)


def zip_files(path: Path, files, roots=()) -> None:
    raw_roots = tuple(Path(root) for root in roots)
    if any(root.is_symlink() for root in raw_roots):
        raise ValueError("ZIP source root must not be a symlink")
    resolved_roots = tuple(root.resolve() for root in raw_roots)
    seen_names: set[str] = set()
    staged = sorted(files, key=lambda pair: pair[0])
    for name, p in staged:
        if _unsafe_archive_member(name):
            raise ValueError(f"Unsafe ZIP member path: {name}")
        if name in seen_names:
            raise ValueError(f"Duplicate ZIP member path: {name}")
        seen_names.add(name)
        if p.is_symlink() or not p.is_file():
            raise ValueError(f"ZIP source must be a regular non-symlink file: {p}")
        resolved = p.resolve()
        if resolved_roots and not any(
            resolved == root or root in resolved.parents for root in resolved_roots
        ):
            raise ValueError(f"ZIP source escapes its source root: {p}")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, p in staged:
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, p.read_bytes())


def _source_files(root: Path):
    requested = Path(root)
    if requested.is_symlink():
        raise ValueError(f"Release source root must not be a symlink: {requested}")
    resolved_root = requested.resolve()
    for p in resolved_root.rglob("*"):
        if p.is_symlink():
            raise ValueError(f"Release source root contains a symlink: {p}")
        if p.is_file():
            yield p


def _parser_expected_version(pkg_root: Path) -> str:
    pyproject = tomllib.loads((pkg_root / "pyproject.toml").read_text(encoding="utf-8"))
    proj_ver = pyproject.get("project", {}).get("version")
    init_tree = ast.parse((pkg_root / "src/reaper_parser/__init__.py").read_text(encoding="utf-8"))
    init_ver = None
    for node in init_tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets
        ):
            val = ast.literal_eval(node.value)
            if isinstance(val, str):
                init_ver = val
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "__version__" and node.value is not None:
            val = ast.literal_eval(node.value)
            if isinstance(val, str):
                init_ver = val
    if not proj_ver or proj_ver != init_ver:
        raise ValueError(f"reaper-parser version mismatch: pyproject={proj_ver!r} __init__={init_ver!r}")
    compat_path = ROOT / "integrations/agents/reaper-agent-cli/compatibility.json"
    if compat_path.is_file():
        compat = json.loads(compat_path.read_text(encoding="utf-8"))
        compat_ver = compat.get("reaper-parser")
        if compat_ver and compat_ver != proj_ver:
            raise ValueError(f"compatibility.json reaper-parser={compat_ver!r} != {proj_ver!r}")
    return proj_ver


def _verify_core_headers(raw_meta: bytes, expected_version: str) -> None:
    parsed = BytesParser().parsebytes(raw_meta)
    if parsed["Name"] != "reaper-parser" or parsed["Version"] != expected_version:
        raise ValueError(
            f"Parser metadata mismatch: {parsed['Name']} {parsed['Version']} != reaper-parser {expected_version}"
        )
    for req in parsed.get_all("Requires-Dist") or []:
        if "extra ==" not in req and "extra==" not in req:
            raise ValueError(f"Parser core has unwanted runtime dependency: {req}")


def verify_parser(directory: Path, pkg_root: Path | None = None) -> dict:
    pkg_root = pkg_root or (ROOT / "packages/reaper-parser")
    expected_version = _parser_expected_version(pkg_root)
    wheels = sorted(directory.glob("*.whl"))
    sdists = sorted(directory.glob("*.tar.gz"))
    if len(wheels) != 1 or len(sdists) != 1:
        raise ValueError("Expected one parser wheel and sdist")
    if wheels[0].name != f"reaper_parser-{expected_version}-py3-none-any.whl":
        raise ValueError(f"Unexpected parser wheel filename: {wheels[0].name}")
    if sdists[0].name != f"reaper_parser-{expected_version}.tar.gz":
        raise ValueError(f"Unexpected parser sdist filename: {sdists[0].name}")
    source = pkg_root / "src"
    runtime = {}
    for p in (source / "reaper_parser").rglob("*"):
        if p.is_symlink():
            raise ValueError(f"Parser source contains symlink: {p}")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc":
            runtime[p.relative_to(source).as_posix()] = p.read_bytes()
    with zipfile.ZipFile(wheels[0]) as z:
        names = z.namelist()
        if any(_unsafe_archive_member(n.rstrip("/")) for n in names if n.rstrip("/")):
            raise ValueError("Unsafe wheel path")
        for info in z.infolist():
            mode_fmt = stat.S_IFMT(info.external_attr >> 16)
            if mode_fmt and mode_fmt not in (stat.S_IFREG, stat.S_IFDIR):
                raise ValueError(f"Parser wheel contains special/link entry: {info.filename}")
        actual = {
            n: z.read(n)
            for n in names
            if n.startswith("reaper_parser/") and not n.endswith("/")
        }
        if actual != runtime:
            raise ValueError("Parser wheel runtime differs from source")
        meta_entries = [n for n in names if n.endswith(".dist-info/METADATA")]
        if len(meta_entries) != 1:
            raise ValueError("Parser wheel missing METADATA")
        _verify_core_headers(z.read(meta_entries[0]), expected_version)
    with tarfile.open(sdists[0], "r:gz") as tar:
        members = tar.getmembers()
        if not members:
            raise ValueError("Empty parser sdist")
        prefix = f"reaper_parser-{expected_version}/"
        if any(
            not (m.isfile() or m.isdir())
            or _unsafe_archive_member(m.name.rstrip("/"))
            or not (m.name == prefix[:-1] or m.name.startswith(prefix))
            for m in members
        ):
            raise ValueError("Unsafe parser sdist")
        pkg_info = tar.extractfile(prefix + "PKG-INFO")
        if pkg_info is None:
            raise ValueError("Parser sdist missing PKG-INFO")
        _verify_core_headers(pkg_info.read(), expected_version)
        actual = {}
        for m in members:
            if m.isfile() and m.name.startswith(prefix + "src/reaper_parser/"):
                extracted = tar.extractfile(m)
                if extracted is None:
                    raise ValueError(f"Unreadable member: {m.name}")
                actual[m.name[len(prefix + "src/") :]] = extracted.read()
        if actual != runtime:
            raise ValueError("Parser sdist runtime differs from source")
    return {"version": expected_version, "runtime_files_verified": len(runtime)}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--output", required=True, type=Path)
    a = p.parse_args()
    out = a.output.expanduser().resolve()
    source_commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    working_tree_dirty = bool(
        subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()
    )
    out.mkdir(parents=True, exist_ok=False)
    run(sys.executable, "tools/generate_schema.py", "--check")
    run("npm", "run", "check", "--prefix", "apps/reaperdoc")
    run("npm", "run", "build", "--prefix", "apps/reaperdoc")
    for package in ("reaper-parser", "reacli"):
        run(
            sys.executable,
            "-m",
            "build",
            str(ROOT / "packages" / package),
            "--outdir",
            str(out / package),
        )
        run(
            sys.executable,
            "-m",
            "twine",
            "check",
            *[str(item) for item in sorted((out / package).iterdir())],
        )
    spec = importlib.util.spec_from_file_location("checker", ROOT / "scripts/check_dist.py")
    assert spec is not None and spec.loader is not None
    checker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(checker)
    checks = {
        "reaper-parser": verify_parser(out / "reaper-parser"),
        "reacli": checker.check_dist(out / "reacli", ROOT / "packages/reacli"),
    }
    agent = ROOT / "integrations/agents/reaper-agent-cli"
    agent_root = agent.resolve()
    files = [
        ("reaper-agent-cli/" + item.relative_to(agent_root).as_posix(), item)
        for item in _source_files(agent)
        if "__pycache__" not in item.parts and item.suffix != ".pyc" and item.name != "runtime.json"
    ]
    files.extend(
        ("reaper-agent-cli/examples/" + name, ROOT / "examples" / name)
        for name in ("create_project.py", "data_roundtrip.py")
    )
    zip_files(out / "reaper-agent-cli.zip", files, [agent, ROOT / "examples"])
    site = ROOT / "apps/reaperdoc/dist"
    if not (site / "index.html").is_file():
        raise ValueError("Build ReaperDoc before building a candidate")
    site_entries = {item.relative_to(site).as_posix(): item for item in _source_files(site)}
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        site_entries.setdefault(name, ROOT / "apps/reaperdoc" / name)
    zip_files(
        out / "reaperdoc-site.zip",
        list(site_entries.items()),
        [site, ROOT / "apps/reaperdoc"],
    )
    _copy_regular(ROOT / "schema/rpp/generated/runtime.json", out / "rpp-schema.json")
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        _copy_regular(ROOT / "schema/rpp" / name, out / ("rpp-schema-" + name))
    _copy_regular(ROOT / "docs/ecosystem/publication.json", out / "publication.json")
    zip_files(
        out / "examples.zip",
        [
            (item.name, item)
            for item in [ROOT / "examples/data_roundtrip.py", ROOT / "examples/create_project.py"]
        ],
        [ROOT / "examples"],
    )
    if (ROOT / "docs/ecosystem/README.md").exists():
        _copy_regular(ROOT / "docs/ecosystem/README.md", out / "README.md")
    meta = json.loads((out / "rpp-schema.json").read_text(encoding="utf-8"))["meta"]
    manifest = {
        "status": "candidate; publication prerequisites recorded separately",
        "source_commit": source_commit,
        "working_tree_dirty": working_tree_dirty,
        "schema": meta,
        "compatibility": json.loads((agent / "compatibility.json").read_text(encoding="utf-8")),
        "checks": checks,
        "artifacts": [
            {
                "file": item.relative_to(out).as_posix(),
                "bytes": item.stat().st_size,
                "sha256": digest(item),
            }
            for item in sorted(out.rglob("*"))
            if item.is_file()
        ],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("Candidate verified:", out)


if __name__ == "__main__":
    main()
