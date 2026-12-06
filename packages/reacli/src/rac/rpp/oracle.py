from __future__ import annotations

from pathlib import Path

try:
    import rpp as perlence
    PERLENCE_AVAILABLE = True
except ImportError:
    perlence = None
    PERLENCE_AVAILABLE = False

from .parser import Element, parse


def _is_chunk_tuple(n: object) -> bool:
    return isinstance(n, tuple) and len(n) == 4 and n[0] == "__chunk__" and isinstance(n[1], str) and isinstance(n[2], tuple) and isinstance(n[3], tuple)


def _norm_mine(n: Element):
    return ("__chunk__", n.tag, tuple(n.attrs), tuple(_norm_mine(c) if isinstance(c, Element) else tuple([c.key] + c.values) for c in n.children))


def _norm_perlence(el):
    out = [
        _norm_perlence(c) if hasattr(c, "tag") and hasattr(c, "children") else (c,) if isinstance(c, str) else tuple(str(v) for v in c)
        for c in el.children
    ]
    return ("__chunk__", el.tag, tuple(str(a) for a in el.attrib), tuple(out))


def oracle_diff(path: str | Path) -> list[str]:
    if not PERLENCE_AVAILABLE:
        raise RuntimeError("Perlence/rpp unavailable; install with: pip install 'reacli[oracle]'")
    text = Path(path).expanduser().read_text(encoding="utf-8")
    mine, theirs = _norm_mine(parse(text).root), _norm_perlence(perlence.loads(text))
    return [] if mine == theirs else _diff_nodes(mine, theirs, "root")


def _diff_nodes(a, b, pfx: str, depth: int = 0) -> list[str]:
    if depth > 6:
        return [f"{pfx}: subtree mismatch (deep)"]
    if a[1] != b[1]:
        return [f"{pfx}: tag {a[1]!r} != {b[1]!r}"]
    diffs = ([f"{pfx}/{a[1]}: attrs {a[2]!r} != {b[2]!r}"] if a[2] != b[2] else []) + (
        [f"{pfx}/{a[1]}: children count {len(a[3])} != {len(b[3])}"] if len(a[3]) != len(b[3]) else []
    )
    for i, (x, y) in enumerate(zip(a[3], b[3])):
        if x != y:
            diffs.extend(_diff_nodes(x, y, f"{pfx}/{a[1]}[{i}]", depth + 1) if _is_chunk_tuple(x) and _is_chunk_tuple(y) else [f"{pfx}/{a[1]}[{i}]: {x!r} != {y!r}"])
            if len(diffs) > 10:
                return diffs + ["... (truncated)"]
    return diffs
