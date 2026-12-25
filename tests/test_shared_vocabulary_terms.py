"""Each smn or gcdfo address of a package names a term that the vocabulary declares."""

from __future__ import annotations

import contextlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from shared_vocabulary_terms import (  # noqa: E402
    SHARED_TERMS_PATH,
    judge_term,
    load_shared_terms,
)
from validate_package import (  # noqa: E402
    IRI_FIELDS,
    TERM_EXISTS_RULE,
    Validator,
    load_vocabulary_terms,
    main,
)

from test_validate_package import read_csv, write_csv  # noqa: E402


SMN = "https://w3id.org/smn/"
GCDFO = "https://w3id.org/gcdfo/salmon#"
INVENTED = "InventedTermXyz123"
STOCK, UNIT = SMN + "Stock", GCDFO + "ConservationUnit"
# The examples, each with the number of smn and gcdfo addresses in its metadata.
EXAMPLES = {"minimal-example": 6, "mixed-grain-example": 2}

# The first two groups are the cases of metasalmonpy's tests/test_shared_vocabulary_terms.py,
# so that a spelling gets the same verdict from each validator.
OTHER_SPELLINGS = {
    STOCK: (
        "http://w3id.org/smn/Stock", "https://www.w3id.org/smn/Stock",
        "HTTPS://W3ID.ORG/smn/Stock", "https://w3id.org:443/smn/Stock",
        "https:/w3id.org/smn/Stock", "https:w3id.org/smn/Stock", "https:///w3id.org/smn/Stock",
        "https://user@w3id.org/smn/Stock", "https://w3id.org./smn/Stock",
        "https://w3id.org/smn/stock", "https://w3id.org/SMN/Stock", "https://w3id.org/smn/Stock/",
        "https://w3id.org/smn/Stock?x=1", "https://w3id.org/smn/Stock#a",
        "https://w3id.org/smn/Stock#", "https://w3id.org/smn//Stock", "https://w3id.org//smn/Stock",
        "https://w3id.org/smn/St%6Fck", "https://w3id.org/smn%2FStock", "https://w3id.org/smn#Stock",
        "https://w3id.org/smn/#Stock", "smn:Stock", "SMN:stock",
    ),
    UNIT: (
        "http://w3id.org/gcdfo/salmon#ConservationUnit",
        "https://w3id.org/gcdfo/Salmon#conservationunit",
        "https://w3id.org/gcdfo/salmon?v=2#ConservationUnit",
        "https://w3id.org/gcdfo//salmon#ConservationUnit",
        "https://w3id.org/gcdfo/salmon%23ConservationUnit",
        "https://w3id.org/gcdfo/salmon%2523ConservationUnit",
        "https://w3id.org/gcdfo/salmon/ConservationUnit",
        "https://w3id.org/gcdfo#ConservationUnit", "https://w3id.org/gcdfo/#ConservationUnit",
        "gcdfo:ConservationUnit",
    ),
}
NOT_IN_THE_LIST = (
    SMN + "NoSuchTerm", "smn:NoSuchTerm", "smn:modules/07-controlled-vocabularies",
    "https://w3id.org/smn/./NoSuchTerm", "https://w3id.org/smn/0.0.5#NoSuchTerm",
    "https://w3id.org/smn/2024", "https://w3id.org/smn/v2", "https://w3id.org/smn/research#NoSuchTerm",
    f"{STOCK};{SMN}Population", "https://w3id.org/smn/Stock.", SMN + "Stoc\u212a",
    GCDFO + "NaturalSpawnerCount", "gcdfo:NoSuchTerm", "https://w3id.org/gcdfo/salmon/0.0.9#NoSuchTerm",
    "https://w3id.org/gcdfo/salmon#a/b", "https://w3id.org/gcdfo/salmon/shapes#NoSuchTerm",
    "https://w3id.org/gcdfo#NoSuchTerm",
)
NOT_ASKED = (
    "", "https://w3id.org/smn", "https://w3id.org/smn/", "https://w3id.org/gcdfo/salmon",
    "https://w3id.org/gcdfo/salmon#", "https://w3id.org/gcdfo", "https://w3id.org/smn/0.0.5",
    "https://w3id.org/gcdfo/salmon/0.0.9", "https://w3id.org/smn/profile/hakai/SomeProfileTerm",
    "https://w3id.org/smn/modules/07-controlled-vocabularies", "https://w3id.org/smn/research",
    "https://w3id.org/gcdfo/salmon/shapes", "https://w3id.org/smnx/Stock",
    "https://w3id.org/gcdfo/salmonids#Stock", "https://example.org/smn/NoSuchTerm",
    "https://w3id.org@example.org/smn/NoSuchTerm", "http://rs.tdwg.org/dwc/terms/waterBody",
    "https://example.org/?see=https://w3id.org/smn/NoSuchTerm",
)


class JudgmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.terms = load_shared_terms()

    def test_a_term_of_the_list_is_accepted_as_the_list_spells_it(self) -> None:
        for iri in (STOCK, UNIT, GCDFO + "PacificFisheryManagementSubarea1-1", f"  {STOCK} "):
            self.assertEqual(("listed", ""), judge_term(iri, self.terms), iri)

    def test_another_spelling_is_refused_and_the_message_gives_the_iri(self) -> None:
        for exact, spellings in OTHER_SPELLINGS.items():
            for spelling in spellings:
                with self.subTest(spelling=spelling):
                    outcome, detail = judge_term(spelling, self.terms)
                    self.assertEqual("respelled", outcome)
                    self.assertTrue(detail.endswith(f"Write it as {exact}."), detail)

    def test_a_name_that_the_list_does_not_hold_is_refused(self) -> None:
        for iri in NOT_IN_THE_LIST:
            with self.subTest(iri=iri):
                self.assertEqual("unlisted", judge_term(iri, self.terms)[0])

    def test_an_address_that_is_no_place_of_a_term_is_not_asked(self) -> None:
        for iri in NOT_ASKED:
            with self.subTest(iri=iri):
                self.assertEqual((None, ""), judge_term(iri, self.terms))

    def test_a_retired_term_and_a_term_of_the_other_vocabulary_are_named(self) -> None:
        self.assertEqual("retired", judge_term(GCDFO + "EscapementMeasurement", self.terms)[0])
        outcome, detail = judge_term("gcdfo:Stock", self.terms)
        self.assertEqual("respelled", outcome)
        self.assertIn("which is a retired term", detail)
        self.assertTrue(detail.endswith(f"has a term of that name: {STOCK}."), detail)
        outcome, detail = judge_term(SMN + "SpawnerAbundance", self.terms)
        self.assertEqual("unlisted", outcome)
        self.assertTrue(detail.endswith(f"has a term of that name: {GCDFO}SpawnerAbundance."), detail)


class ListFileTests(unittest.TestCase):
    def test_a_changed_list_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            manifest = Path(shutil.copy(SHARED_TERMS_PATH, folder))
            terms = Path(shutil.copy(SHARED_TERMS_PATH.with_suffix(".csv"), folder))
            load_shared_terms(manifest)
            with terms.open("a", encoding="utf-8") as target:
                target.write(f"{SMN}{INVENTED},Invented,concept,FALSE\n")
            with self.assertRaisesRegex(ValueError, "Copy both files from metasalmon again"):
                load_shared_terms(manifest)

    def test_the_list_has_the_number_of_terms_that_its_manifest_gives(self) -> None:
        manifest = json.loads(SHARED_TERMS_PATH.read_text(encoding="utf-8"))
        self.assertEqual(
            {name: (one["terms"], one["retired"]) for name, one in manifest["vocabularies"].items()},
            {
                name: (len(one.by_iri), sum(term.retired for term in one.by_iri.values()))
                for name, one in load_shared_terms().items()
            },
        )

    def test_the_list_holds_each_term_of_the_method_file(self) -> None:
        # The two files are from different commits. A term that only the method file
        # holds would pass as a method and be refused as a term.
        terms = load_shared_terms()
        found = Counter()
        for iri in load_vocabulary_terms().kinds:
            found[judge_term(iri, terms)[0]] += 1
        # The two ontologies themselves are in the method file and are no terms.
        self.assertEqual(2, found.pop(None))
        self.assertLessEqual(set(found), {"listed", "retired"}, found)
        self.assertGreater(found["listed"], 300)


