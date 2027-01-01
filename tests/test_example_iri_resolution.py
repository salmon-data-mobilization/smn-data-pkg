"""Check the terms, review file and links of the examples, including the published RDF."""

from __future__ import annotations

import csv
import re
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urldefrag
from urllib.request import Request, urlopen

from rdflib import Graph, URIRef
from rdflib.namespace import OWL, RDF, SKOS


ROOT = Path(__file__).resolve().parents[1]
MINIMAL = ROOT / "examples" / "minimal-example"
MIXED_GRAIN = ROOT / "examples" / "mixed-grain-example"
DICTIONARY = MINIMAL / "metadata" / "column_dictionary.csv"

# The spawner count in this example is named NATURAL_SPAWNERS_TOTAL in the CSV.
SPAWNER_COLUMN = "NATURAL_SPAWNERS_TOTAL"
SPAWNER_ABUNDANCE = "https://w3id.org/gcdfo/salmon#SpawnerAbundance"
ABUNDANCE = "https://w3id.org/smn/Abundance"
ESCAPEMENT_ESTIMATE = "https://w3id.org/smn/EscapementEstimate"
YEAR_COLUMN = "ANALYSIS_YR"
RETURN_YEAR = "https://w3id.org/smn/returnYear"
ESTIMATE_METHODS = {
    "mark_recapture": "https://w3id.org/gcdfo/salmon#MarkRecaptureAnalysis",
    "expanded_count": "https://w3id.org/gcdfo/salmon#ExpansionMathematicalOperations",
}
SMN = "https://w3id.org/smn/"
TERM_FIELDS = ("term_iri", "term_type", "property_iri", "entity_iri", "constraint_iri")
MIXED_GRAIN_TERMS = {
    "brood_year": (SMN + "broodYear", "", "", "", ""),
    "return_year": (RETURN_YEAR, "", "", "", ""),
    "total_spawners": (
        SPAWNER_ABUNDANCE, "owl_class", ABUNDANCE, SMN + "Stock",
        f"{SMN}SpawnerStageContext;{SMN}BroodYearBasis",
    ),
    "recruits": (
        SMN + "RecruitAbundance", "owl_class", ABUNDANCE, SMN + "Stock",
        f"https://w3id.org/gcdfo/salmon#RecruitStageContext;{SMN}BroodYearBasis",
    ),
}
PLACEHOLDER = re.compile(r"https?://(?:www\.)?example\.|\b10\.1234/")
SOSA_PROCEDURE = URIRef("http://www.w3.org/ns/sosa/Procedure")
FETCH_TIMEOUT_SECONDS = 10


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as source:
        return list(csv.DictReader(source))


def dictionary_row(column: str) -> dict[str, str]:
    """Select by column name so CSV row order cannot change the assertion."""
    rows = [row for row in read_rows(DICTIONARY) if row["column_name"] == column]
    if len(rows) != 1:
        raise AssertionError(f"expected one {column} row, found {len(rows)}")
    return rows[0]


def require_rdf_type(graph: Graph, iri: str, expected_type: URIRef) -> None:
    """Require this subject's type; a document's HTTP 200 alone proves nothing."""
    if (URIRef(iri), RDF.type, expected_type) not in graph:
        raise AssertionError(f"{iri} has no rdf:type {expected_type} in its Turtle document")


def require_procedure(graph: Graph, iri: str) -> None:
    """Require a sosa:Procedure at zero or more skos:broader steps from this term."""
    if not any(
        (step, RDF.type, SOSA_PROCEDURE) in graph
        for step in graph.transitive_objects(URIRef(iri), SKOS.broader)
    ):
        raise AssertionError(f"{iri} reaches no sosa:Procedure in its Turtle document")


def unread_selections(path: Path) -> list[str]:
    """Each row of a review file that metasalmon and metasalmonpy do not read.

    Neither can read a file that has no ``decision`` or ``iri`` column. Both skip a
    row whose decision is not exactly ``accepted``, with no message.
    """
    return [
        f"row {number}: decision {row.get('decision')!r}, iri {row.get('iri')!r}"
        for number, row in enumerate(read_rows(path), start=1)
        if row.get("decision") != "accepted" or not row.get("iri")
    ]


