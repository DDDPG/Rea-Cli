from __future__ import annotations

import ast
from pathlib import Path
import re
import subprocess
try:
    import tomllib
except ModuleNotFoundError:
    import tomli as tomllib
from urllib.parse import unquote

import pytest

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_BINARY_ASSETS = {
    "docs/assets/reacli-icon.png",
    "tests/fixtures/harmonic_440_880.wav",
    "tests/fixtures/noise_peak01_2s.wav",
    "tests/fixtures/sine440_1s.wav",
}
BINARY_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".bmp",
    ".wav", ".mp3", ".ogg", ".flac", ".aiff", ".m4a",
    ".vst", ".vst3", ".clap", ".component", ".dll", ".so", ".dylib", ".exe",
    ".zip", ".whl", ".gz", ".xz", ".tar", ".pyc", ".pyo",
}
FORBIDDEN_TRACKED_PREFIXES = (".venv", "runs/", "workers/", "smoke-artifacts/", ".reacli-toolkit/", "REAPER.app/")
FORBIDDEN_SKILL_RUNTIME_NAMES = {"entry.lua", "api_index.json", "rpp_schema.json"}
BILINGUAL_PAIRS = (
    ("README.md", "README.zh-CN.md"),
    ("docs/migration-0.2.0.md", "docs/migration-0.2.0.zh-CN.md"),
    ("docs/harness/README.md", "docs/harness/README.zh-CN.md"),
    ("docs/ecosystem/api.md", "docs/ecosystem/api.zh-CN.md"),
    ("reference/README.md", "reference/README.zh-CN.md"),
    ("reference/workflow/README.md", "reference/workflow/README.zh-CN.md"),
    ("reference/rpp/README.md", "reference/rpp/README.zh-CN.md"),
    ("reference/reascript/README.md", "reference/reascript/README.zh-CN.md"),
    ("reference/lua/README.md", "reference/lua/README.zh-CN.md"),
    ("reference/jsfx/README.md", "reference/jsfx/README.zh-CN.md"),
    ("reference/knowledge/README.md", "reference/knowledge/README.zh-CN.md"),
)
PROSE_SINGLE_BUDGETS = {
    "AGENTS.md": 2500,
    "CONTRIBUTING.md": 4200,
    "integrations/agents/reaper-agent-cli/SKILL.md": 9950,
}
PROSE_GROUP_BUDGETS = {
    "skill_references": (
        3200,
        (
            "integrations/agents/reaper-agent-cli/reference/coding.md",
            "integrations/agents/reaper-agent-cli/reference/media.md",
            "integrations/agents/reaper-agent-cli/reference/quickstart.md",
            "integrations/agents/reaper-agent-cli/reference/setup.md",
            "integrations/agents/reaper-agent-cli/reference/verification.md",
        ),
    ),
    "handbook_guides": (
        32000,
        (
            "reference/README.md",
            "reference/README.zh-CN.md",
            "reference/workflow/README.md",
            "reference/workflow/README.zh-CN.md",
            "reference/rpp/README.md",
            "reference/rpp/README.zh-CN.md",
            "reference/reascript/README.md",
            "reference/reascript/README.zh-CN.md",
            "reference/lua/README.md",
            "reference/lua/README.zh-CN.md",
            "reference/jsfx/README.md",
            "reference/jsfx/README.zh-CN.md",
        ),
    ),
}

_LEAK_RES = (
    ("personal_home_path", re.compile(r"(?<![A-Za-z0-9_])(?:/" + "Users/[A-Za-z0-9._-]+/|/" + "home/[A-Za-z0-9._-]+/)")),
    ("private_network_host", re.compile(r"(?<![0-9.])(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})(?![0-9.])|\b[a-z0-9-]+\.(?:internal|corp|localdomain)\b", re.I)),
    ("credential_token", re.compile(r"\b(?:sk-[A-Za-z0-9]{20,}|AK" + r"IA[0-9A-Z]{16}|gh" + r"p_[A-Za-z0-9]{20,})\b|-----BEGIN [A-Z ]*PRIVATE KEY-----")),
)


def _tracked_files(root: Path) -> list[str]:
    if (root / ".git").exists():
        out = subprocess.check_output(["git", "-C", str(root), "ls-files"], text=True)
        return [rel for rel in out.splitlines() if rel and (root / rel).is_file()]
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file())


