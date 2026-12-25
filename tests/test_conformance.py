from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_conformance  # noqa: E402
import generate_artifacts  # noqa: E402
import run_conformance  # noqa: E402
from validate_package import KNOWN_LICENSES  # noqa: E402


def case(conformance: dict, case_id: str) -> dict:
    return next(case for case in conformance["cases"] if case["id"] == case_id)


class ConformanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conformance = run_conformance.load(build_conformance.BUNDLE_NAME)
        self.gaps = run_conformance.load("known-gaps.json")["gaps"]

    def problems(self, conformance: dict | None = None, gaps: dict | None = None) -> str:
        return "\n".join(
            run_conformance.problems(
                self.conformance if conformance is None else conformance,
                self.gaps if gaps is None else gaps,
            )
        )

    def test_the_committed_set_is_current(self) -> None:
        self.assertEqual(0, build_conformance.main(["--check"]))

    def test_every_declared_rule_has_a_case(self) -> None:
        declared = {rule["id"] for rule in generate_artifacts.load_rules()["rules"]}
        self.assertIn("methods_are_sosa_procedures", declared)
        self.assertEqual(declared, {case["rule"] for case in self.conformance["cases"]})

    def test_a_good_package_states_each_license_with_a_canonical_entry(self) -> None:
        stated = []
        for package in (None, *(package["id"] for package in self.conformance["other_good"])):
            files = build_conformance.package_files(self.conformance, package)
            (dataset,) = build_conformance.read_rows(files["metadata/dataset.csv"])[1]
            (entry,) = json.loads(files["datapackage.json"])["licenses"]
            self.assertEqual(KNOWN_LICENSES[dataset["license"]], entry)
            stated.append(entry["name"])
        self.assertEqual(["CC-BY-4.0", "OGL-Canada-2.0"], stated)

    def test_the_validator_gives_the_expected_verdicts(self) -> None:
        self.assertEqual("", self.problems())

    # The rest shows that each check can fail.

    def test_a_broken_package_that_passes_is_reported(self) -> None:
        for one in self.conformance["cases"]:
            with self.subTest(one["id"]):
                changed = copy.deepcopy(self.conformance)
                case(changed, one["id"])["changed_files"] = {}
                self.assertIn(f"{one['id']}: passed", self.problems(changed, {}))

    def test_a_good_package_that_is_refused_is_reported(self) -> None:
        changed = copy.deepcopy(self.conformance)
        del changed["good"]["files"]["metadata/codes.csv"]
        self.assertIn("good: refused", self.problems(changed))

    def test_another_good_package_that_is_refused_is_reported(self) -> None:
        changed = copy.deepcopy(self.conformance)
        changed["other_good"][0]["changed_files"]["metadata/codes.csv"] = None
        self.assertIn("good__ogl_canada_license: refused", self.problems(changed))
        self.assertNotIn("good: refused", self.problems(changed))

    def test_a_refusal_under_another_rule_is_reported(self) -> None:
        changed = copy.deepcopy(self.conformance)
        case(changed, "observation_component_order")["changed_files"] = case(
            changed, "table_file_paths_exist"
        )["changed_files"]
        self.assertIn(
            "observation_component_order: refused under table_file_paths_exist",
            self.problems(changed),
        )

    def test_a_refusal_that_no_rule_explains_is_reported(self) -> None:
        changed = copy.deepcopy(self.conformance)
        files = case(changed, "observation_component_order")["changed_files"]
        files["metadata/tables.csv"] = [
            line.replace(",survey_id,", ",no_such_column,")
            for line in changed["good"]["files"]["metadata/tables.csv"]
        ]
        self.assertIn(
            "observation_component_order: refused under no rule", self.problems(changed)
        )

    def test_a_closed_gap_is_reported(self) -> None:
        gaps = {**self.gaps, "table_file_paths_exist": {"reason": "", "retires_when": ""}}
        self.assertIn("table_file_paths_exist: refused now", self.problems(gaps=gaps))

    def test_a_gap_that_is_not_a_case_is_reported(self) -> None:
        self.assertIn(
            "no_such_case: in known-gaps.json, and not a case",
            self.problems(gaps={**self.gaps, "no_such_case": {}}),
        )

    def test_a_set_with_no_broken_package_is_reported(self) -> None:
        self.assertIn("no broken package", self.problems({**self.conformance, "cases": []}, {}))

    def test_a_case_that_is_the_good_package_stops_the_build(self) -> None:
        def title(value: str) -> dict:
            return {"set_descriptor": ["title"], "value": value}

        cases = [case for case in build_conformance.load_cases() if case["id"][:4] != "good"]
        for edits in ([], [title("Another title"), title("SDP conformance package")]):
            changed = [{**cases[0], "edits": edits}, *cases[1:]]
            with self.subTest(edits=edits):
                with mock.patch.object(build_conformance, "load_cases", return_value=changed):
                    with self.assertRaisesRegex(
                        build_conformance.ConformanceError, "its edits change nothing"
                    ):
                        build_conformance.build()

    def test_a_rule_with_no_broken_package_stops_the_build(self) -> None:
        bundle = generate_artifacts.load_schema_bundle()
        bundle["rules"]["rules"].append({"id": "brand_new_rule"})
        with mock.patch.object(generate_artifacts, "load_schema_bundle", return_value=bundle):
            with self.assertRaisesRegex(
                build_conformance.ConformanceError, "no broken package for brand_new_rule"
            ):
                build_conformance.build()

    def test_an_edit_that_changes_nothing_stops_the_build(self) -> None:
        files = build_conformance.package_files(self.conformance)
        for edit in (
            {"set_descriptor": ["title"], "value": "SDP conformance package"},
            {
                "set_cell": "metadata/tables.csv",
                "where": {"table_id": "spawner_counts"},
                "column": "primary_key",
                "value": "survey_id",
            },
            {
                "set_cell": "metadata/tables.csv",
                "where": {"table_id": "no_such_table"},
                "column": "primary_key",
                "value": "x",
            },
        ):
            with self.subTest(edit=edit):
                with self.assertRaises(build_conformance.ConformanceError):
                    build_conformance.apply_edit(dict(files), edit)

    def test_a_written_package_is_the_one_in_the_set(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            build_conformance.main(["--write-packages", directory])
            for one in [*self.conformance["other_good"], *self.conformance["cases"]]:
                root = Path(directory) / one["id"]
                written = {
                    path.relative_to(root).as_posix(): path.read_text(encoding="utf-8")
                    for path in root.rglob("*")
                    if path.is_file()
                }
                self.assertEqual(
                    build_conformance.package_files(self.conformance, one["id"]), written
                )


if __name__ == "__main__":
    unittest.main()
