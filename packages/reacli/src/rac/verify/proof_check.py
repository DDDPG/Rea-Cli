from __future__ import annotations

import json
import math
from pathlib import Path

from rac.runner.runner import _validate_proof


class ProofCheckError(AssertionError):
    pass


def proof_check(proof) -> None:
    if isinstance(proof, (str, Path)):
        data = json.loads(Path(proof).expanduser().read_text(encoding="utf-8"))
    elif hasattr(proof, "to_dict"):
        data = proof.to_dict()
    else:
        data = proof
    err = _validate_proof(data)
    if err:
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
    keys = set(sa) | set(sb)
    return {
        k: (sa.get(k), sb.get(k))
        for k in keys
        if sa.get(k) != sb.get(k) and k not in ("project_path", "dirty")
    }


def is_noop_sequence(proofs: list, window: int = 3) -> bool:
    if isinstance(window, bool) or not isinstance(window, int) or window < 1:
        raise ValueError(f"window must be an integer >= 1, got {window!r}")
    if len(proofs) < window:
        return False
    tail = proofs[-window:]
    if not all(getattr(p, "ok", False) and getattr(p, "state_hash", None) for p in tail):
        return False
    return len({p.state_hash for p in tail}) == 1