def heading_anchors(page: Path) -> set[str]:
    """The anchors that GitHub gives the headings of a Markdown page."""
    anchors: set[str] = set()
    for heading in re.findall(r"^#{1,6}[ \t]+(.+?)[ \t#]*$", page.read_text(encoding="utf-8"), re.M):
        anchor = re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")
        repeat = sum(1 for known in anchors if re.fullmatch(re.escape(anchor) + r"(-\d+)?", known))
        anchors.add(f"{anchor}-{repeat}" if repeat else anchor)
    return anchors


def dead_relative_links(page: Path) -> list[str]:
    """Each relative Markdown link of ``page`` whose file, or heading in a Markdown file, does not exist."""
    dead = []
    for link in re.findall(r"\]\(([^)\s]+)\)", page.read_text(encoding="utf-8")):
        if re.match(r"[a-z][a-z0-9+.-]*:", link):
            continue
        path, anchor = urldefrag(link)
        target = page.parent / path if path else page
        if not target.exists():
            dead.append(link)
        elif anchor and target.suffix == ".md" and anchor.lower() not in heading_anchors(target):
            dead.append(link)
    return dead


def https_qudt_terms(directory: Path) -> list[str]:
    """Each QUDT term that a CSV or JSON file below ``directory`` names with https.

    QUDT names its terms with http, such as http://qudt.org/vocab/unit/INDIV. The
    https address opens the same page and is a different IRI, so a join on it finds
    nothing. A versioned address, such as https://qudt.org/3.1.1/vocab/unit/, is a
    document and not a term.
    """
    return [
        f"{path.relative_to(directory).as_posix()}: {iri}"
        for path in sorted(directory.rglob("*"))
        if path.suffix in {".csv", ".json"}
        for iri in re.findall(
            r"https://(?:www\.)?qudt\.org/vocab/[^\s\",;]*", path.read_text(encoding="utf-8")
        )
    ]


def fetch_turtle(iri: str) -> Graph:
    """Dereference a term's document with Turtle negotiation, and try once more after a slow reply."""
    document_iri, _ = urldefrag(iri)
    request = Request(document_iri, headers={"Accept": "text/turtle"})
    try:
        with urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
            document = response.read()
    except HTTPError:
        raise
    except (URLError, TimeoutError, OSError):
        with urlopen(request, timeout=2 * FETCH_TIMEOUT_SECONDS) as response:
            document = response.read()
    return Graph().parse(data=document, format="turtle", publicID=document_iri)


