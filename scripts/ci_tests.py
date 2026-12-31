"""Run unittest discovery in a tracked-only checkout and enforce the fixture inventory."""

import json
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
MIN_PASSED = 90  # Phase 5 baseline with both GUI extras and no private projects.


class CIResult(unittest.TextTestResult):
    """Count successful cases directly because subtest failures can outnumber test cases."""

    passed = 0

    def addSuccess(self, test):
        """Record one passing case while retaining standard unittest output."""
        super().addSuccess(test)
        self.passed += 1


def main() -> int:
    """Report actual skips, flag inventory drift and return a failing status on regression."""
    expected = json.loads((ROOT / "tests/local_skips.json").read_text(encoding="utf-8"))
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"))
    result = unittest.TextTestRunner(verbosity=2, resultclass=CIResult).run(suite)
    skipped = {test.id(): reason for test, reason in result.skipped}
    problems = []
    for name, reason in sorted(skipped.items()):
        if name not in expected:
            problems.append(f"Unexpected skip: {name} ({reason})")
        elif reason != expected[name]:
            problems.append(f"Changed skip reason: {name} (expected {expected[name]!r}, got {reason!r})")
    for name in sorted(expected.keys() - skipped.keys()):
        problems.append(f"Stale skip entry: {name}")
    if result.passed < MIN_PASSED:
        problems.append(f"At least {MIN_PASSED} tests must pass, got {result.passed}.")

    counts = (f"{result.testsRun} run, {result.passed} passed, {len(result.skipped)} skipped, "
              f"{len(result.failures)} failures, {len(result.errors)} errors")
    print(counts)
    for problem in problems:
        print(problem, file=sys.stderr)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(summary).open("a", encoding="utf-8") as stream:
            print(f"### Python {sys.version.split()[0]}\n\n{counts}", file=stream)
            if problems:
                print("\n**Fixture policy failures**\n", file=stream)
                for problem in problems:
                    print(f"    {problem}", file=stream)
            if skipped:
                print("\n**Skipped tests and reasons**\n", file=stream)
                for name, reason in sorted(skipped.items()):
                    print(f"    {name} — {reason}", file=stream)
    return int(not result.wasSuccessful() or bool(problems))


if __name__ == "__main__":
    sys.exit(main())
