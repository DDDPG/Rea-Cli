from __future__ import annotations

import argparse
import re
import tempfile
from pathlib import Path

from rac.luagen import validate
from rac.resources import read_text

BODY_BOUNDARY = re.compile(
    r"local function body\(\).*?\r?\nend(?=\r?\n(?:\r?\nlocal ok, err = pcall\(body\)|local ok, err = pcall\(body\)|-- ={10,}))",
    re.S,
)


def build(output: Path) -> Path:
    output = Path(output).expanduser()
    body = Path(__file__).with_name("inspect_project.body.lua").read_text(encoding="utf-8")
    template = read_text("lua/entry.lua")
    script, count = BODY_BOUNDARY.subn(lambda _: body.rstrip(), template)
    if count != 1:
        raise RuntimeError("The entry template changed; review its body boundary")
    with tempfile.TemporaryDirectory(prefix="reacli-inspector-") as directory:
        staged = Path(directory) / "inspect-project.lua"
        staged.write_text(script, encoding="utf-8")
        validate(staged)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as destination:
            destination.write(script)
    return output.resolve()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print(build(args.output))


if __name__ == "__main__":
    main()
