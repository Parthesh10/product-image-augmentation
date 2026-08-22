"""Run every test file. No pytest, no configuration, no discovery magic.

    $env:PYTHONPATH="src"
    .venv\\Scripts\\python.exe tests\\run_all.py

Each test file is already runnable on its own — every one ends with a
`__main__` block that calls its own functions and prints a line per pass. That
is deliberate: a test you can run by pointing the interpreter at it is a test
that gets run while you are working on the thing it covers.

This runs them in separate processes rather than importing them, because
several of them repoint module-level constants (`library.LIBRARY`,
`sync.OUTBOX`) at a temporary directory. In one process, whichever file ran
last would leave those pointing somewhere else, and a later file would quietly
operate on the wrong tree — or worse, on the real one.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"


def main() -> int:
    files = sorted(p for p in HERE.glob("test_*.py"))
    if not files:
        print("no test files found")
        return 1

    env_src = str(SRC)
    failures: list[tuple[str, str]] = []
    passed = 0
    t0 = time.perf_counter()

    for f in files:
        print(f"\n--- {f.name} " + "-" * max(0, 56 - len(f.name)))
        started = time.perf_counter()
        proc = subprocess.run(
            [sys.executable, str(f)],
            capture_output=True,
            text=True,
            cwd=str(HERE.parent),
            env={**__import__("os").environ, "PYTHONPATH": env_src},
        )
        out = (proc.stdout or "").rstrip()
        if out:
            print(out)
        if proc.returncode != 0:
            failures.append((f.name, (proc.stderr or "").strip()[-1200:]))
            print(f"  FAILED in {time.perf_counter() - started:.1f}s")
        else:
            passed += sum(1 for line in out.splitlines() if line.startswith("pass "))

    total = time.perf_counter() - t0
    print("\n" + "=" * 64)
    if failures:
        for name, err in failures:
            print(f"\nFAILED: {name}\n{err}")
        print(f"\n{len(failures)} of {len(files)} files failed  ({total:.1f}s)")
        return 1
    print(f"{len(files)} files, {passed} tests, all pass  ({total:.1f}s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
