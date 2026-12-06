from __future__ import annotations

import argparse
import json
from pathlib import Path

from rac.luagen import generate
from rac.resources import export_resources
from rac.rpp import parse
from rac.runner import run
from rac.verify import expect
from rac.verify.expect import ExpectError


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("output_directory")
    args = parser.parse_args(argv)
    target = Path(args.output_directory).expanduser()
    if target.exists() or target.is_symlink():
        raise FileExistsError(f"Output directory must not already exist: {target}")
    output = export_resources(target)
    script = generate(
        {
            "ops": [
                {"op": "track.create", "args": [0, "Vocal"]},
                {"op": "track.set_volume_db", "args": [0, -6.0]},
            ]
        },
        output / "create.lua",
    )
    proof = run(
        output / "minimal.rpp",
        script,
        save_as=output / "created.rpp",
        resource=output / "resource",
        run_root=output / "runs",
    )
    payload = proof.to_dict()
    verified = False
    if proof.ok:
        try:
            op_errors = {k: v for k, v in (proof.result or {}).items() if isinstance(k, str) and k.endswith("_error")}
            if op_errors:
                raise ExpectError(f"Blocked operations: {op_errors}")
            expect(parse(output / "created.rpp")).track_count(1).track(0).name("Vocal").volume(10 ** (-6 / 20))
            verified = True
        except (ExpectError, OSError, ValueError) as exc:
            payload["verification_error"] = str(exc)
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    raise SystemExit(0 if (proof.ok and verified) else 2)


if __name__ == "__main__":
    main()