def check_binary_assets(root: Path, tracked: list[str] | None = None) -> list[str]:
    files = tracked if tracked is not None else _tracked_files(root)
    errors: list[str] = []
    for rel in files:
        if rel in ALLOWED_BINARY_ASSETS:
            continue
        p = root / rel
        raw = p.read_bytes()
        if p.suffix.lower() in BINARY_SUFFIXES or b"\x00" in raw[:8192]:
            errors.append(
                f"[AG-GATE-01] Unauthorized binary asset '{rel}' | Why: Git history and wheels/clones must stay lightweight and free of unreviewed binaries | Fix: Host screenshots/audio externally or generate them under git-ignored demo/."
            )
    return errors


def check_public_hygiene(root: Path, tracked: list[str] | None = None) -> list[str]:
    files = tracked if tracked is not None else _tracked_files(root)
    errors: list[str] = []
    for rel in files:
        if any(rel == pfx.rstrip("/") or rel.startswith(pfx) for pfx in FORBIDDEN_TRACKED_PREFIXES):
            errors.append(
                f"[AG-GATE-02] Forbidden local/runtime artifact tracked at '{rel}' | Why: Run outputs, virtualenvs, and host bundles must never ship in Git | Fix: Remove '{rel}' from Git tracking and keep it in .gitignore."
            )
            continue
        if rel in ALLOWED_BINARY_ASSETS:
            continue
        text = (root / rel).read_text(encoding="utf-8", errors="surrogateescape")
        for label, pat in _LEAK_RES:
            m = pat.search(text)
            if m:
                line_no = text.count("\n", 0, m.start()) + 1
                errors.append(
                    f"[AG-GATE-02] {label} '{m.group(0)}' in {rel}:{line_no} | Why: Public repository files must never leak personal paths, internal hosts, or credentials | Fix: Replace with portable relative paths or environment variables."
                )
    return errors


def check_no_syspath_hack(root: Path, tracked: list[str] | None = None) -> list[str]:
    files = tracked if tracked is not None else _tracked_files(root)
    errors: list[str] = []
    for rel in files:
        if not rel.endswith(".py") or not rel.startswith(("packages/", "tests/")):
            continue
        tree = ast.parse((root / rel).read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"insert", "append", "extend"}
                and isinstance(node.func.value, ast.Attribute)
                and node.func.value.attr == "path"
                and isinstance(node.func.value.value, ast.Name)
                and node.func.value.value.id == "sys"
            ):
                errors.append(
                    f"[AG-GATE-03] sys.path.{node.func.attr}() mutation in {rel}:{node.lineno} | Why: Tests and packages must resolve installed distributions via src/ layout without checkout-specific sys.path hacks | Fix: Install packages into the active venv and import normally."
                )
    return errors


def _heading_levels(md_path: Path, max_level: int = 3) -> list[int]:
    levels: list[int] = []
    in_fence = False
    for line in md_path.read_text(encoding="utf-8").splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if not in_fence and line.startswith("#"):
            lvl = len(line) - len(line.lstrip("#"))
            if lvl <= max_level:
                levels.append(lvl)
    return levels


def check_bilingual_parity(root: Path, pairs: tuple[tuple[str, str], ...] = BILINGUAL_PAIRS) -> list[str]:
    errors: list[str] = []
    for en_rel, zh_rel in pairs:
        en_p, zh_p = root / en_rel, root / zh_rel
        if not en_p.is_file() or not zh_p.is_file():
            errors.append(
                f"[AG-GATE-04] Missing bilingual pair ({en_rel}, {zh_rel}) | Why: English and Chinese guides must ship together | Fix: Create or restore both paired files."
            )
            continue
        en_lvls, zh_lvls = _heading_levels(en_p), _heading_levels(zh_p)
        if en_lvls != zh_lvls:
            errors.append(
                f"[AG-GATE-04] Heading structure mismatch between {en_rel} ({en_lvls}) and {zh_rel} ({zh_lvls}) | Why: Readers switching languages must land on identical section structure and order | Fix: Synchronize Markdown headings across both language files."
            )
    return errors


