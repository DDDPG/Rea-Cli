# Contributing to reacli

Development, regression gates, and tests are maintained at the monorepo root. Follow the
[shared contributor guide](https://github.com/DDDPG/Rea-Cli/blob/main/CONTRIBUTING.md)
and [Code of Conduct](https://github.com/DDDPG/Rea-Cli/blob/main/CODE_OF_CONDUCT.md)
from a complete checkout. The source distribution alone does not contain the full contributor workspace.

From the repository root:

```sh
python -m pip install -e ./packages/reaper-parser -e './packages/reacli[audio,dev]'
python tools/generate_schema.py --check
python -m pytest -m 'not live' -q
```

See the [repository source](https://github.com/DDDPG/Rea-Cli) for full development and release instructions.
