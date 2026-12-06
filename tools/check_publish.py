from __future__ import annotations

import json
import os
from pathlib import Path
import re

PUBLICATION_PATH = Path(__file__).resolve().parents[1] / "docs/ecosystem/publication.json"
REQUIRED = (
    "source_permissions_resolved",
    "package_ownership_verified",
    "trusted_publishing_configured",
)
KNOWN_TARGETS = ("testpypi", "pypi")
KNOWN_PACKAGES = ("reacli", "reaper-parser")
RELEASE_TAG_RE = re.compile(r"^ecosystem-v\d+\.\d+\.\d+(?:[A-Za-z0-9._-]*)?$")


class PublicationGateError(ValueError):
    pass


def _valid_release_tag(ref_type: str, ref_name: str) -> bool:
    return ref_type == "tag" and bool(RELEASE_TAG_RE.fullmatch(ref_name or ""))


def evaluate(
    publication,
    *,
    target="",
    package="",
    mode="normal",
    ref_type="",
    ref_name="",
) -> None:
    if not isinstance(publication, dict):
        raise PublicationGateError("Publication manifest must be a JSON object")
    if mode not in ("normal", "testpypi-bootstrap", "pypi-bootstrap"):
        raise PublicationGateError("Unknown publication mode: " + str(mode))

    if mode in ("testpypi-bootstrap", "pypi-bootstrap"):
        index = "testpypi" if mode == "testpypi-bootstrap" else "pypi"
        label = "TestPyPI" if index == "testpypi" else "PyPI"
        if target != index:
            raise PublicationGateError(f"{label} bootstrap requires TARGET={index}")
        if publication.get("source_permissions_resolved") is not True:
            raise PublicationGateError(
                "Publication prerequisites unresolved: source_permissions_resolved"
            )
        boot_root = publication.get("bootstrap_publish")
        if not isinstance(boot_root, dict):
            raise PublicationGateError("Invalid bootstrap_publish configuration")
        index_cfg = boot_root.get(index)
        if not isinstance(index_cfg, dict):
            raise PublicationGateError(f"Invalid bootstrap_publish.{index} configuration")
        config = index_cfg.get(package)
        if not package or package not in KNOWN_PACKAGES or not isinstance(config, dict) or config.get("allowed") is not True:
            raise PublicationGateError(
                f"{label} bootstrap not authorized for package: " + (package or "<missing>")
            )
        if index == "pypi" and not _valid_release_tag(ref_type, ref_name):
            raise PublicationGateError("Production requires an ecosystem-v release tag")
        return

    if target not in KNOWN_TARGETS:
        raise PublicationGateError(f"Unsupported publication target: {target or '<missing>'}")
    if package not in KNOWN_PACKAGES:
        raise PublicationGateError(f"Unsupported publication package: {package or '<missing>'}")
    missing = [key for key in REQUIRED if publication.get(key) is not True]
    if missing:
        raise PublicationGateError(
            "Publication prerequisites unresolved: " + ", ".join(missing)
        )
    if target == "pypi" and not _valid_release_tag(ref_type, ref_name):
        raise PublicationGateError("Production requires an ecosystem-v release tag")


def main() -> None:
    try:
        publication = json.loads(PUBLICATION_PATH.read_text(encoding="utf-8"))
        evaluate(
            publication,
            target=os.environ.get("TARGET", ""),
            package=os.environ.get("PACKAGE", ""),
            mode=os.environ.get("MODE", "normal"),
            ref_type=os.environ.get("GITHUB_REF_TYPE", ""),
            ref_name=os.environ.get("GITHUB_REF_NAME", ""),
        )
    except (PublicationGateError, OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from exc


if __name__ == "__main__":
    main()