def check_skill_bundle_hygiene(root: Path) -> list[str]:
    errors: list[str] = []
    agents_root = root / "integrations/agents"
    bundle_root = agents_root / "reaper-agent-cli"
    skill_md = bundle_root / "SKILL.md"
    if not skill_md.is_file():
        return ["[AG-GATE-05] Missing integrations/agents/reaper-agent-cli/SKILL.md | Why: Standalone agent bundle requires SKILL.md | Fix: Restore SKILL.md with valid YAML frontmatter."]
    txt = skill_md.read_text(encoding="utf-8")
    fm = re.match(r"\A---\n(.*?)\n---\n", txt, re.S)
    if not fm:
        errors.append("[AG-GATE-05] SKILL.md missing YAML frontmatter | Why: Harnesses discover skills via --- frontmatter --- | Fix: Add name and description fields in top YAML frontmatter.")
    else:
        body = fm.group(1)
        name_m = re.search(r"^name:\s*(\S+)\s*$", body, re.M)
        desc_m = re.search(r"^description:\s*(.+)$", body, re.M)
        if not name_m or name_m.group(1) != "reaper-agent-cli" or not desc_m or len(desc_m.group(1).strip()) > 1024:
            errors.append("[AG-GATE-05] Invalid SKILL.md frontmatter name/description | Why: Skill discovery requires name: reaper-agent-cli and concise description <=1024 chars | Fix: Correct YAML frontmatter fields.")
    for p in agents_root.rglob("*"):
        if not p.is_file():
            continue
        if p.name in FORBIDDEN_SKILL_RUNTIME_NAMES or "stdlib" in p.parts:
            errors.append(
                f"[AG-GATE-05] Duplicate vendored runtime asset '{p.relative_to(root).as_posix()}' | Why: Canonical Lua templates and JSON indexes live solely in packages/reacli/src/rac/data/ | Fix: Read runtime assets from the installed rac package instead of duplicating them in integrations/agents/."
            )
    resolved_bundle = bundle_root.resolve()
    for md in bundle_root.rglob("*.md"):
        in_fence = False
        for line_no, line in enumerate(md.read_text(encoding="utf-8").splitlines(), 1):
            if line.lstrip().startswith(("```", "~~~")):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for target in re.findall(r"\]\((<[^>]+>|[^\s)]+)(?:\s+[^)]*)?\)", line):
                target = target.strip("<>")
                if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:|^#|^/", target):
                    continue
                rel_t = unquote(target.split("#")[0].split("?")[0])
                if not rel_t:
                    continue
                dest = (md.parent / rel_t).resolve()
                if not dest.exists() or (dest != resolved_bundle and resolved_bundle not in dest.parents):
                    errors.append(
                        f"[AG-GATE-05] Escaping or broken bundle link '{target}' in {md.relative_to(root).as_posix()}:{line_no} | Why: reaper-agent-cli.zip is distributed standalone outside the monorepo | Fix: Keep links inside integrations/agents/reaper-agent-cli/ or use external URLs."
                    )
    return errors


def check_prose_budgets(
    root: Path,
    single_budgets: dict[str, int] = PROSE_SINGLE_BUDGETS,
    group_budgets: dict[str, tuple[int, tuple[str, ...]]] = PROSE_GROUP_BUDGETS,
) -> list[str]:
    errors: list[str] = []
    for rel, limit in single_budgets.items():
        p = root / rel
        if not p.is_file():
            errors.append(f"[AG-GATE-06] Missing required agent/contributor contract '{rel}' | Why: Concise root routing prevents context bloat | Fix: Create '{rel}' within {limit} bytes.")
            continue
        size = p.stat().st_size
        if size > limit:
            errors.append(f"[AG-GATE-06] '{rel}' is {size} bytes (budget <={limit} B) | Why: Excess unstructured prose wastes agent context and drifts from code | Fix: Move enforceable rules into tests and prune duplicate prose.")
    for group_name, (limit, members) in group_budgets.items():
        total = sum((root / m).stat().st_size for m in members if (root / m).is_file())
        if total > limit:
            errors.append(f"[AG-GATE-06] Prose group '{group_name}' is {total} bytes (budget <={limit} B) | Why: Auxiliary skill/handbook prose must stay compact | Fix: Deduplicate statements already covered by SKILL.md or automated gates.")
    return errors


