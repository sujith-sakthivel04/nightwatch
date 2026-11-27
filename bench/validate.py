"""`python -m bench.validate` : validate every scenario file and print a one-line summary each."""

from __future__ import annotations

import sys
from pathlib import Path

from .schema import load_all


def main() -> int:
    directory = Path(__file__).parent / "scenarios"
    try:
        scenarios = load_all(directory)
    except Exception as exc:  # report and fail the build, never swallow
        print(f"INVALID: {exc}", file=sys.stderr)
        return 1
    for s in scenarios:
        print(f"{s.id:<44} {s.tier.value:<4} {s.split:<8} traps={[t.value for t in s.traps]}")
    print(f"{len(scenarios)} scenarios OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
