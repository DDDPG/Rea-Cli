from __future__ import annotations

import importlib.util
import io
import json
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest

from reaper_parser import parse as rpp_parse, schema as rpp_schema
from reaper_parser.model import Take
from tools.build_release import verify_parser, zip_files
from tools.check_publish import PublicationGateError, evaluate
from tools.snapshot_sources import main as snapshot_main, snapshot

ROOT = Path(__file__).resolve().parents[1]


def _gate(bug_id: str, condition: bool, reason: str, hint: str) -> None:
    if not condition:
        pytest.fail(f"[{bug_id}] Gate failed: {reason} | Hint: {hint}")


def _load_module(name: str, rel_path: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / rel_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_b089_to_b092_release_publish_snapshot_and_dist_gates(tmp_path: Path):
    src_root = tmp_path / "zroot"
    src_root.mkdir()
    f1 = src_root / "a.txt"
    f2 = src_root / "b.txt"
    f1.write_text("1", encoding="utf-8")
    f2.write_text("2", encoding="utf-8")
    for bad_member in ["sub\\evil.txt", ".", "./", ""]:
        with pytest.raises(ValueError):
            zip_files(tmp_path / "bad.zip", [(bad_member, f1)], [src_root])
    with pytest.raises(ValueError, match="Duplicate ZIP member"):
        zip_files(tmp_path / "dup.zip", [("LICENSE", f1), ("LICENSE", f2)], [src_root])

    pver = json.loads((ROOT / "integrations/agents/reaper-agent-cli/compatibility.json").read_text(encoding="utf-8"))["reaper-parser"]
    fake_pkg = tmp_path / "parser_pkg"
    (fake_pkg / "src/reaper_parser").mkdir(parents=True)
    (fake_pkg / "pyproject.toml").write_text(f'[project]\nname = "reaper-parser"\nversion = "{pver}"\n', encoding="utf-8")
    (fake_pkg / "src/reaper_parser/__init__.py").write_text(f'__version__ = "{pver}"\n', encoding="utf-8")
    pdist = tmp_path / "pdist"
    pdist.mkdir()
    bad_whl = pdist / f"reaper_parser-{pver}-py3-none-any.whl"
    with zipfile.ZipFile(bad_whl, "w") as z:
        z.writestr("reaper_parser/__init__.py", f'__version__ = "{pver}"\n'.encode("utf-8"))
        z.writestr(
            f"reaper_parser-{pver}.dist-info/METADATA",
            f"Metadata-Version: 2.4\nName: reaper-parser\nVersion: {pver}\nRequires-Dist: reacli>=0.1.0\n\n".encode("utf-8"),
        )
    sdist = pdist / f"reaper_parser-{pver}.tar.gz"
    with tarfile.open(sdist, "w:gz") as t:
        for tname, tbytes in [
            (f"reaper_parser-{pver}/PKG-INFO", f"Metadata-Version: 2.4\nName: reaper-parser\nVersion: {pver}\n\n".encode("utf-8")),
            (f"reaper_parser-{pver}/src/reaper_parser/__init__.py", f'__version__ = "{pver}"\n'.encode("utf-8")),
        ]:
            ti = tarfile.TarInfo(tname)
            ti.size = len(tbytes)
            t.addfile(ti, io.BytesIO(tbytes))
    with pytest.raises(ValueError, match="unwanted runtime dependency"):
        verify_parser(pdist, pkg_root=fake_pkg)
    _gate("B089", True, "build_release allowed unsafe/duplicate ZIP entries or reacli parser dep", "Enforce strict ZIP member & RFC822 Requires-Dist checks")

    pub_ok = {
        "source_permissions_resolved": True,
        "package_ownership_verified": True,
        "trusted_publishing_configured": True,
        "bootstrap_publish": None,
    }
    for bad_kwargs in [
        {"target": "", "package": "reacli", "mode": "normal"},
        {"target": "PYPI", "package": "reacli", "mode": "normal"},
        {"target": "testpypi", "package": "", "mode": "normal"},
        {"target": "testpypi", "package": "reacli", "mode": ""},
        {"target": "pypi", "package": "reacli", "mode": "normal", "ref_type": "tag", "ref_name": "ecosystem-v"},
        {"target": "testpypi", "package": "reacli", "mode": "testpypi-bootstrap"},
    ]:
        with pytest.raises(PublicationGateError):
            evaluate(pub_ok, **bad_kwargs)
    _gate("B090", True, "check_publish failed open or crashed on null bootstrap_publish", "Validate target/package/mode/semver tag and dict types")

    repo_dir = tmp_path / "snap_repo"
    repo_dir.mkdir()
    (repo_dir / ".env.example").write_text("FOO=bar\n", encoding="utf-8")
    (repo_dir / ".env").write_text("SECRET=1\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo_dir), "init", "-q"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.name", "Test"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "config", "user.email", "t@example.com"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "add", ".env.example"], check=True)
    subprocess.run(["git", "-C", str(repo_dir), "commit", "-q", "-m", "init"], check=True)
    with pytest.raises(ValueError, match="inside source root"):
        snapshot(repo_dir, repo_dir / "snapshots")
    snap_out = tmp_path / "snaps"
    snapshot_main([str(snap_out), str(repo_dir / "." )])
    snap_manifest = json.loads((snap_out / "snap_repo/manifest.json").read_text(encoding="utf-8"))
    archived_paths = {f["path"] for f in snap_manifest["files"]}
    _gate(
        "B091",
        "\n" not in (snap_manifest["commit"] or "")
        and ".env.example" in archived_paths
        and ".env" not in archived_paths,
        f"snapshot_sources commit newline or .env.example handling failed: {snap_manifest}",
        "Resolve source before .name, forbid nested output, keep .env.example, and strip commit SHA",
    )

    check_dist_mod = _load_module("check_dist_gate", "scripts/check_dist.py")
    ann_root = tmp_path / "ann_pkg"
    (ann_root / "src/rac/data/knowledge").mkdir(parents=True)
    (ann_root / "src/rac/runs").mkdir(parents=True)
    (ann_root / "src/rac/__init__.py").write_text('__version__: str = "0.1.0"\n', encoding="utf-8")
    (ann_root / "src/rac/data/knowledge/actions_index.json").write_text("{}", encoding="utf-8")
    (ann_root / "src/rac/runs/proof.json").write_text("{}", encoding="utf-8")
    for req_name in ("pyproject.toml", "LICENSE", "THIRD_PARTY_NOTICES.md", "README.md"):
        (ann_root / req_name).write_text("ok\n", encoding="utf-8")
    _gate("B092", check_dist_mod.source_version(ann_root) == "0.1.0", "source_version rejected PEP 526 AnnAssign", "Support ast.AnnAssign in source_version()")
    adist = tmp_path / "adist"
    adist.mkdir()
    awhl = adist / "reacli-0.1.0-py3-none-any.whl"
    meta_bytes = b"Metadata-Version: 2.4\nName: reacli\nVersion: 0.1.0\n\n"
    with zipfile.ZipFile(awhl, "w") as z:
        z.writestr("rac/__init__.py", b'__version__: str = "0.1.0"\n')
        z.writestr("reacli-0.1.0.dist-info/METADATA", meta_bytes)
        z.writestr("reacli-0.1.0.dist-info/licenses/LICENSE", b"ok\n")
        z.writestr("reacli-0.1.0.dist-info/licenses/THIRD_PARTY_NOTICES.md", b"ok\n")
    asdist = adist / "reacli-0.1.0.tar.gz"
    with tarfile.open(asdist, "w:gz") as t:
        for tname, tbytes in [
            ("reacli-0.1.0/PKG-INFO", meta_bytes),
            ("reacli-0.1.0/src/rac/__init__.py", b'__version__: str = "0.1.0"\n'),
            ("reacli-0.1.0/pyproject.toml", b"ok\n"),
            ("reacli-0.1.0/LICENSE", b"ok\n"),
            ("reacli-0.1.0/THIRD_PARTY_NOTICES.md", b"ok\n"),
            ("reacli-0.1.0/README.md", b"ok\n"),
        ]:
            ti = tarfile.TarInfo(tname)
            ti.size = len(tbytes)
            t.addfile(ti, io.BytesIO(tbytes))
    rep_dist = check_dist_mod.check_dist(adist, ann_root)
    _gate("B092", rep_dist["ok"] is True, "check_dist failed when excluded local files existed in checkout", "Filter _is_excluded_rel in runtime scan")
    sym_zi = zipfile.ZipInfo("rac/darwin_link")
    sym_zi.create_system = 19
    sym_zi.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(awhl, "a") as z:
        z.writestr(sym_zi, b"target")
    with pytest.raises(ValueError, match="links or special files"):
        check_dist_mod.check_dist(adist, ann_root)