def check_pypi_readme_self_contained(root: Path) -> list[str]:
    errors: list[str] = []
    targets = (
        "packages/reacli/README.md",
        "packages/reacli/README.zh-CN.md",
        "packages/reacli/CONTRIBUTING.md",
        "packages/reaper-parser/README.md",
    )
    for rel in targets:
        p = root / rel
        if not p.is_file():
            errors.append(f"[AG-GATE-07] Missing PyPI doc '{rel}' | Why: Distribution archives require standalone README/guide files | Fix: Create '{rel}' with absolute URLs.")
            continue
        txt = p.read_text(encoding="utf-8")
        in_fence = False
        for line_no, line in enumerate(txt.splitlines(), 1):
            if line.lstrip().startswith(("```", "~~~")):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            for link in re.findall(r"\]\((<[^>]+>|[^\s)]+)(?:\s+[^)]*)?\)", line):
                clean = link.strip("<>")
                if not re.match(r"^(?:https?://|#)", clean):
                    errors.append(f"[AG-GATE-07] Relative link '{clean}' in {rel}:{line_no} | Why: Relative Markdown links return 404 on PyPI project pages | Fix: Replace with full https://github.com/DDDPG/Rea-Cli/blob/main/... URL.")
    reacli_readme = root / "packages/reacli/README.md"
    if reacli_readme.is_file():
        body = reacli_readme.read_text(encoding="utf-8")
        missing = [tok for tok in ("reacli check", "rpp inspect", "reacli run", "reacli render") if tok not in body]
        if missing:
            errors.append(f"[AG-GATE-07] packages/reacli/README.md missing 0.2.0 fast-path docs: {missing} | Why: PyPI users read packages/reacli/README.md first | Fix: Document current CLI fast paths in packages/reacli/README.md.")
    return errors


def check_pypi_metadata_complete(root: Path) -> list[str]:
    errors: list[str] = []
    req_fields = ("name", "description", "requires-python", "readme", "authors", "license-files", "keywords", "classifiers")
    req_urls = ("Homepage", "Repository", "Documentation", "Issues", "Changelog")
    for rel in ("packages/reacli/pyproject.toml", "packages/reaper-parser/pyproject.toml"):
        p = root / rel
        if not p.is_file():
            errors.append(f"[AG-GATE-08] Missing '{rel}' | Why: PyPI distributions require pyproject.toml metadata | Fix: Restore '{rel}'.")
            continue
        proj = tomllib.loads(p.read_text(encoding="utf-8")).get("project", {})
        miss = [k for k in req_fields if not proj.get(k)]
        urls = proj.get("urls") or {}
        miss_urls = [u for u in req_urls if not urls.get(u)]
        if miss or miss_urls:
            errors.append(f"[AG-GATE-08] Incomplete PyPI metadata in {rel}: fields={miss} urls={miss_urls} | Why: Missing PyPI fields/links leave package pages bare and unnavigable | Fix: Populate all required [project] fields and [project.urls] in {rel}.")
    return errors


PY311_ONLY_IMPORTS = {
    ("tomllib", None): "tomllib",
    ("datetime", "UTC"): "datetime.UTC",
    ("enum", "StrEnum"): "enum.StrEnum",
    ("typing", "Self"): "typing.Self",
    ("contextlib", "chdir"): "contextlib.chdir",
    ("itertools", "batched"): "itertools.batched",
}


def _split_workflow_jobs(text: str) -> dict[str, str]:
    jobs: dict[str, list[str]] = {}
    in_jobs = False
    cur: str | None = None
    for line in text.splitlines():
        if re.match(r"^jobs:\s*$", line):
            in_jobs = True
            cur = None
            continue
        if in_jobs and line and not line[0].isspace() and not line.startswith("#"):
            in_jobs = False
            cur = None
            continue
        if not in_jobs:
            continue
        m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if m:
            cur = m.group(1)
            jobs[cur] = []
        elif cur is not None:
            jobs[cur].append(line)
    return {k: "\n".join(v) for k, v in jobs.items()}


def _has_import_fallback(node: ast.Try) -> bool:
    for h in node.handlers:
        if h.type is None:
            return True
        names = [h.type] if not isinstance(h.type, ast.Tuple) else list(h.type.elts)
        if any(isinstance(n, ast.Name) and n.id in ("ImportError", "ModuleNotFoundError", "Exception") for n in names):
            return True
    return False


