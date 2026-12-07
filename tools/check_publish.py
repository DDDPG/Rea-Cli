from __future__ import annotations
import ast, json, os, re
from pathlib import Path
try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib

ROOT = Path(__file__).resolve().parents[1]
PUBLICATION_PATH = ROOT / "docs/ecosystem/publication.json"
REQUIRED = ("source_permissions_resolved", "package_ownership_verified", "trusted_publishing_configured")
KNOWN_TARGETS, KNOWN_PACKAGES = ("testpypi", "pypi"), ("reacli", "reaper-parser")
RELEASE_TAG_RE = re.compile(r"^ecosystem-v(\d+\.\d+\.\d+(?:[A-Za-z0-9._-]*)?)$")
class PublicationGateError(ValueError): pass
_tag_version = lambda rt, rn: m.group(1) if rt == "tag" and (m := RELEASE_TAG_RE.fullmatch(rn or "")) else ""

def _package_version(package: str) -> str:
    if package == "reaper-parser":
        return str(tomllib.loads((ROOT / "packages/reaper-parser/pyproject.toml").read_text(encoding="utf-8")).get("project", {}).get("version") or "")
    if package == "reacli":
        for node in ast.parse((ROOT / "packages/reacli/src/rac/__init__.py").read_text(encoding="utf-8")).body:
            if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "__version__" for t in node.targets): return str(ast.literal_eval(node.value))
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "__version__" and node.value is not None: return str(ast.literal_eval(node.value))
    return ""

def evaluate(publication, *, target="", package="", mode="normal", ref_type="", ref_name="", expected_version="") -> None:
    if not isinstance(publication, dict): raise PublicationGateError("Publication manifest must be a JSON object")
    if mode not in ("normal", "testpypi-bootstrap", "pypi-bootstrap"): raise PublicationGateError("Unknown publication mode: " + str(mode))
    if mode in ("testpypi-bootstrap", "pypi-bootstrap"):
        idx, lbl = ("testpypi", "TestPyPI") if mode == "testpypi-bootstrap" else ("pypi", "PyPI")
        if target != idx: raise PublicationGateError(f"{lbl} bootstrap requires TARGET={idx}")
        if publication.get("source_permissions_resolved") is not True: raise PublicationGateError("Publication prerequisites unresolved: source_permissions_resolved")
        if not isinstance(br := publication.get("bootstrap_publish"), dict) or not isinstance(ic := br.get(idx), dict): raise PublicationGateError(f"Invalid bootstrap_publish.{idx} configuration")
        if not package or package not in KNOWN_PACKAGES or not isinstance(cfg := ic.get(package), dict) or cfg.get("allowed") is not True: raise PublicationGateError(f"{lbl} bootstrap not authorized for package: " + (package or "<missing>"))
        if idx == "pypi":
            tv = _tag_version(ref_type, ref_name)
            if not tv: raise PublicationGateError("Production requires an ecosystem-v release tag")
            if expected_version and tv != expected_version: raise PublicationGateError(f"Release tag {ref_name} does not match {package} version {expected_version}")
        return
    if target not in KNOWN_TARGETS: raise PublicationGateError(f"Unsupported publication target: {target or '<missing>'}")
    if package not in KNOWN_PACKAGES: raise PublicationGateError(f"Unsupported publication package: {package or '<missing>'}")
    if miss := [k for k in REQUIRED if publication.get(k) is not True]: raise PublicationGateError("Publication prerequisites unresolved: " + ", ".join(miss))
    if target == "pypi":
        tv = _tag_version(ref_type, ref_name)
        if not tv: raise PublicationGateError("Production requires an ecosystem-v release tag")
        if expected_version and tv != expected_version: raise PublicationGateError(f"Release tag {ref_name} does not match {package} version {expected_version}")

def main() -> None:
    try:
        pub = json.loads(PUBLICATION_PATH.read_text(encoding="utf-8"))
        pkg = os.environ.get("PACKAGE", "")
        pkgs = KNOWN_PACKAGES if pkg == "all" else (pkg,)
        for p in pkgs:
            evaluate(pub, target=os.environ.get("TARGET", ""), package=p, mode=os.environ.get("MODE", "normal"), ref_type=os.environ.get("GITHUB_REF_TYPE", ""), ref_name=os.environ.get("GITHUB_REF_NAME", ""), expected_version=_package_version(p))
    except (PublicationGateError, OSError, ValueError) as exc: raise SystemExit(str(exc)) from exc

if __name__ == "__main__": main()
