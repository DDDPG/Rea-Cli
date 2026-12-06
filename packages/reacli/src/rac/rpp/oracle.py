from __future__ import annotations

from pathlib import Path

try:
    import rpp as perlence

    PERLENCE_AVAILABLE = True
except ImportError:
    perlence = None
    PERLENCE_AVAILABLE = False

from .parser import Element, parse


def _is_chunk_tuple(node: object) -> bool:
    return (
        isinstance(node, tuple)
        and len(node) == 4
        and node[0] == "__chunk__"
        and isinstance(node[1], str)
        and isinstance(node[2], tuple)
        and isinstance(node[3], tuple)
    )


def _norm_mine(node: Element):
    out = []
    for c in node.children:
        if isinstance(c, Element):
            out.append(_norm_mine(c))
        else:
            out.append(tuple([c.key] + c.values))
    return ("__chunk__", node.tag, tuple(node.attrs), tuple(out))


def _norm_perlence(el):
    out = []
    for c in el.children:
        if hasattr(c, "tag") and hasattr(c, "children"):
            out.append(_norm_perlence(c))
        elif isinstance(c, str):
            out.append((c,))
        else:
            out.append(tuple(str(v) for v in c))
    return ("__chunk__", el.tag, tuple(str(a) for a in el.attrib), tuple(out))


def oracle_diff(path: str | Path) -> list[str]:
    if not PERLENCE_AVAILABLE:
        raise RuntimeError("Perlence/rpp unavailable; install with: pip install 'reacli[oracle]'")
    text = Path(path).expanduser().read_text(encoding="utf-8")
    mine = _norm_mine(parse(text).root)
    theirs = _norm_perlence(perlence.loads(text))
    if mine == theirs:
        return []
    return _diff_nodes(mine, theirs, path_prefix="root")


def _diff_nodes(a, b, path_prefix: str, depth: int = 0) -> list[str]:
    diffs = []
    if depth > 6:
        return [f"{path_prefix}: subtree mismatch (deep)"]
    if a[1] != b[1]:
        return [f"{path_prefix}: tag {a[1]!r} != {b[1]!r}"]
    if a[2] != b[2]:
        diffs.append(f"{path_prefix}/{a[1]}: attrs {a[2]!r} != {b[2]!r}")
    ca, cb = a[3], b[3]
    if len(ca) != len(cb):
        diffs.append(f"{path_prefix}/{a[1]}: children count {len(ca)} != {len(cb)}")
    for i, (x, y) in enumerate(zip(ca, cb)):
        if x != y:
            if _is_chunk_tuple(x) and _is_chunk_tuple(y):
                diffs.extend(_diff_nodes(x, y, f"{path_prefix}/{a[1]}[{i}]", depth + 1))
            else:
                diffs.append(f"{path_prefix}/{a[1]}[{i}]: {x!r} != {y!r}")
            if len(diffs) > 10:
                diffs.append("... (truncated)")
                break
    return diffs
