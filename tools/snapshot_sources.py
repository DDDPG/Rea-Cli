from __future__ import annotations
import argparse, hashlib, json, os, subprocess, tarfile
from pathlib import Path

EXCLUDE = {".git", "node_modules", "__pycache__", ".pytest_cache", ".state", "dist", "build", "demo", "smoke-artifacts", "runs", "workers", ".DS_Store"}
_is_secret_env = lambda name: name != ".env.example" and (name == ".env" or name.startswith(".env."))

def snapshot(root: Path, out: Path) -> dict:
    r_root, r_out = Path(root).expanduser().resolve(), Path(out).expanduser().resolve()
    if r_out == r_root or r_root in r_out.parents: raise ValueError(f"Snapshot output {r_out} must not reside inside source root {r_root}")
    files = []
    for base, dirs, names in os.walk(r_root):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDE and not d.startswith(".venv"))
        for n in sorted(names):
            p = Path(base) / n
            if n not in EXCLUDE and not _is_secret_env(n) and not p.is_symlink() and p.is_file():
                d = p.read_bytes(); files.append({"path": p.relative_to(r_root).as_posix(), "bytes": len(d), "sha256": hashlib.sha256(d).hexdigest()})
    git = lambda *a: pr.stdout if (pr := subprocess.run(["git", "-C", str(r_root), *a], capture_output=True, text=True)).returncode == 0 else None
    r_out.mkdir(parents=True, exist_ok=True); diff, pf = git("diff", "--binary", "HEAD"), r_out / "working-tree.patch"
    pf.write_text(diff, encoding="utf-8") if diff is not None else pf.unlink(missing_ok=True)
    co = git("rev-parse", "HEAD"); manifest = {"source": str(r_root), "commit": co.strip() if co is not None else None, "status": git("status", "--porcelain"), "files": files}
    (r_out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    with tarfile.open(r_out / "source.tar.gz", "w:gz") as tar:
        for f in files: tar.add(r_root / f["path"], arcname=f["path"], recursive=False)
    return manifest

def main(argv=None) -> None:
    p = argparse.ArgumentParser(); p.add_argument("output", type=Path); p.add_argument("sources", nargs="+", type=Path); a = p.parse_args(argv)
    out_base, seen = a.output.expanduser().resolve(), set()
    for raw in a.sources:
        res = raw.expanduser().resolve()
        if not res.name: raise ValueError(f"Cannot snapshot filesystem root: {res}")
        if res.name in seen: raise ValueError(f"Duplicate snapshot source directory name: {res.name}")
        seen.add(res.name); target = (out_base / res.name).resolve()
        if out_base not in target.parents: raise ValueError(f"Unsafe snapshot destination: {target}")
        print(res.name, len(snapshot(res, target)["files"]))

if __name__ == "__main__": main()
