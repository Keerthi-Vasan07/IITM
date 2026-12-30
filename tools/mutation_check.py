#!/usr/bin/env python3
"""Proves the test suite can fail: applies deliberate bugs to a temporary copy of the
backend and requires the tests to detect each one.   Usage: python tools/mutation_check.py"""
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MUTATIONS = [
    ("Selection filter leaks into the calculation scope (a fact row is dropped)", "backend/engine.py",
     "fact_rows = _expand(ds, plan, subjects)",
     "fact_rows = _expand(ds, plan, subjects)[:-1]"),
    ("Missing values counted as zero instead of excluded", "backend/engine.py",
     'if is_missing(raw):\n                excluded += 1; sup(i, None, "excluded_missing"); continue\n            n = to_number(raw)',
     'if False:\n                excluded += 1; sup(i, None, "excluded_missing"); continue\n            n = to_number(raw) or 0.0'),
    ("Duplicate edges double counted", "backend/dataset.py",
     "continue                       # duplicate edges never double count", "pass"),
    ("NULLs sorted first", "backend/engine.py", "return present + absent", "return absent + present"),
    ("'ne' no longer the negation of 'eq'", "backend/conditions.py",
     '"ne": lambda c: not (c is not None and c == v),', '"ne": lambda c: c is not None and c != v,'),
    ("Contact fields unmasked", "backend/engine.py",
     "if col.sensitive and not access.contacts and not is_missing(raw):", "if False:"),
    ("Contact fields usable in filters", "backend/conditions.py",
     "if fname in config.SENSITIVE_FIELDS and not env.access.contacts:", "if False:"),
    ("Overall totals double count shared entities", "backend/engine.py",
     "union[a][i] = None\n                membership[a][i] = membership[a].get(i, 0) + 1",
     "union[a][i + str(membership[a].get(i, 0))] = None\n                membership[a][i] = membership[a].get(i, 0) + 1"),
    ("Rack used U ignores machine U sizes", "backend/computed.py",
     "return sum(v for m in rack_machines(ds_, eid)\n                   if (v := _num(ds_, m, \"u_size\")) is not None)", "return 0"),
    ("Ambiguous names silently resolved to the first match", "backend/resolve.py",
     'result["status"] = "unique" if len(ids) == 1 else "ambiguous"', 'result["status"] = "unique"'),
]


def main():
    survived = []
    for name, rel, old, new in MUTATIONS:
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "p"
            shutil.copytree(ROOT, dst, ignore=shutil.ignore_patterns("node_modules", "frontend", "__pycache__", ".pytest_cache", "legacy"))
            f = dst / rel
            src = f.read_text()
            if old not in src:
                print(f"?? mutation target not found: {name}"); survived.append(name); continue
            f.write_text(src.replace(old, new, 1))
            r = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q", "-x", "-p", "no:cacheprovider"],
                               cwd=dst, capture_output=True, text=True)
            caught = r.returncode != 0
            print(("CAUGHT   " if caught else "SURVIVED ") + name)
            if not caught:
                survived.append(name)
    print(f"\n{len(MUTATIONS) - len(survived)}/{len(MUTATIONS)} injected bugs were detected by the test suite.")
    sys.exit(1 if survived else 0)


if __name__ == "__main__":
    main()
