#!/usr/bin/env python3
"""Build the SDP conformance set, one file that every validator can run.

`conformance/good/` is a package that meets every rule. `conformance/cases.yaml`
lists the other packages, each as a small edit of the good one: the broken ones,
and those that meet every rule with another value, such as a license. This script
applies the edits and writes `conformance/sdp-conformance.json`, which has every
package and its expected verdict. metasalmon and metasalmonpy vendor that file.

    python scripts/build_conformance.py                       # rebuild it
    python scripts/build_conformance.py --check               # fail if it is stale
    python scripts/build_conformance.py --write-packages DIR  # write each package to a folder
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from pathlib import Path

import yaml

import generate_artifacts
from validate_package import (
    KNOWN_LICENSES,
    descriptor_field_from_column,
    descriptor_primary_key,
)

ROOT = Path(__file__).resolve().parents[1]
CONFORMANCE_DIR = ROOT / "conformance"
BUNDLE_NAME = "sdp-conformance.json"
DESCRIPTOR = "datapackage.json"

# The key of `sdp.metadata` in datapackage.json for each metadata file.
DESCRIPTOR_METADATA_KEYS = {
    "dataset": "dataset",
    "tables": "tables",
    "column_dictionary": "columnDictionary",
    "codes": "codes",
    "observation_structures": "observationStructures",
    "observation_components": "observationComponents",
}


class ConformanceError(Exception):
    """The good package or the case list cannot be used."""


def rule_ids(rules: dict) -> list[str]:
    return [rule["id"] for rule in rules["rules"]]


def read_rows(text: str) -> tuple[list[str], list[dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(text))
    return list(reader.fieldnames or []), list(reader)


def write_rows(header: list[str], rows: list[dict[str, str]]) -> str:
    stream = io.StringIO()
    writer = csv.DictWriter(stream, header, restval="", lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue()


def matching(rows: list[dict[str, str]], where: dict[str, str]) -> list[dict[str, str]]:
    found = [row for row in rows if all(row[key] == value for key, value in where.items())]
    if len(found) != 1:
        raise ConformanceError(f"{where} matches {len(found)} rows, and must match one")
    return found


def apply_edit(files: dict[str, str], edit: dict) -> None:
    """Make one edit from cases.yaml in place. An edit that changes nothing is refused."""
    operations = {
        "delete_file", "set_cell", "add_row", "delete_row", "add_column", "set_descriptor",
    }
    named = operations & set(edit)
    if len(named) != 1:
        raise ConformanceError(f"an edit names one of {sorted(operations)}: {edit}")
    operation = named.pop()

    if operation == "set_descriptor":
        # The keys and list positions that lead to one value of datapackage.json.
        descriptor = json.loads(files[DESCRIPTOR])
        *parents, last = edit["set_descriptor"]
        parent = descriptor
        for step in parents:
            parent = parent[step]
        # An edit may add a key to an object, so a key that is not there is a change.
        is_new_key = isinstance(parent, dict) and last not in parent
        if not is_new_key and parent[last] == edit["value"]:
            raise ConformanceError(f"this edit changes nothing: {edit}")
        parent[last] = edit["value"]
        files[DESCRIPTOR] = json_text(descriptor)
        return

    path = edit[operation]
    if path not in files:
        raise ConformanceError(f"there is no {path} to edit")
    if operation == "delete_file":
        del files[path]
        return

    header, rows = read_rows(files[path])
    if operation == "add_column":
        header.append(edit["column"])
        rows = [{**row, edit["column"]: edit["value"]} for row in rows]
    elif operation == "add_row":
        unknown = set(edit["row"]) - set(header)
        if unknown:
            raise ConformanceError(f"{path} has no column {sorted(unknown)}")
        rows.append(edit["row"])
    elif operation == "delete_row":
        rows.remove(matching(rows, edit["where"])[0])
    else:
        if edit["column"] not in header:
            raise ConformanceError(f"{path} has no column {edit['column']!r}")
        matching(rows, edit["where"])[0][edit["column"]] = edit["value"]
    edited = write_rows(header, rows)
    if edited == files[path]:
        raise ConformanceError(f"this edit changes nothing: {edit}")
    files[path] = edited


def json_text(value: object) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False) + "\n"


def render_descriptor(files: dict[str, str], bundle: dict) -> str:
    """datapackage.json for the CSV files of a package.

    It is derived again after the CSV edits, so that a broken CSV does not also
    break datapackage_consistent_with_csv_metadata.
    """
    schemas = bundle["metadata_schemas"]
    present = [
        name for name in generate_artifacts.TABLE_ORDER if schemas[name]["sdp:path"] in files
    ]
    dataset = read_rows(files["metadata/dataset.csv"])[1][0]
    columns = read_rows(files["metadata/column_dictionary.csv"])[1]
    resources = [generate_artifacts.metadata_resource(name, schemas[name]) for name in present]
    for table in read_rows(files["metadata/tables.csv"])[1]:
        schema: dict = {
            "fields": [
                descriptor_field_from_column(column, schemas["column_dictionary"])
                for column in columns
                if column["table_id"] == table["table_id"]
            ]
        }
        primary_key = descriptor_primary_key(table["primary_key"])
        if primary_key:
            schema["primaryKey"] = primary_key
        resources.append(
            {
                "name": table["table_id"],
                "path": table["file_name"],
                "profile": "tabular-data-resource",
                "title": table["table_label"],
                "description": table["description"],
                "schema": schema,
            }
        )
    return json_text(
        {
            "profile": generate_artifacts.PROFILE_URL,
            "name": dataset["dataset_id"],
            "id": dataset["dataset_id"],
            "title": dataset["title"],
            "description": dataset["description"],
            "licenses": [KNOWN_LICENSES[dataset["license"]]],
            "contributors": [
                {"title": dataset["creator"], "role": "creator"},
                {
                    "title": dataset["contact_name"],
                    "email": dataset["contact_email"],
                    "role": "contact",
                },
            ],
            "temporal": {"start": dataset["temporal_start"], "end": dataset["temporal_end"]},
            "sdp": {
                "specVersion": dataset["spec_version"],
                "metadata": {
                    DESCRIPTOR_METADATA_KEYS[name]: schemas[name]["sdp:path"] for name in present
                },
            },
            "resources": resources,
        }
    )


def load_good(directory: Path = CONFORMANCE_DIR) -> dict[str, str]:
    """The hand-written CSV files of the good package, without its descriptor."""
    good = directory / "good"
    return {
        path.relative_to(good).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(good.rglob("*.csv"))
    }


def load_cases(directory: Path = CONFORMANCE_DIR) -> list[dict]:
    return yaml.safe_load((directory / "cases.yaml").read_text(encoding="utf-8"))


def build_package(good: dict[str, str], edits: list[dict], bundle: dict) -> dict[str, str]:
    files = dict(good)
    for edit in (edit for edit in edits if "set_descriptor" not in edit):
        apply_edit(files, edit)
    files[DESCRIPTOR] = render_descriptor(files, bundle)
    for edit in (edit for edit in edits if "set_descriptor" in edit):
        apply_edit(files, edit)
    return files


def build(directory: Path = CONFORMANCE_DIR) -> dict:
    """The conformance set, as the value sdp-conformance.json holds."""
    bundle = generate_artifacts.load_schema_bundle()
    rules = bundle["rules"]
    declared = rule_ids(rules)
    good = load_good(directory)
    good_package = build_package(good, [], bundle)
    spec_version = read_rows(good["metadata/dataset.csv"])[1][0]["spec_version"]
    if spec_version != rules["version"]:
        raise ConformanceError(
            f"conformance/good says {spec_version}, and schema/sdp.rules.yaml says "
            f"{rules['version']}. Change spec_version in conformance/good/metadata/dataset.csv."
        )

    cases = []
    other_good = []
    seen = {"good"}
    for case in load_cases(directory):
        rule = case["id"].split("__")[0]
        must_pass = rule == "good"
        if not must_pass and rule not in declared:
            raise ConformanceError(f"{case['id']} breaks no rule in schema/sdp.rules.yaml")
        if case["id"] in seen:
            raise ConformanceError(f"{case['id']} is listed twice")
        seen.add(case["id"])
        package = build_package(good, case["edits"], bundle)
        changed = {
            path: lines(package.get(path))
            for path in sorted({*good_package, *package})
            if package.get(path) != good_package.get(path)
        }
        if not changed:
            raise ConformanceError(f"{case['id']} is the good package: its edits change nothing")
        expected = {"verdict": "accept"} if must_pass else {"rule": rule, "verdict": "refuse"}
        (other_good if must_pass else cases).append(
            {
                "id": case["id"],
                **expected,
                "needs_network": case["needs_network"],
                "change": case["change"],
                "changed_files": changed,
            }
        )
    missing = [rule for rule in declared if rule not in seen]
    if missing:
        raise ConformanceError(f"no broken package for {', '.join(missing)}")

    return {
        "note": (
            "Generated by scripts/build_conformance.py from conformance/good and "
            "conformance/cases.yaml. Do not edit. conformance/README.md says how to read it."
        ),
        "source": "https://github.com/salmon-data-mobilization/smn-data-pkg",
        "spec_version": rules["version"],
        "rules": declared,
        "good": {
            "verdict": "accept",
            "needs_network": True,
            "files": {path: lines(text) for path, text in sorted(good_package.items())},
        },
        "other_good": other_good,
        "cases": cases,
    }


def lines(text: str | None) -> list[str] | None:
    return None if text is None else text.removesuffix("\n").split("\n")


def package_files(conformance: dict, case_id: str | None = None) -> dict[str, str]:
    """The files of the good package, or of another package by its id."""
    files = dict(conformance["good"]["files"])
    if case_id is not None:
        others = [*conformance["other_good"], *conformance["cases"]]
        case = next(case for case in others if case["id"] == case_id)
        files.update(case["changed_files"])
    return {
        path: "\n".join(content) + "\n" for path, content in files.items() if content is not None
    }


def write_package(files: dict[str, str], root: Path) -> Path:
    for path, text in files.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
    return root


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if the committed files are stale")
    parser.add_argument("--write-packages", type=Path, metavar="DIR", help="write each package to DIR")
    args = parser.parse_args(argv)

    try:
        conformance = build()
    except ConformanceError as error:
        print(f"Cannot build the conformance set: {error}", file=sys.stderr)
        return 1

    if args.write_packages:
        write_package(package_files(conformance), args.write_packages / "good")
        for case in [*conformance["other_good"], *conformance["cases"]]:
            write_package(package_files(conformance, case["id"]), args.write_packages / case["id"])
        return 0

    outputs = {
        CONFORMANCE_DIR / BUNDLE_NAME: json_text(conformance),
        CONFORMANCE_DIR / "good" / DESCRIPTOR: package_files(conformance)[DESCRIPTOR],
    }
    stale = [
        path
        for path, text in outputs.items()
        if not path.exists() or path.read_bytes() != text.encode("utf-8")
    ]
    if args.check:
        for path in stale:
            print(
                f"{path.relative_to(ROOT)} is stale. Run python scripts/build_conformance.py.",
                file=sys.stderr,
            )
        return 1 if stale else 0
    for path in stale:
        path.write_bytes(outputs[path].encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
