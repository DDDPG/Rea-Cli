from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile

EXCLUDE = {
    ".git",
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".state",
    "dist",
    "build",
    "demo",
    "smoke-artifacts",
    "runs",
    "workers",
    ".DS_Store",
}


def _is_secret_env(name: str) -> bool:
    if name == ".env.example":
        return False
    return name == ".env" or name.startswith(".env.")


def snapshot(root: Path, out: Path) -> dict:
    resolved_root = Path(root).expanduser().resolve()
    resolved_out = Path(out).expanduser().resolve()
    if resolved_out == resolved_root or resolved_root in resolved_out.parents:
        raise ValueError(f"Snapshot output {resolved_out} must not reside inside source root {resolved_root}")
    files = []
    for base, dirs, names in os.walk(resolved_root):
        dirs[:] = sorted(d for d in dirs if d not in EXCLUDE and not d.startswith(".venv"))
        for name in sorted(names):
            p = Path(base) / name
            if name in EXCLUDE or _is_secret_env(name) or p.is_symlink() or not p.is_file():
                continue
            data = p.read_bytes()
            files.append(
                {
                    "path": p.relative_to(resolved_root).as_posix(),
                    "bytes": len(data),
                    "sha256": hashlib.sha256(data).hexdigest(),
                }
            )

    def git(*args: str) -> str | None:
        proc = subprocess.run(
            ["git", "-C", str(resolved_root), *args],
            capture_output=True,
            text=True,
        )
        return proc.stdout if proc.returncode == 0 else None

    resolved_out.mkdir(parents=True, exist_ok=True)
    diff = git("diff", "--binary", "HEAD")
    patch_file = resolved_out / "working-tree.patch"
    if diff is not None:
        patch_file.write_text(diff, encoding="utf-8")
    else:
        patch_file.unlink(missing_ok=True)
    commit_out = git("rev-parse", "HEAD")
    manifest = {
        "source": str(resolved_root),
        "commit": commit_out.strip() if commit_out is not None else None,
        "status": git("status", "--porcelain"),
        "files": files,
    }
    (resolved_out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    with tarfile.open(resolved_out / "source.tar.gz", "w:gz") as tar:
        for f in files:
            tar.add(resolved_root / f["path"], arcname=f["path"], recursive=False)
    return manifest


def main(argv=None) -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("sources", nargs="+", type=Path)
    a = parser.parse_args(argv)
    out_base = a.output.expanduser().resolve()
    seen_names: set[str] = set()
    for raw_root in a.sources:
        resolved = raw_root.expanduser().resolve()
        if not resolved.name:
            raise ValueError(f"Cannot snapshot filesystem root: {resolved}")
        if resolved.name in seen_names:
            raise ValueError(f"Duplicate snapshot source directory name: {resolved.name}")
        seen_names.add(resolved.name)
        target_dir = (out_base / resolved.name).resolve()
        if out_base not in target_dir.parents:
            raise ValueError(f"Unsafe snapshot destination: {target_dir}")
        m = snapshot(resolved, target_dir)
        print(resolved.name, len(m["files"]))


if __name__ == "__main__":
    main()
