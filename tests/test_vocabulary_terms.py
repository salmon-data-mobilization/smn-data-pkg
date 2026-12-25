"""The methods and statistical modifiers of a package against the vocabulary file (B-517)."""

from __future__ import annotations

import contextlib
import copy
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from rdflib import Graph


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import build_vocabulary_terms  # noqa: E402
from validate_package import (  # noqa: E402
    VOCABULARY_TERMS_PATH,
    Validator,
    load_vocabulary_terms,
    main,
    vocabulary_terms_sha256,
)

from test_validate_package import read_csv, write_csv  # noqa: E402


SMN = "https://w3id.org/smn/"
GCDFO = "https://w3id.org/gcdfo/salmon#"
PROCEDURE = "http://www.w3.org/ns/sosa/Procedure"
MODIFIER = "https://w3id.org/iadopt/ont/StatisticalModifier"
METHOD_RULE = "methods_are_sosa_procedures"
MODIFIER_RULE = "statistical_modifier_is_variable_identity"
CODES_RULE = "row_varying_procedures_use_codes"


class PackageTermTests(unittest.TestCase):
    def package(self, example: str) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(shutil.copytree(ROOT / "examples" / example, Path(folder.name) / example))

    def with_cell(self, example: str, file: str, field: str, value: str, **where: str) -> Path:
        """A copy of an example with another value in one cell of its metadata."""
        package = self.package(example)
        path = package / "metadata" / file
        rows = read_csv(path)
        (row,) = [row for row in rows if all(row[key] == value for key, value in where.items())]
        row[field] = value
        write_csv(path, rows, rows[0].keys())
        return package

    def assertRefused(self, package: Path, rule: str, *texts: str) -> None:
        validator = Validator(package)
        errors = validator.validate()
        self.assertEqual([rule], validator.error_rule_ids, errors)
        for text in texts:
            self.assertIn(text, errors[0])

    def test_an_estimate_type_is_no_method(self) -> None:
        for file, field, value, rule in (
            ("tables.csv", "method_iri", GCDFO + "Type1", METHOD_RULE),
            ("tables.csv", "protocol_iri", GCDFO + "UnrankedIndexQuality", METHOD_RULE),
            ("dataset.csv", "protocol_iri", GCDFO + "EstimateType", METHOD_RULE),
        ):
            with self.subTest(file=file, field=field):
                self.assertRefused(
                    self.with_cell("minimal-example", file, field, value),
                    rule,
                    f"metadata/{file} row 2 field {field}: {value} is unreachable",
                    "it is gcdfo:EstimateType or a term below it",
                )

    def test_an_estimate_type_is_no_statistical_modifier(self) -> None:
        self.assertRefused(
            self.with_cell(
                "minimal-example", "column_dictionary.csv", "statistical_modifier_iri",
                GCDFO + "Type1", column_name="NATURAL_SPAWNERS_TOTAL",
            ),
            MODIFIER_RULE,
            f"{GCDFO}Type1 is unreachable",
            "it is gcdfo:EstimateType or a term below it",
        )

    def test_an_estimate_type_is_no_method_code(self) -> None:
        self.assertRefused(
            self.with_cell(
                "mixed-grain-example", "codes.csv", "term_iri", GCDFO + "Type1",
                code_value="expanded_count",
            ),
            CODES_RULE,
            f"metadata/codes.csv row 3 field term_iri: {GCDFO}Type1 is unreachable",
        )

    def test_the_code_of_another_column_may_be_an_estimate_type(self) -> None:
        package = self.with_cell(
            "minimal-example", "codes.csv", "term_iri", GCDFO + "Type1",
            code_value="TRUE ABUNDANCE (TYPE-1)",
        )
        self.assertEqual([], Validator(package).validate())

    def test_a_method_column_is_one_column_of_one_table(self) -> None:
        # A second table has a column with the same name, and nothing binds that
        # one with sosa:usedProcedure. Its codes say how good a value is.
        package = self.package("mixed-grain-example")
        names = ("stock_id", "estimate_method")
        (package / "data" / "ratings.csv").write_text(
            "stock_id,estimate_method\nfraser_coho,type_1\n", encoding="utf-8"
        )
        for file, cells in (
            (
                "tables.csv",
                {"file_name": "data/ratings.csv", "table_label": "Ratings", "primary_key": "stock_id"},
            ),
            ("column_dictionary.csv", {}),
            ("codes.csv", {"code_value": "type_1", "term_iri": GCDFO + "Type1"}),
        ):
            path = package / "metadata" / file
            rows = read_csv(path)
            source = rows[:1] if cells else [row for row in rows if row["column_name"] in names]
            added = [{**row, "table_id": "ratings", **cells} for row in source]
            write_csv(path, rows + added, rows[0].keys())
        path = package / "datapackage.json"
        descriptor = json.loads(path.read_text(encoding="utf-8"))
        resource = copy.deepcopy(descriptor["resources"][-1])
        resource.update(name="ratings", path="data/ratings.csv")
        fields = [field for field in resource["schema"]["fields"] if field["name"] in names]
        resource["schema"] = {"fields": fields, "primaryKey": "stock_id"}
        descriptor["resources"].append(resource)
        path.write_text(json.dumps(descriptor), encoding="utf-8")

        validator = Validator(package)
        self.assertEqual([], validator.validate())
        self.assertEqual(2, validator.looked_at["method codes of smn or gcdfo"])

    def test_a_term_that_is_something_else_is_unreachable(self) -> None:
        self.assertRefused(
            self.with_cell("minimal-example", "tables.csv", "method_iri", SMN + "Stock"),
            METHOD_RULE,
            f"{SMN}Stock is unreachable: smn at commit ",
            "typed sosa:Procedure",
        )
        self.assertRefused(
            self.with_cell(
                "minimal-example", "column_dictionary.csv", "statistical_modifier_iri",
                SMN + "EnumerationMethod", column_name="NATURAL_SPAWNERS_TOTAL",
            ),
            MODIFIER_RULE,
            f"{SMN}EnumerationMethod is unreachable: smn at commit ",
            "typed iop:StatisticalModifier",
        )

    def test_a_term_that_the_vocabulary_does_not_declare_is_absent(self) -> None:
        for iri in (
            GCDFO + "InventedTermXyz123",
            SMN + "InventedTermXyz123",
            # The terms are declared with https and after a slash in smn.
            "http://w3id.org/gcdfo/salmon#AerialSurveyCount",
            "https://w3id.org/smn#EnumerationMethod",
        ):
            with self.subTest(iri=iri):
                self.assertRefused(
                    self.with_cell("minimal-example", "tables.csv", "method_iri", iri),
                    METHOD_RULE,
                    f"{iri} is absent: ",
                    "does not declare it",
                )

    def test_each_method_of_the_examples_is_checked(self) -> None:
        # The minimal example names no method, because its rows come from two methods.
        for example, name, count in (
            ("minimal-example", "methods and protocols of smn or gcdfo", 0),
            ("mixed-grain-example", "method codes of smn or gcdfo", 2),
        ):
            with self.subTest(example):
                validator = Validator(ROOT / "examples" / example)
                self.assertEqual([], validator.validate())
                self.assertEqual([], validator.unresolved)
                self.assertEqual(count, validator.looked_at[name])

    def test_a_statistical_modifier_and_a_narrower_method_pass(self) -> None:
        package = self.with_cell(
            "minimal-example", "column_dictionary.csv", "statistical_modifier_iri",
            SMN + "TotalStatisticalModifier", column_name="NATURAL_SPAWNERS_TOTAL",
        )
        validator = Validator(package)
        self.assertEqual([], validator.validate())
        self.assertEqual([], validator.unresolved)
        self.assertEqual(1, validator.looked_at["statistical modifiers of smn or gcdfo"])

    def test_a_term_of_another_vocabulary_is_unresolved_and_not_refused(self) -> None:
        for example, file, field, where, rule in (
            ("minimal-example", "tables.csv", "method_iri", {}, METHOD_RULE),
            ("minimal-example", "tables.csv", "protocol_iri", {}, METHOD_RULE),
            (
                "minimal-example", "column_dictionary.csv", "statistical_modifier_iri",
                {"column_name": "NATURAL_SPAWNERS_TOTAL"}, MODIFIER_RULE,
            ),
            (
                "mixed-grain-example", "codes.csv", "term_iri",
                {"code_value": "expanded_count"}, CODES_RULE,
            ),
        ):
            with self.subTest(file=file, field=field):
                package = self.with_cell(
                    example, file, field, "https://example.org/vocabulary/term", **where
                )
                validator = Validator(package)
                self.assertEqual([], validator.validate())
                (message,) = validator.unresolved
                self.assertIn(
                    f"field {field}: https://example.org/vocabulary/term is unresolved", message
                )
                self.assertIn(f"{rule} was not checked", message)

    def test_the_command_prints_what_it_did_not_check(self) -> None:
        package = self.with_cell(
            "minimal-example", "tables.csv", "method_iri", "https://example.org/vocabulary/term"
        )
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            self.assertEqual(0, main([str(package)]))
        self.assertIn(
            "Not checked: metadata/tables.csv row 2 field method_iri: "
            "https://example.org/vocabulary/term is unresolved",
            printed.getvalue(),
        )
        self.assertRegex(
            printed.getvalue(), "Warning: .* methods and protocols of smn or gcdfo;"
        )


class VocabularyFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.content = json.loads(VOCABULARY_TERMS_PATH.read_text(encoding="utf-8"))

    def load(self, content: dict):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / VOCABULARY_TERMS_PATH.name
            path.write_text(json.dumps(content), encoding="utf-8")
            return load_vocabulary_terms(path)

    def test_the_committed_file_is_from_the_pinned_sources(self) -> None:
        self.assertEqual(build_vocabulary_terms.SOURCES, self.content["sources"])
        vocabulary = load_vocabulary_terms()
        self.assertEqual({"smn", "gcdfo"}, set(vocabulary.commits))
        self.assertEqual("method", vocabulary.kinds[GCDFO + "VisualGroundCount"])
        self.assertEqual("statistical_modifier", vocabulary.kinds[SMN + "MeanStatisticalModifier"])
        self.assertEqual("estimate_type", vocabulary.kinds[GCDFO + "Type6"])
        self.assertEqual("other", vocabulary.kinds[SMN + "Stock"])

    def test_the_committed_text_is_what_the_builder_writes(self) -> None:
        self.assertEqual(
            VOCABULARY_TERMS_PATH.read_text(encoding="utf-8"),
            build_vocabulary_terms.render(load_vocabulary_terms().kinds),
        )

    def test_a_changed_file_is_refused(self) -> None:
        added = copy.deepcopy(self.content)
        added["terms"].append(GCDFO + "InventedTermXyz123,method")
        lost = copy.deepcopy(self.content)
        del lost["terms"][0]
        empty = {**self.content, "terms": [], "terms_sha256": vocabulary_terms_sha256([])}
        for label, content in (("added", added), ("lost", lost), ("empty", empty)):
            with self.subTest(label):
                with self.assertRaisesRegex(ValueError, "must have at least one term"):
                    self.load(content)