def check_python_310_compat(root: Path, tracked: list[str] | None = None) -> list[str]:
    errors: list[str] = []
    files = tracked if tracked is not None else _tracked_files(root)
    for rel in files:
        if not rel.endswith(".py"):
            continue
        p = root / rel
        if not p.is_file():
            continue
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"), filename=rel)
        except SyntaxError:
            continue
        guarded: set[int] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Try) and _has_import_fallback(node):
                for stmt in node.body:
                    for sub in ast.walk(stmt):
                        if isinstance(sub, (ast.Import, ast.ImportFrom)):
                            guarded.add(id(sub))
        for node in ast.walk(tree):
            if id(node) in guarded:
                continue
            if isinstance(node, ast.Import):
                for a in node.names:
                    if (a.name, None) in PY311_ONLY_IMPORTS:
                        sym = PY311_ONLY_IMPORTS[(a.name, None)]
                        errors.append(
                            f"[AG-GATE-11] Unguarded Python 3.11+ import '{sym}' in {rel}:{node.lineno} | Why: Repo declares requires-python >=3.10 and runs CI on Python 3.10 | Fix: Guard '{sym}' with try/except ModuleNotFoundError fallback (e.g. tomli) or use a Python 3.10 stdlib equivalent."
                        )
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    sym = PY311_ONLY_IMPORTS.get((node.module, None)) or PY311_ONLY_IMPORTS.get((node.module, a.name))
                    if sym:
                        errors.append(
                            f"[AG-GATE-11] Unguarded Python 3.11+ import '{sym}' in {rel}:{node.lineno} | Why: Repo declares requires-python >=3.10 and runs CI on Python 3.10 | Fix: Guard '{sym}' with try/except ModuleNotFoundError fallback (e.g. tomli) or use a Python 3.10 stdlib equivalent."
                        )
    return errors


def check_github_release_ci_readiness(root: Path) -> list[str]:
    errors: list[str] = []
    ci_p = root / ".github/workflows/ci.yml"
    pub_p = root / ".github/workflows/publish.yml"
    for rel in (".github/workflows/ci.yml", ".github/workflows/publish.yml", ".github/release.yml", "CODE_OF_CONDUCT.md"):
        if not (root / rel).is_file():
            errors.append(f"[AG-GATE-09] Missing GitHub release/governance file '{rel}' | Why: Mature OSS releases require CI, publish automation, release categories, and community standards | Fix: Add '{rel}'.")
    if ci_p.is_file():
        ci_txt = ci_p.read_text(encoding="utf-8")
        req_ci = ("actions/setup-node", "brew --prefix lua@5.4", "SHA256SUMS.txt", "check_publish.py", "fastpath_020.py", "rpp inspect")
        if miss := [t for t in req_ci if t not in ci_txt]:
            errors.append(f"[AG-GATE-09] .github/workflows/ci.yml missing 0.2.0 checks: {miss} | Why: CI must explicitly provision Node/Lua and validate 0.2.0 wheel fast paths and checksums | Fix: Update .github/workflows/ci.yml with missing checks.")
    if pub_p.is_file():
        pub_txt = pub_p.read_text(encoding="utf-8")
        req_pub = ("publish-parser:", "publish-reacli:", "verify-install:", "github-release:", "SHA256SUMS.txt", "reaper-agent-cli.zip")
        if miss := [t for t in req_pub if t not in pub_txt]:
            errors.append(f"[AG-GATE-09] .github/workflows/publish.yml missing release stages: {miss} | Why: Ecosystem releases must publish reaper-parser before reacli, verify installation, and attach assets to GitHub Releases | Fix: Update .github/workflows/publish.yml.")
    for wf_rel in (".github/workflows/ci.yml", ".github/workflows/publish.yml"):
        wf_p = root / wf_rel
        if not wf_p.is_file():
            continue
        for job_name, body in _split_workflow_jobs(wf_p.read_text(encoding="utf-8")).items():
            needs_lua = bool(re.search(r"\b(?:rac|reacli)\s+check\b|pytest\s+-m\s+['\"]not live['\"]", body))
            has_lua = "lua5.4" in body or "lua@5.4" in body
            if needs_lua and not has_lua:
                errors.append(
                    f"[AG-GATE-09] Workflow job '{wf_rel}:{job_name}' runs Lua checks without installing lua5.4 | Why: rac check and offline Lua tests require luac5.4 on clean CI runners | Fix: Install lua5.4 (apt) or lua@5.4 (brew) in job '{job_name}'."
                )
    return errors