class ExampleIriResolutionTests(unittest.TestCase):
    def test_minimal_spawner_row_uses_selected_terms(self) -> None:
        row = dictionary_row(SPAWNER_COLUMN)
        self.assertEqual(SPAWNER_ABUNDANCE, row["term_iri"])
        self.assertEqual("owl_class", row["term_type"])
        # "Natural" in NuSEDS says where the fish spawn, not their origin.
        self.assertEqual("", row["constraint_iri"])
        self.assertEqual(ABUNDANCE, row["property_iri"])

    def test_minimal_year_column_says_which_year_it_gives(self) -> None:
        # A brood year and a return year differ by several years for the same fish.
        self.assertEqual(RETURN_YEAR, dictionary_row(YEAR_COLUMN)["term_iri"])

    def test_minimal_table_names_its_observation_unit(self) -> None:
        self.assertEqual(
            [ESCAPEMENT_ESTIMATE],
            [row["observation_unit_iri"] for row in read_rows(MINIMAL / "metadata" / "tables.csv")],
        )

    def test_minimal_table_names_a_method_only_if_every_row_uses_it(self) -> None:
        # The table once named an aerial survey for rows that say "Bank Walk" and "Dead Pitch".
        [table] = read_rows(MINIMAL / "metadata" / "tables.csv")
        methods = {row["ENUMERATION_METHODS"] for row in read_rows(MINIMAL / table["file_name"])}
        self.assertEqual({"Bank Walk", "Dead Pitch"}, methods)
        self.assertEqual("", table["method_iri"])

    def test_mixed_grain_method_codes_use_shared_terms(self) -> None:
        rows = read_rows(MIXED_GRAIN / "metadata" / "codes.csv")
        self.assertEqual(ESTIMATE_METHODS, {row["code_value"]: row["term_iri"] for row in rows})
        self.assertEqual({"skos_concept"}, {row["term_type"] for row in rows})

    def test_mixed_grain_columns_use_shared_terms(self) -> None:
        rows = read_rows(MIXED_GRAIN / "metadata" / "column_dictionary.csv")
        self.assertEqual(
            MIXED_GRAIN_TERMS,
            {row["column_name"]: tuple(row[field] for field in TERM_FIELDS) for row in rows if row["term_iri"]},
        )

    def test_no_example_or_template_names_a_placeholder_address(self) -> None:
        # People copy the examples, and an address at example.org opens no term.
        # Retires when the strict check of the packages refuses such an address itself.
        found = [
            path.relative_to(ROOT).as_posix()
            for folder in ("examples", "templates")
            for path in sorted((ROOT / folder).rglob("*"))
            if path.suffix in {".csv", ".json"}
            and PLACEHOLDER.search(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual([], found)
        for placeholder in ("https://example.org/x", "http://www.example.com/x", "10.1234/x"):
            self.assertTrue(PLACEHOLDER.search(placeholder), placeholder)

    def test_review_file_has_only_rows_that_the_packages_read(self) -> None:
        path = MIXED_GRAIN / "reproducibility" / "reviewed_semantic_selections.csv"
        self.assertTrue(read_rows(path))
        self.assertEqual([], unread_selections(path))

    def test_a_review_row_that_the_packages_skip_is_found(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "reviewed_semantic_selections.csv"
            path.write_text(
                "decision,iri\naccepted,https://example.org/a\naccept,https://example.org/b\n",
                encoding="utf-8",
            )
            self.assertEqual(
                ["row 2: decision 'accept', iri 'https://example.org/b'"], unread_selections(path)
            )
            path.write_text(
                "review_status,selected_iri\naccepted,https://example.org/a\n", encoding="utf-8"
            )
            self.assertEqual(["row 1: decision None, iri None"], unread_selections(path))

    def test_example_pages_have_no_dead_relative_link(self) -> None:
        pages = sorted((ROOT / "examples").rglob("*.md"))
        self.assertTrue(pages)
        for page in pages:
            with self.subTest(page=page.relative_to(ROOT).as_posix()):
                self.assertEqual([], dead_relative_links(page))

    def test_a_dead_file_or_heading_link_is_found(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "other.md").write_text("# Quick Start\n\n## Notes\n\n## Notes\n", encoding="utf-8")
            page = Path(folder) / "page.md"
            page.write_text(
                "## Here & there\n"
                "[a](other.md) [b](other.md#quick-start) [c](other.md#notes-1) [d](#here--there) "
                "[e](https://example.org/x#y) [f](other.md#quickstart) [g](missing.md) [h](#nowhere)\n",
                encoding="utf-8",
            )
            self.assertEqual(["other.md#quickstart", "missing.md", "#nowhere"], dead_relative_links(page))

    def test_examples_and_templates_name_qudt_terms_with_http(self) -> None:
        self.assertEqual("http://qudt.org/vocab/unit/INDIV", dictionary_row(SPAWNER_COLUMN)["unit_iri"])
        for name in ("examples", "templates"):
            with self.subTest(directory=name):
                self.assertTrue(list((ROOT / name).rglob("*.csv")))
                self.assertEqual([], https_qudt_terms(ROOT / name))

    def test_the_https_form_of_a_qudt_term_is_found(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "column_dictionary.csv").write_text(
                "unit_iri,source\n"
                "https://qudt.org/vocab/unit/INDIV,https://qudt.org/3.1.1/vocab/unit/\n"
                "http://qudt.org/vocab/unit/INDIV,\n",
                encoding="utf-8",
            )
            self.assertEqual(
                ["column_dictionary.csv: https://qudt.org/vocab/unit/INDIV"],
                https_qudt_terms(Path(folder)),
            )

    def test_type_check_rejects_missing_fragment_and_wrong_type_offline(self) -> None:
        graph = Graph().parse(
            data="""
                @prefix owl: <http://www.w3.org/2002/07/owl#> .
                @prefix skos: <http://www.w3.org/2004/02/skos/core#> .
                <https://example.org/terms#Present> a owl:Class .
                <https://example.org/terms#Concept> a skos:Concept .
            """,
            format="turtle",
        )
        require_rdf_type(graph, "https://example.org/terms#Present", OWL.Class)
        with self.assertRaisesRegex(AssertionError, "#Missing has no rdf:type"):
            require_rdf_type(graph, "https://example.org/terms#Missing", OWL.Class)
        with self.assertRaisesRegex(AssertionError, "#Concept has no rdf:type"):
            require_rdf_type(graph, "https://example.org/terms#Concept", OWL.Class)

    def test_procedure_check_follows_broader_steps_offline(self) -> None:
        graph = Graph().parse(
            data="""
                @prefix skos: <http://www.w3.org/2004/02/skos/core#> .
                @prefix sosa: <http://www.w3.org/ns/sosa/> .
                <https://example.org/terms#Method> a sosa:Procedure .
                <https://example.org/terms#Narrow> skos:broader <https://example.org/terms#Method> .
                <https://example.org/terms#Grade> skos:broader <https://example.org/terms#Grades> .
            """,
            format="turtle",
        )
        require_procedure(graph, "https://example.org/terms#Method")
        require_procedure(graph, "https://example.org/terms#Narrow")
        with self.assertRaisesRegex(AssertionError, "#Grade reaches no sosa:Procedure"):
            require_procedure(graph, "https://example.org/terms#Grade")

    def test_published_documents_contain_each_term_with_its_type(self) -> None:
        # The positive control checks that this runner can retrieve and parse
        # the known-good smn:Abundance document. It measures network reach and
        # Turtle delivery, not the existence of either target term. Skip only
        # on a transport outage; an HTTP response, invalid Turtle or a missing
        # triple is a failure. This skip retires when this check moves to a
        # network-required job where transport failure must fail the build.
        try:
            abundance_graph = fetch_turtle(ABUNDANCE)
        except HTTPError as error:
            self.fail(f"known-good {ABUNDANCE} returned HTTP {error.code}")
        except (URLError, TimeoutError, OSError) as error:
            raise unittest.SkipTest(f"cannot reach known-good {ABUNDANCE}: {error}") from error
        require_rdf_type(abundance_graph, ABUNDANCE, OWL.Class)

        row = dictionary_row(SPAWNER_COLUMN)
        methods = [
            (f"codes.csv {code['code_value']}", code["term_iri"], SKOS.Concept)
            for code in read_rows(MIXED_GRAIN / "metadata" / "codes.csv")
        ]
        unit = read_rows(MINIMAL / "metadata" / "tables.csv")[0]["observation_unit_iri"]
        mixed = [
            (f"{field} of {column}", iri,
             OWL.DatatypeProperty if column.endswith("_year") else SKOS.Concept if field == "constraint_iri" else OWL.Class)
            for column, terms in MIXED_GRAIN_TERMS.items()
            for field, value in zip(TERM_FIELDS, terms)
            for iri in value.split(";")
            if iri.startswith("http")
        ]
        for field, iri, expected_type in (
            ("term_iri", row["term_iri"], OWL.Class),
            ("property_iri", row["property_iri"], OWL.Class),
            ("entity_iri", row["entity_iri"], OWL.Class),
            ("observation_unit_iri", unit, OWL.Class),
            (f"term_iri of {YEAR_COLUMN}", dictionary_row(YEAR_COLUMN)["term_iri"], OWL.DatatypeProperty),
            *methods,
            *mixed,
        ):
            with self.subTest(field=field, iri=iri):
                if iri == ABUNDANCE:
                    graph = abundance_graph
                else:
                    try:
                        graph = fetch_turtle(iri)
                    except HTTPError as error:
                        self.fail(f"{field} {iri} returned HTTP {error.code}")
                    except (URLError, TimeoutError, OSError) as error:
                        # If the positive control has also become unreachable,
                        # this is a genuine outage. If it still works, the
                        # target's failed dereference is a broken example.
                        try:
                            fetch_turtle(ABUNDANCE)
                        except HTTPError as probe_error:
                            self.fail(
                                f"known-good {ABUNDANCE} returned HTTP {probe_error.code}"
                            )
                        except (URLError, TimeoutError, OSError) as probe_error:
                            raise unittest.SkipTest(
                                f"ontology network became unreachable: {probe_error}"
                            ) from probe_error
                        self.fail(f"{field} {iri} cannot be reached while {ABUNDANCE} can: {error}")
                require_rdf_type(graph, iri, expected_type)
                if field.startswith("codes.csv"):
                    require_procedure(graph, iri)
