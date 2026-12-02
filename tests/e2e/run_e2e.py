#!/usr/bin/env python3
"""CLI runner for the independent opaque-box E2E test suite (Tiers 1–4 & Self-Test).

Usage examples:
    python3 tests/e2e/run_e2e.py --self-test
    python3 tests/e2e/run_e2e.py --tier 1
    python3 tests/e2e/run_e2e.py --tier all -v
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


TIER_MODULES: dict[str, tuple[str, str]] = {
    "1": ("Tier 1: Features", "tests.e2e.test_tier1_features"),
    "2": ("Tier 2: Boundaries", "tests.e2e.test_tier2_boundaries"),
    "3": ("Tier 3: Combinations", "tests.e2e.test_tier3_combinations"),
    "4": ("Tier 4: Scenarios", "tests.e2e.test_tier4_scenarios"),
}

SELF_TEST_TARGET: tuple[str, str] = ("Self-Test", "tests.e2e.test_self_test")


@dataclass
class TierOutcome:
    label: str
    module_name: str
    tests_run: int
    passed: int
    failures: int
    errors: int
    skipped: int
    successful: bool


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_e2e.py",
        description="Run opaque-box E2E tests (Tiers 1–4) or harness meta-verification (--self-test).",
    )
    target_group = parser.add_mutually_exclusive_group(required=True)
    target_group.add_argument(
        "--tier",
        choices=("1", "2", "3", "4", "all"),
        help="Run a specific E2E tier (1, 2, 3, 4) or all four tiers (all).",
    )
    target_group.add_argument(
        "--self-test",
        action="store_true",
        help="Run harness meta-verification, mutation controls, Chromium smoke, and M1 baseline.",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Enable verbose unittest output (verbosity=2).",
    )
    parser.add_argument(
        "--failfast",
        action="store_true",
        help="Stop immediately on the first test failure or error.",
    )
    return parser


def _run_module(
    label: str,
    module_name: str,
    verbosity: int,
    failfast: bool,
) -> TierOutcome:
    print(f"\n=== Running {label} ({module_name}) ===", flush=True)
    loader = unittest.TestLoader()
    try:
        suite = loader.loadTestsFromName(module_name)
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: Failed to load test module '{module_name}': {exc}", file=sys.stderr, flush=True)
        return TierOutcome(
            label=label,
            module_name=module_name,
            tests_run=0,
            passed=0,
            failures=0,
            errors=1,
            skipped=0,
            successful=False,
        )

    runner = unittest.TextTestRunner(
        stream=sys.stdout,
        verbosity=verbosity,
        failfast=failfast,
    )
    result = runner.run(suite)
    failures = len(result.failures)
    errors = len(result.errors)
    skipped = len(result.skipped)
    unexpected_successes = len(result.unexpectedSuccesses)
    expected_failures = len(result.expectedFailures)
    passed = max(
        0,
        result.testsRun - failures - errors - skipped - unexpected_successes - expected_failures,
    )
    strict_ok = (
        result.wasSuccessful()
        and skipped == 0
        and failures == 0
        and errors == 0
        and unexpected_successes == 0
        and expected_failures == 0
        and result.testsRun > 0
    )
    return TierOutcome(
        label=label,
        module_name=module_name,
        tests_run=result.testsRun,
        passed=passed,
        failures=failures,
        errors=errors + unexpected_successes + expected_failures,
        skipped=skipped,
        successful=strict_ok,
    )


def _print_summary(outcomes: list[TierOutcome]) -> None:
    header = f"{'Tier':<24} | {'Tests':>5} | {'Passed':>6} | {'Failures':>8} | {'Errors':>6} | {'Skipped':>7}"
    sep = "-" * len(header)
    bar = "=" * len(header)
    print(f"\n{bar}")
    print(header)
    print(sep)
    total_tests = total_passed = total_failures = total_errors = total_skipped = 0
    for outcome in outcomes:
        total_tests += outcome.tests_run
        total_passed += outcome.passed
        total_failures += outcome.failures
        total_errors += outcome.errors
        total_skipped += outcome.skipped
        print(
            f"{outcome.label:<24} | {outcome.tests_run:>5} | {outcome.passed:>6} | "
            f"{outcome.failures:>8} | {outcome.errors:>6} | {outcome.skipped:>7}"
        )
    print(sep)
    print(
        f"{'TOTAL':<24} | {total_tests:>5} | {total_passed:>6} | "
        f"{total_failures:>8} | {total_errors:>6} | {total_skipped:>7}"
    )
    print(f"{bar}\n", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    verbosity = 2 if args.verbose else 1

    if args.self_test:
        targets = [SELF_TEST_TARGET]
    elif args.tier == "all":
        targets = [TIER_MODULES[k] for k in ("1", "2", "3", "4")]
    else:
        targets = [TIER_MODULES[args.tier]]

    outcomes: list[TierOutcome] = []
    for label, module_name in targets:
        outcome = _run_module(label, module_name, verbosity=verbosity, failfast=args.failfast)
        outcomes.append(outcome)
        if args.failfast and not outcome.successful:
            break

    _print_summary(outcomes)

    total_tests = sum(o.tests_run for o in outcomes)
    total_skipped = sum(o.skipped for o in outcomes)
    all_ok = all(o.successful for o in outcomes) and total_tests > 0 and total_skipped == 0
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