def check_landing_page_parity(root: Path) -> list[str]:
    errors: list[str] = []
    for rel, mig in (("docs/index.html", "docs/migration-0.2.0.zh-CN.md"), ("docs/en/index.html", "docs/migration-0.2.0.md")):
        p = root / rel
        if not p.is_file():
            errors.append(f"[AG-GATE-10] Missing landing page '{rel}' | Why: GitHub Pages serves bilingual landing pages | Fix: Restore '{rel}'.")
            continue
        txt = p.read_text(encoding="utf-8")
        plain = re.sub(r"<[^>]+>", "", txt)
        if "blob/HEAD/" in txt:
            errors.append(f"[AG-GATE-10] Inconsistent 'blob/HEAD/' link in {rel} | Why: Landing pages must target canonical 'blob/main/' links consistently | Fix: Replace 'blob/HEAD/' with 'blob/main/' in {rel}.")
        if miss := [t for t in ("0.2.0", "reacli rpp inspect", "reacli check", "reacli run") if t not in plain] + ([] if mig in txt else [mig]):
            errors.append(f"[AG-GATE-10] Landing page {rel} missing 0.2.0 guidance: {miss} | Why: Public landing pages must reflect current release workflows and migration guide | Fix: Update {rel}.")
    return errors


def test_agentic_gates_reject_bad_cases_and_accept_valid_cases(tmp_path: Path) -> None:
    bad = tmp_path / "bad_repo"
    (bad / "docs/assets").mkdir(parents=True)
    (bad / "docs/assets/reacli-icon.png").write_bytes(b"\x89PNG\r\n")
    (bad / "docs/extra.png").write_bytes(b"\x89PNG\r\n")
    (bad / "runs/r_1").mkdir(parents=True)
    (bad / "runs/r_1/proof.json").write_text("{}", encoding="utf-8")
    leak_path = "/" + "Users/alice/secret.rpp"
    leak_key = "sk-" + ("A1b2C3d4E5f6G7h8I9j0K1")
    (bad / "notes.md").write_text(f"path {leak_path} key {leak_key}\n", encoding="utf-8")
    (bad / "packages/pkg").mkdir(parents=True)
    (bad / "packages/pkg/mod.py").write_text("import sys\nsys.path.insert(0, '..')\n", encoding="utf-8")
    (bad / "README.md").write_text("# Title\n## A\n## B\n", encoding="utf-8")
    (bad / "README.zh-CN.md").write_text("# 标题\n## 甲\n", encoding="utf-8")
    b_skill = bad / "integrations/agents/reaper-agent-cli"
    b_skill.mkdir(parents=True)
    (b_skill / "SKILL.md").write_text("# No frontmatter\nSee [api](../../docs/api.md)\n", encoding="utf-8")
    (b_skill / "api_index.json").write_text("{}", encoding="utf-8")
    (bad / "CONTRIBUTING.md").write_text("x" * 5000, encoding="utf-8")

    assert check_binary_assets(bad) and "AG-GATE-01" in check_binary_assets(bad)[0]
    hyg = check_public_hygiene(bad)
    assert len(hyg) >= 3 and all("AG-GATE-02" in e for e in hyg)
    assert check_no_syspath_hack(bad) and "AG-GATE-03" in check_no_syspath_hack(bad)[0]
    assert check_bilingual_parity(bad, (("README.md", "README.zh-CN.md"),))
    sk_errs = check_skill_bundle_hygiene(bad)
    assert len(sk_errs) >= 3 and all("AG-GATE-05" in e for e in sk_errs)
    pr_errs = check_prose_budgets(bad, {"AGENTS.md": 500, "CONTRIBUTING.md": 1000}, {})
    assert len(pr_errs) == 2 and all("AG-GATE-06" in e for e in pr_errs)

    good = tmp_path / "good_repo"
    (good / "docs/assets").mkdir(parents=True)
    (good / "docs/assets/reacli-icon.png").write_bytes(b"\x89PNG\r\n")
    (good / "packages/pkg").mkdir(parents=True)
    (good / "packages/pkg/mod.py").write_text("VALUE = 1\n", encoding="utf-8")
    (good / "README.md").write_text("# Title\n## Install\n", encoding="utf-8")
    (good / "README.zh-CN.md").write_text("# 标题\n## 安装\n", encoding="utf-8")
    g_skill = good / "integrations/agents/reaper-agent-cli"
    (g_skill / "reference").mkdir(parents=True)
    (g_skill / "reference/setup.md").write_text("# Setup\n", encoding="utf-8")
    (g_skill / "SKILL.md").write_text("---\nname: reaper-agent-cli\ndescription: Clean skill.\n---\nSee [setup](reference/setup.md)\n", encoding="utf-8")
    (good / "AGENTS.md").write_text("# Agents\n", encoding="utf-8")
    (good / "CONTRIBUTING.md").write_text("# Contributing\n", encoding="utf-8")

    assert check_binary_assets(good) == []
    assert check_public_hygiene(good) == []
    assert check_no_syspath_hack(good) == []
    assert check_bilingual_parity(good, (("README.md", "README.zh-CN.md"),)) == []
    assert check_skill_bundle_hygiene(good) == []
    assert check_prose_budgets(good, {"AGENTS.md": 500, "CONTRIBUTING.md": 1000}, {"refs": (500, ("integrations/agents/reaper-agent-cli/reference/setup.md",))}) == []


