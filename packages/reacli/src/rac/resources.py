from importlib.resources import files
from pathlib import Path


def asset(name: str):
    parts = name.split("/")
    if not name or any(p in ("", ".", "..") or "\\" in p for p in parts):
        raise ValueError("asset name must be a relative POSIX path without '..'")
    return files("rac").joinpath("data", *parts)


def read_text(name: str) -> str:
    return asset(name).read_text(encoding="utf-8")


def export_resources(destination: str | Path) -> Path:
    dest = Path(destination).expanduser().resolve()
    contents = {"entry.lua": asset("lua/entry.lua"), "minimal.rpp": asset("examples/minimal.rpp")}
    contents.update({"stdlib/" + p.name: p for p in asset("lua/stdlib").iterdir() if p.is_file() and p.name.endswith(".lua")})
    for name in contents:
        if (cand := dest / name).exists() or cand.is_symlink():
            raise FileExistsError(f"Refusing to overwrite {cand}")
    for name, src in contents.items():
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as s:
            s.write(src.read_bytes())
    return dest