class BuilderTests(unittest.TestCase):
    # smn declares a method and a modifier. gcdfo narrows the method.
    PUBLISHED = {
        "smn": f"<{SMN}Counting> a skos:Concept, <{PROCEDURE}> .\n"
        f"<{SMN}Mean> a skos:Concept, <{MODIFIER}> .\n",
        "gcdfo": f"<{GCDFO}EstimateType> a skos:Concept .\n"
        f"<{GCDFO}Snorkel> a skos:Concept ; skos:broader <{GCDFO}Visual> .\n"
        f"<{GCDFO}Visual> a skos:Concept ; skos:broader <{SMN}Counting> .\n",
    }

    def classify(self, **added: str) -> dict[str, str]:
        prefixes = (
            "@prefix skos: <http://www.w3.org/2004/02/skos/core#> .\n"
            "@prefix owl: <http://www.w3.org/2002/07/owl#> .\n"
            "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .\n"
        )
        return build_vocabulary_terms.classify(
            {
                name: Graph().parse(data=prefixes + text + added.get(name, ""), format="turtle")
                for name, text in self.PUBLISHED.items()
            }
        )

    def test_a_path_of_broader_steps_may_cross_the_vocabularies(self) -> None:
        self.assertEqual(
            {
                SMN + "Counting": "method",
                SMN + "Mean": "statistical_modifier",
                GCDFO + "EstimateType": "estimate_type",
                GCDFO + "Snorkel": "method",
                GCDFO + "Visual": "method",
            },
            self.classify(),
        )

    def test_an_estimate_type_is_never_a_method(self) -> None:
        terms = self.classify(
            gcdfo=f"<{GCDFO}Type1> a skos:Concept ; "
            f"skos:broader <{SMN}Counting>, <{GCDFO}EstimateType> .\n"
        )
        self.assertEqual("estimate_type", terms[GCDFO + "Type1"])

    def test_an_edge_to_a_class_is_not_followed(self) -> None:
        terms = self.classify(
            gcdfo=f"<{GCDFO}Punned> a skos:Concept ; skos:broader <{PROCEDURE}> .\n"
            f"<{GCDFO}Class> a owl:Class ; skos:broader <{SMN}Counting> .\n"
            f"<{GCDFO}BelowClass> a skos:Concept ; skos:broader <{GCDFO}Class> .\n"
            f"<{GCDFO}PlainClass> a rdfs:Class ; skos:broader <{SMN}Counting> .\n"
            f"<{GCDFO}BelowPlainClass> a skos:Concept ; skos:broader <{GCDFO}PlainClass> .\n"
        )
        self.assertEqual("other", terms[GCDFO + "Punned"])
        self.assertEqual("other", terms[GCDFO + "BelowClass"])
        self.assertEqual("other", terms[GCDFO + "BelowPlainClass"])

    def test_a_term_that_only_the_other_vocabulary_names_is_not_declared(self) -> None:
        terms = self.classify(gcdfo=f"<{SMN}Restated> a <{PROCEDURE}> .\n")
        self.assertNotIn(SMN + "Restated", terms)

    def test_a_source_that_cannot_be_classified_stops_the_build(self) -> None:
        for expected, added in (
            (
                "is a method and a statistical modifier",
                f"<{SMN}Both> a <{PROCEDURE}>, <{MODIFIER}> .\n",
            ),
            (
                "outside smn and gcdfo",
                f"<{SMN}Away> a skos:Concept ; skos:broader <https://example.org/Method> .\n",
            ),
        ):
            with self.subTest(expected):
                with self.assertRaisesRegex(build_vocabulary_terms.BuildError, expected):
                    self.classify(smn=added)

    def test_a_source_with_no_term_stops_the_build(self) -> None:
        for name, text, expected in (
            ("gcdfo", "", "gcdfo declares no term"),
            ("smn", f"<{SMN}Stock> a owl:Class .\n", "no term is a method"),
        ):
            with self.subTest(expected):
                with mock.patch.dict(self.PUBLISHED, {name: text}):
                    with self.assertRaisesRegex(build_vocabulary_terms.BuildError, expected):
                        self.classify()

    def test_a_source_with_another_sha256_stops_the_build(self) -> None:
        errors = io.StringIO()
        with mock.patch.object(build_vocabulary_terms, "read_source", return_value=b"changed"):
            with contextlib.redirect_stderr(errors):
                self.assertEqual(1, build_vocabulary_terms.main(["--check"]))
        self.assertIn("docs/smn.ttl at df2ff25", errors.getvalue())
        self.assertIn("has the SHA-256", errors.getvalue())


if __name__ == "__main__":
    unittest.main()
