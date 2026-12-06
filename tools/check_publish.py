from __future__ import annotations
import json, os, re
from pathlib import Path

PUBLICATION_PATH = Path(__file__).resolve().parents[1] / "docs/ecosystem/publication.json"
REQUIRED = ("source_permissions_resolved", "package_ownership_verified", "trusted_publishing_configured")
KNOWN_TARGETS, KNOWN_PACKAGES = ("testpypi", "pypi"), ("reacli", "reaper-parser")
RELEASE_TAG_RE = re.compile(r"^ecosystem-v\d+\.\d+\.\d+(?:[A-Za-z0-9._-]*)?$")
class PublicationGateError(ValueError): pass
_valid_tag = lambda rt, rn: rt == "tag" and bool(RELEASE_TAG_RE.fullmatch(rn or ""))

def evaluate(publication, *, target="", package="", mode="normal", ref_type="", ref_name="") -> None:
    if not isinstance(publication, dict): raise PublicationGateError("Publication manifest must be a JSON object")
    if mode not in ("normal", "testpypi-bootstrap", "pypi-bootstrap"): raise PublicationGateError("Unknown publication mode: " + str(mode))
    if mode in ("testpypi-bootstrap", "pypi-bootstrap"):
        idx, lbl = ("testpypi", "TestPyPI") if mode == "testpypi-bootstrap" else ("pypi", "PyPI")
        if target != idx: raise PublicationGateError(f"{lbl} bootstrap requires TARGET={idx}")
        if publication.get("source_permissions_resolved") is not True: raise PublicationGateError("Publication prerequisites unresolved: source_permissions_resolved")
        if not isinstance(br := publication.get("bootstrap_publish"), dict) or not isinstance(ic := br.get(idx), dict): raise PublicationGateError(f"Invalid bootstrap_publish.{idx} configuration")
        if not package or package not in KNOWN_PACKAGES or not isinstance(cfg := ic.get(package), dict) or cfg.get("allowed") is not True: raise PublicationGateError(f"{lbl} bootstrap not authorized for package: " + (package or "<missing>"))
        if idx == "pypi" and not _valid_tag(ref_type, ref_name): raise PublicationGateError("Production requires an ecosystem-v release tag")
        return
    if target not in KNOWN_TARGETS: raise PublicationGateError(f"Unsupported publication target: {target or '<missing>'}")
    if package not in KNOWN_PACKAGES: raise PublicationGateError(f"Unsupported publication package: {package or '<missing>'}")
    if miss := [k for k in REQUIRED if publication.get(k) is not True]: raise PublicationGateError("Publication prerequisites unresolved: " + ", ".join(miss))
    if target == "pypi" and not _valid_tag(ref_type, ref_name): raise PublicationGateError("Production requires an ecosystem-v release tag")

def main() -> None:
    try: evaluate(json.loads(PUBLICATION_PATH.read_text(encoding="utf-8")), target=os.environ.get("TARGET", ""), package=os.environ.get("PACKAGE", ""), mode=os.environ.get("MODE", "normal"), ref_type=os.environ.get("GITHUB_REF_TYPE", ""), ref_name=os.environ.get("GITHUB_REF_NAME", ""))
    except (PublicationGateError, OSError, ValueError) as exc: raise SystemExit(str(exc)) from exc

if __name__ == "__main__": main()
