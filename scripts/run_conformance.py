#!/usr/bin/env python3
"""Run this repository's validator on the SDP conformance set.

Each good package must pass. Each broken package must be refused under the rule
it breaks and no other. `conformance/known-gaps.json` lists the broken packages
that the validator does not refuse yet; an entry fails here once the validator
refuses its package, so that the list cannot stay behind.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

from build_conformance import BUNDLE_NAME, CONFORMANCE_DIR, package_files, write_package
from validate_package import Validator


def load(name: str) -> dict:
    return json.loads((CONFORMANCE_DIR / name).read_text(encoding="utf-8"))


def validate(files: dict[str, str]) -> list[tuple[str | None, str]]:
    """The rule id and the message of each error in a package."""
    with tempfile.TemporaryDirectory() as directory:
        validator = Validator(write_package(files, Path(directory) / "package"))
        validator.validate()
    return list(zip(validator.error_rule_ids, validator.errors))


def problems(conformance: dict, gaps: dict) -> list[str]:
    """Where the validator and the expected verdicts disagree."""
    found = [
        f"{package or 'good'}: refused, and it must pass: {message}"
        for package in (None, *(package["id"] for package in conformance["other_good"]))
        for _, message in validate(package_files(conformance, package))
    ]
    for case in conformance["cases"]:
        errors = validate(package_files(conformance, case["id"]))
        if case["id"] in gaps:
            if errors:
                found.append(
                    f"{case['id']}: refused now, so remove its entry in known-gaps.json: "
                    f"{errors[0][1]}"
                )
        elif not errors:
            found.append(f"{case['id']}: passed, and it breaks {case['rule']}")
        else:
            found.extend(
                f"{case['id']}: refused under {rule or 'no rule'}, not {case['rule']}: {message}"
                for rule, message in errors
                if rule != case["rule"]
            )
    if not conformance["cases"]:
        found.append("the set has no broken package, so it shows nothing")
    known = {case["id"] for case in conformance["cases"]}
    found.extend(f"{gap}: in known-gaps.json, and not a case" for gap in gaps if gap not in known)
    return found


def main() -> int:
    conformance = load(BUNDLE_NAME)
    gaps = load("known-gaps.json")["gaps"]
    found = problems(conformance, gaps)
    for problem in found:
        print(f"- {problem}", file=sys.stderr)
    if found:
        return 1
    good = 1 + len(conformance["other_good"])
    total = len(conformance["cases"])
    print(f"{good} good packages passed, and {total - len(gaps)} of {total} broken packages were refused.")
    for case_id, gap in gaps.items():
        print(f"Known gap: {case_id}. {gap['reason']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