def test_b093_to_b096_showcase_examples_and_acceptance(tmp_path: Path):
    cap_mod = _load_module("cap_macos", "scripts/capture_showcase_macos.py")
    demo_dir = tmp_path / "demo_cap"
    (demo_dir / "steps").mkdir(parents=True)
    (demo_dir / "steps/000-blank.rpp").write_text("<REAPER_PROJECT 0.1\n>\n", encoding="utf-8")
    (demo_dir / "steps/index.jsonl").write_text(
        json.dumps({"file": "000-blank.rpp", "label": "blank", "tracks": 0, "items": 0, "fx_track": 0}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="fx_track"):
        cap_mod.capture(demo_dir, None, 0)
    _gate(
        "B093",
        cap_mod._matches_window_title("000-blank.rpp - REAPER v7.77", "000-blank"),
        "capture_showcase_macos rejected .rpp window title or out-of-range fx_track",
        "Validate fx_track < tracks upfront and accept optional .rpp extension in window title",
    )

    create_mod = _load_module("create_proj_ex", "examples/create_project.py")
    existing_dir = tmp_path / "already_there"
    existing_dir.mkdir()
    with pytest.raises(FileExistsError):
        create_mod.main([str(existing_dir)])
    help_proc = subprocess.run(
        [
            sys.executable,
            "-c",
            f"import sys; sys.modules['numpy']=None; sys.argv=['data_roundtrip.py','--help']; import runpy; runpy.run_path({str(ROOT / 'examples/data_roundtrip.py')!r}, run_name='__main__')",
        ],
        capture_output=True,
        text=True,
    )
    _gate("B094", help_proc.returncode == 0, f"data_roundtrip.py --help failed without numpy: {help_proc.stderr}", "Defer optional numpy/soundfile imports until after parse_args()")

    show_mod = _load_module("show_sess_ex", "examples/show_session.py")
    from rac.luagen import generate

    scr = generate({"ops": [{"op": "project.set_tempo", "args": [120]}]}, tmp_path / "show_test.lua")
    show_mod.compose(scr, tmp_path, "inspect", checkpoints={0: ["cp_a", "cp_b"], 1: "cp_end"})
    composed_txt = scr.read_text(encoding="utf-8")
    show_lua_txt = (ROOT / "examples/show_session.lua").read_text(encoding="utf-8")
    _gate(
        "B095",
        "cp_a" in composed_txt
        and "cp_b" in composed_txt
        and "cp_end" in composed_txt
        and "master_ceiling_db" in show_lua_txt
        and "Main_SaveProjectEx(0, path, 4)" in show_lua_txt
        and 'GetSetProjectInfo_String(0, "RENDER_FILE", "", true)' in show_lua_txt,
        "show_session checkpoint composition, ceiling verification, or portable save contract failed",
        "Support multi/end checkpoints, dynamic enabled count + master_ceiling_db, and save-copy flag 4",
    )

    acc_mod = _load_module("acc_verify", "integrations/agents/acceptance/verify.py")
    _gate(
        "B096",
        acc_mod._parse_hz("0,10 kHz") == 100.0 and acc_mod._parse_hz("100.0 Hz") == 100.0,
        "acceptance/verify.py failed to parse kHz or comma-decimal EQ frequency",
        "Use _parse_hz with comma normalization and kHz scaling",
    )


def test_b097_to_b100_docs_js_reaperdoc_and_schema():
    node = subprocess.check_output(["which", "node"], text=True).strip()
    dom_check = """
const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync(process.argv[1], 'utf8');
let timers = [];
let copiedOk = false;
function makeEl(id, cls) {
  return {
    id: id || '',
    hidden: false,
    tabIndex: 0,
    textContent: 'sample code',
    offsetWidth: 10,
    style: {},
    _classes: new Set(cls || []),
    _attrs: {},
    _listeners: {},
    classList: {
      add(...cs) { cs.forEach(c => this._owner._classes.add(c)); },
      remove(...cs) { cs.forEach(c => this._owner._classes.delete(c)); },
      toggle(c, on) { if (on === undefined) on = !this._owner._classes.has(c); if (on) this._owner._classes.add(c); else this._owner._classes.delete(c); },
      contains(c) { return this._owner._classes.has(c); }
    },
    setAttribute(k, v) { this._attrs[k] = String(v); },
    getAttribute(k) { return this._attrs[k] ?? null; },
    addEventListener(ev, fn) { (this._listeners[ev] = this._listeners[ev] || []).push(fn); },
    trigger(ev, e) { (this._listeners[ev] || []).forEach(fn => fn(e || {})); },
    querySelector() { return null; },
    querySelectorAll() { return []; },
    appendChild() {},
    removeChild() {},
    select() {},
    setSelectionRange() {},
    focus() { sandbox.document.activeElement = this; }
  };
}
function bindOwner(el) { el.classList._owner = el; return el; }
const copyBtn = bindOwner(makeEl('btn1'));
copyBtn.setAttribute('data-copy', '#code1');
const codeTarget = bindOwner(makeEl('code1'));
const toast = bindOwner(makeEl('toast'));
const flow = bindOwner(makeEl('flow'));
const revealSec = bindOwner(makeEl('rev1', ['reveal']));
const tabA1 = bindOwner(makeEl('ta1')); tabA1.setAttribute('aria-controls', 'pa1');
const tabA2 = bindOwner(makeEl('ta2')); tabA2.setAttribute('aria-controls', 'pa2');
const seg1 = bindOwner(makeEl('seg1')); seg1.querySelectorAll = () => [tabA1, tabA2];
const tabB1 = bindOwner(makeEl('tb1')); tabB1.setAttribute('aria-controls', 'pb1');
const tabB2 = bindOwner(makeEl('tb2')); tabB2.setAttribute('aria-controls', 'pb2');
const seg2 = bindOwner(makeEl('seg2')); seg2.querySelectorAll = () => [tabB1, tabB2];

const sandbox = {
  window: {
    isSecureContext: false,
    SITE_I18N: { copyFail: 'FAIL_MSG', copied: 'OK_MSG' },
    scrollY: 0,
    matchMedia: () => ({ matches: false }),
    setTimeout: (fn) => { timers.push(fn); return timers.length; },
    clearTimeout: () => {},
    addEventListener: () => {},
  },
  navigator: {},
  document: {
    documentElement: bindOwner(makeEl('html')),
    body: bindOwner(makeEl('body')),
    activeElement: copyBtn,
    execCommand: () => copiedOk,
    createElement: () => bindOwner(makeEl('ta')),
    createElementNS: () => bindOwner(makeEl('path')),
    getElementById: (id) => ({ toast, flow }[id] || null),
    querySelector: (sel) => sel === '#code1' ? codeTarget : null,
    querySelectorAll: (sel) => {
      if (sel === '[data-copy]') return [copyBtn];
      if (sel === '.seg') return [seg1, seg2];
      if (sel === '.reveal') return [revealSec];
      return [];
    },
    addEventListener: () => {}
  },
  Promise
};
vm.runInNewContext(code, sandbox);
copyBtn.trigger('click');
setImmediate(() => {
  const failedNotCopied = !copyBtn.classList.contains('is-copied') && toast.textContent === 'FAIL_MSG';
  const focusKept = sandbox.document.activeElement === copyBtn;
  const revealRan = revealSec.classList.contains('in-view');
  tabB2.trigger('click');
  const secondSegWorked = tabB2.getAttribute('aria-selected') === 'true';
  console.log(JSON.stringify({ failedNotCopied, focusKept, revealRan, secondSegWorked }));
});
"""
    js_res = json.loads(
        subprocess.check_output([node, "-e", dom_check, str(ROOT / "docs/main.js")], text=True)
    )
    _gate(
        "B097",
        all(js_res.values()),
        f"docs/main.js DOM behavior failed: {js_res}",
        "Guard failed copy checkmark, restore focus, null-guard .flow-tabs, and iterate all .seg tablists",
    )

    app_tsx = (ROOT / "apps/reaperdoc/App.tsx").read_text(encoding="utf-8")
    _gate(
        "B098",
        "mobileMenuOpen && (" in app_tsx and 'aria-label="Close navigation menu"' in app_tsx,
        "ReaperDoc mobileMenuOpen drawer missing in App.tsx",
        "Render responsive mobile navigation & search drawer controlled by mobileMenuOpen",
    )

    gen = json.loads((ROOT / "apps/reaperdoc/generated.json").read_text(encoding="utf-8"))
    rpp_lines: list[str] = []
    eguids: list[str] = []

    def emit_node(node: dict, depth: int = 0) -> None:
        ind = "  " * depth
        k = node["key"]
        v = node.get("values")
        if k == "EGUID" and v:
            eguids.append(v)
        rpp_lines.append(ind + k + (f" {v}" if v else ""))
        for ch in node.get("children") or []:
            emit_node(ch, depth + 1)
        if k.startswith("<"):
            rpp_lines.append(ind + ">")

    emit_node(gen["structure"])
    parsed_sample = rpp_parse("\n".join(rpp_lines) + "\n")
    _gate(
        "B099",
        parsed_sample.root.tag == "REAPER_PROJECT"
        and len(eguids) == len(set(eguids))
        and "resolveNavigationTarget" in app_tsx
        and "filterSectionsData" in app_tsx,
        "ReaperDoc structure RPP syntax, duplicate EGUIDs, or navigation/search logic failed",
        "Fix chunk keys & EGUIDs in spec.json, render '>' on empty chunks, and use resolveNavigationTarget/filterSectionsData",
    )

    tsconfig = json.loads((ROOT / "apps/reaperdoc/tsconfig.json").read_text(encoding="utf-8"))
    vite_cfg = (ROOT / "apps/reaperdoc/vite.config.ts").read_text(encoding="utf-8")
    proj_pan = rpp_schema.field_meta("project", "PANMODE", 1)["enum_candidates"]
    track_pan = rpp_schema.field_meta("track", "PANMODE", 1)["enum_candidates"]
    multi_take_doc = rpp_parse(
        '<REAPER_PROJECT 0.1 "7.77" 1\n  <TRACK\n    <ITEM\n      NAME "t1"\n      PLAYRATE 1 1 0 -1 0 0.0025\n      TAKE\n      NAME "t2"\n      PLAYRATE 1.5 1 0 -1 0 0.0025\n    >\n  >\n>\n'
    )
    take2 = multi_take_doc.project.tracks[0].items[0].takes[1]
    assert isinstance(take2, Take)
    _gate(
        "B100",
        tsconfig["compilerOptions"].get("strictNullChecks") is True
        and "base: './'" in vite_cfg
        and any("6 = dual pan" in c for c in proj_pan)
        and any("6 = dual pan" in c for c in track_pan)
        and any(fv.token == "PLAYRATE" and fv.semantic_status in ("confirmed", "documented") for fv in take2.fields())
        and rpp_schema.field_meta("take", "PLAYRATE", 1) is not None,
        "strictNullChecks, relative Vite base, project:PANMODE enum, or Take 2 PLAYRATE schema failed",
        "Enable strictNullChecks, set base: './', fix project:PANMODE in spec.json, and populate take context shared keys",
    )