class PackageTests(unittest.TestCase):
    def package(self, source: Path) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(shutil.copytree(source, Path(folder.name) / source.name))

    def with_cell(self, source: Path, table: str, field: str, value: str, row: int = 0) -> Path:
        package = self.package(source)
        path = package / Validator(package).schemas[table]["sdp:path"]
        rows = read_csv(path)
        rows[row][field] = value
        write_csv(path, rows, rows[0].keys())
        return package

    def findings(self, package: Path) -> tuple[list[str | None], list[str], Validator]:
        validator = Validator(package)
        errors = validator.validate()
        # A changed cell can also make datapackage.json stale, which is not asked here.
        kept = [
            (rule, error) for rule, error in zip(validator.error_rule_ids, errors)
            if rule != "datapackage_consistent_with_csv_metadata"
        ]
        return [rule for rule, _ in kept], [error for _, error in kept], validator

    def test_each_term_of_both_examples_is_in_the_list(self) -> None:
        terms = load_shared_terms()
        for example, addresses in EXAMPLES.items():
            validator = Validator(ROOT / "examples" / example)
            self.assertEqual([], validator.validate())
            self.assertEqual([], validator.retired)
            asked = [
                iri
                for path in (ROOT / "examples" / example / "metadata").rglob("*.csv")
                for row in read_csv(path)
                for field, value in row.items() if field.endswith("_iri")
                for iri in value.split(";") if judge_term(iri, terms)[0]
            ]
            self.assertEqual({"listed"}, {judge_term(iri, terms)[0] for iri in asked}, example)
            self.assertEqual(len(asked), validator.looked_at["addresses of terms of smn or gcdfo"])
            self.assertEqual(addresses, len(asked), example)

    def test_an_invented_term_is_refused_once_in_every_iri_field(self) -> None:
        # The conformance package has each metadata file. A rule about methods or
        # modifiers may refuse the cell first, and then this rule is silent.
        good = ROOT / "conformance" / "good"
        asked = 0
        for table, fields in IRI_FIELDS.items():
            for field in fields:
                for invented in (SMN + INVENTED, "gcdfo:" + INVENTED):
                    with self.subTest(table=table, field=field, invented=invented):
                        row = 4 if table == "column_dictionary" else 0
                        rules, errors, _ = self.findings(
                            self.with_cell(good, table, field, invented, row)
                        )
                        about = [error for error in errors if f"field {field}: {invented} " in error]
                        self.assertEqual(1, len(about), errors)
                        self.assertNotIn(None, rules)
                        asked += 1
        self.assertEqual(26, asked)

    def test_the_minimal_example_with_an_invented_method_is_refused(self) -> None:
        minimal = ROOT / "examples" / "minimal-example"
        rules, errors, _ = self.findings(
            self.with_cell(minimal, "tables", "method_iri", GCDFO + INVENTED)
        )
        self.assertEqual(["methods_are_sosa_procedures"], rules, errors)

    def test_the_second_iri_of_a_list_is_asked(self) -> None:
        minimal = ROOT / "examples" / "minimal-example"
        rules, errors, _ = self.findings(
            self.with_cell(
                minimal, "column_dictionary", "constraint_iri", f"{STOCK}; {SMN}{INVENTED}", row=7
            )
        )
        self.assertEqual([TERM_EXISTS_RULE], rules, errors)
        self.assertIn(f"constraint_iri: {SMN}{INVENTED} is not a term of smn", errors[0])

    def test_another_spelling_of_a_method_is_refused_and_not_left_unchecked(self) -> None:
        minimal = ROOT / "examples" / "minimal-example"
        rules, errors, validator = self.findings(
            self.with_cell(minimal, "tables", "method_iri", "gcdfo:AerialSurveyCount")
        )
        self.assertEqual([TERM_EXISTS_RULE], rules, errors)
        self.assertEqual([], validator.unresolved)

    def test_a_retired_term_is_a_warning_that_the_command_prints(self) -> None:
        minimal = ROOT / "examples" / "minimal-example"
        retired = GCDFO + "EscapementMeasurement"
        package = self.with_cell(minimal, "column_dictionary", "entity_iri", retired, row=7)
        rules, _, _ = self.findings(package)
        self.assertEqual([], rules)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(0, main([str(package)]))
        self.assertIn("Warning: metadata/column_dictionary.csv row 9 field entity_iri: "
                      f"{retired} is a retired term", output.getvalue())


if __name__ == "__main__":
    unittest.main()
