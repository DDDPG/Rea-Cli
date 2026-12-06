from __future__ import annotations

import json
import math
from pathlib import Path

from rac.runner.runner import _validate_proof


class ProofCheckError(AssertionError):
    pass


def proof_check(proof) -> None:
    data = json.loads(Path(proof).expanduser().read_text(encoding="utf-8")) if isinstance(proof, (str, Path)) else proof.to_dict() if hasattr(proof, "to_dict") else proof
    if err := _validate_proof(data):
        raise ProofCheckError(err)
    ts = []
    for idx, entry in enumerate(data.get("log", [])):
        if not isinstance(entry, dict):
            raise ProofCheckError(f"log[{idx}] is not an object")
        t_ms = entry.get("t_ms", 0)
        if isinstance(t_ms, bool) or not isinstance(t_ms, (int, float)) or not math.isfinite(float(t_ms)) or t_ms < 0:
            raise ProofCheckError(f"log[{idx}].t_ms invalid: {t_ms!r}")
        ts.append(float(t_ms))
    if ts != sorted(ts):
        raise ProofCheckError("log t_ms not monotonic")


def state_delta(proof_a, proof_b) -> dict:
    sa, sb = proof_a.state, proof_b.state
    return {k: (sa.get(k), sb.get(k)) for k in set(sa) | set(sb) if sa.get(k) != sb.get(k) and k not in ("project_path", "dirty")}


def is_noop_sequence(proofs: list, window: int = 3) -> bool:
    if isinstance(window, bool) or not isinstance(window, int) or window < 1:
        raise ValueError(f"window must be an integer >= 1, got {window!r}")
    tail = proofs[-window:] if len(proofs) >= window else []
    return bool(tail) and all(getattr(p, "ok", False) and getattr(p, "state_hash", None) for p in tail) and len({p.state_hash for p in tail}) == 1