def test_release_readiness_gates_reject_bad_and_accept_valid(tmp_path: Path) -> None:
    bad = tmp_path / "bad_rel"
    (bad / "packages/reacli").mkdir(parents=True)
    (bad / "packages/reaper-parser").mkdir(parents=True)
    (bad / "packages/reacli/README.md").write_text("See [MIT](../../LICENSE)\n", encoding="utf-8")
    (bad / "packages/reacli/README.zh-CN.md").write_text("See [MIT](../../LICENSE)\n", encoding="utf-8")
    (bad / "packages/reacli/CONTRIBUTING.md").write_text("See [guide](../../CONTRIBUTING.md)\n", encoding="utf-8")
    (bad / "packages/reaper-parser/README.md").write_text("See [MIT](../../LICENSE)\n", encoding="utf-8")
    (bad / "packages/reacli/pyproject.toml").write_text('[project]\nname = "reacli"\n', encoding="utf-8")
    (bad / "packages/reaper-parser/pyproject.toml").write_text('[project]\nname = "reaper-parser"\n', encoding="utf-8")
    (bad / ".github/workflows").mkdir(parents=True)
    (bad / ".github/workflows/ci.yml").write_text(
        "name: bad\njobs:\n  rac:\n    steps:\n      - run: brew --prefix lua@5.4\n  release:\n    steps:\n      - run: python -m rac check ok.lua --headless\n",
        encoding="utf-8",
    )
    (bad / ".github/workflows/publish.yml").write_text("name: old\n", encoding="utf-8")
    (bad / "tools").mkdir(parents=True)
    (bad / "tools/bad_py311.py").write_text("import tomllib\nfrom datetime import UTC\n", encoding="utf-8")
    (bad / "docs/en").mkdir(parents=True)
    (bad / "docs/index.html").write_text('<a href="https://github.com/DDDPG/Rea-Cli/blob/HEAD/LICENSE">MIT</a>', encoding="utf-8")
    (bad / "docs/en/index.html").write_text('<a href="https://github.com/DDDPG/Rea-Cli/blob/HEAD/LICENSE">MIT</a>', encoding="utf-8")

    assert len(check_pypi_readme_self_contained(bad)) >= 5
    assert len(check_pypi_metadata_complete(bad)) == 2
    ci_bad_errs = check_github_release_ci_readiness(bad)
    assert len(ci_bad_errs) >= 5 and any("without installing lua5.4" in e for e in ci_bad_errs)
    assert len(check_landing_page_parity(bad)) >= 4
    py310_bad_errs = check_python_310_compat(bad)
    assert len(py310_bad_errs) == 2 and all("AG-GATE-11" in e for e in py310_bad_errs)

    good = tmp_path / "good_rel"
    (good / "packages/reacli").mkdir(parents=True)
    (good / "packages/reaper-parser").mkdir(parents=True)
    ok_readme = "[MIT](https://github.com/DDDPG/Rea-Cli/blob/main/LICENSE)\nreacli check\nrpp inspect\nreacli run\nreacli render\n"
    (good / "packages/reacli/README.md").write_text(ok_readme, encoding="utf-8")
    (good / "packages/reacli/README.zh-CN.md").write_text(ok_readme, encoding="utf-8")
    (good / "packages/reacli/CONTRIBUTING.md").write_text("[guide](https://github.com/DDDPG/Rea-Cli/blob/main/CONTRIBUTING.md)\n", encoding="utf-8")
    (good / "packages/reaper-parser/README.md").write_text("[MIT](https://github.com/DDDPG/Rea-Cli/blob/main/LICENSE)\n", encoding="utf-8")
    ok_toml = (
        '[project]\nname = "pkg"\ndescription = "d"\nrequires-python = ">=3.10"\nreadme = "README.md"\n'
        'authors = [{name = "c"}]\nlicense-files = ["LICENSE"]\nkeywords = ["k"]\nclassifiers = ["c"]\n'
        '[project.urls]\nHomepage = "https://x"\nRepository = "https://x"\nDocumentation = "https://x"\nIssues = "https://x"\nChangelog = "https://x"\n'
    )
    (good / "packages/reacli/pyproject.toml").write_text(ok_toml, encoding="utf-8")
    (good / "packages/reaper-parser/pyproject.toml").write_text(ok_toml, encoding="utf-8")
    (good / ".github/workflows").mkdir(parents=True)
    (good / ".github/workflows/ci.yml").write_text(
        "name: ok\njobs:\n  rac:\n    steps:\n      - run: brew --prefix lua@5.4\n      - run: python -m pytest -m 'not live'\n  release:\n    steps:\n      - uses: actions/setup-node\n      - run: sudo apt-get install -y lua5.4\n      - run: SHA256SUMS.txt check_publish.py fastpath_020.py rpp inspect rac check ok.lua\n",
        encoding="utf-8",
    )
    (good / ".github/workflows/publish.yml").write_text(
        "name: ok\njobs:\n  build:\n    steps:\n      - run: sudo apt-get install -y lua5.4\n      - run: python -m pytest -m 'not live'\n      - run: SHA256SUMS.txt reaper-agent-cli.zip\n  publish-parser:\n    steps: []\n  publish-reacli:\n    steps: []\n  verify-install:\n    steps: []\n  github-release:\n    steps: []\n",
        encoding="utf-8",
    )
    (good / "tools").mkdir(parents=True)
    (good / "tools/ok_py310.py").write_text("try:\n    import tomllib\nexcept ModuleNotFoundError:\n    import tomli as tomllib\n", encoding="utf-8")
    (good / ".github/release.yml").write_text("changelog:\n", encoding="utf-8")
    (good / "CODE_OF_CONDUCT.md").write_text("# CoC\n", encoding="utf-8")
    (good / "docs/en").mkdir(parents=True)
    (good / "docs/index.html").write_text('<a href="https://github.com/DDDPG/Rea-Cli/blob/main/docs/migration-0.2.0.zh-CN.md">0.2.0</a><span>reacli</span> rpp inspect <span>reacli</span> check <span>reacli</span> run', encoding="utf-8")
    (good / "docs/en/index.html").write_text('<a href="https://github.com/DDDPG/Rea-Cli/blob/main/docs/migration-0.2.0.md">0.2.0</a><span>reacli</span> rpp inspect <span>reacli</span> check <span>reacli</span> run', encoding="utf-8")

    assert check_pypi_readme_self_contained(good) == []
    assert check_pypi_metadata_complete(good) == []
    assert check_github_release_ci_readiness(good) == []
    assert check_landing_page_parity(good) == []
    assert check_python_310_compat(good) == []


def test_repository_enforces_all_clean_agentic_repo_gates() -> None:
    tracked = _tracked_files(ROOT)
    failures = [
        *check_binary_assets(ROOT, tracked),
        *check_public_hygiene(ROOT, tracked),
        *check_no_syspath_hack(ROOT, tracked),
        *check_bilingual_parity(ROOT),
        *check_skill_bundle_hygiene(ROOT),
        *check_prose_budgets(ROOT),
        *check_pypi_readme_self_contained(ROOT),
        *check_pypi_metadata_complete(ROOT),
        *check_github_release_ci_readiness(ROOT),
        *check_landing_page_parity(ROOT),
        *check_python_310_compat(ROOT, tracked),
    ]
    if failures:
        pytest.fail("\n".join(failures))
