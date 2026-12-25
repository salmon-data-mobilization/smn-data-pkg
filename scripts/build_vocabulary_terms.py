#!/usr/bin/env python3
"""Build the file that says which smn and gcdfo terms are methods or statistical modifiers.

`scripts/validate_package.py` reads `vocabulary/method-and-modifier-terms.json`
to check a method, the codes of a method column and a statistical modifier. The
file has one line for each term that the published ontologies declare, with one
of four kinds:

  method                reaches a resource typed sosa:Procedure by zero or more
                        skos:broader steps
  statistical_modifier  reaches one typed iop:StatisticalModifier in the same way
  estimate_type         is gcdfo:EstimateType or is below it, so it is not a
                        method whatever else it reaches
  other                 is declared, and is none of these

`schema/sdp.rules.yaml` states the conditions. An edge to an OWL class is not
followed, because the rules refuse it. metasalmon (`R/vocabulary-graph.R`) and
metasalmonpy (`vocabulary_graph.py`) apply the same conditions to the published
vocabularies when they validate a package.

    python scripts/build_vocabulary_terms.py          # rebuild the file
    python scripts/build_vocabulary_terms.py --check  # fail if it is stale

Both read the sources from GitHub, each at its commit. `--clone smn=DIR` and
`--clone gcdfo=DIR` read them from a local clone instead. rdflib is in
`requirements-test.txt`.

To move to newer ontologies, change `commit` and `sha256` in SOURCES. The
script stops at a SHA-256 that does not match and prints the one it found.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import urllib.request
from collections import Counter
from pathlib import Path

from rdflib import OWL, RDF, RDFS, Graph, URIRef
from rdflib.namespace import SKOS

from validate_package import VOCABULARY_IRIS, VOCABULARY_TERMS_PATH, vocabulary_terms_sha256

# The file that https://w3id.org serves for each vocabulary, at a commit of the
# main branch of its repository.
SOURCES = {
    "smn": {
        "repository": "https://github.com/salmon-data-mobilization/salmon-domain-ontology",
        "commit": "df2ff25246f8f18b90f1c975f063e5aace570faa",
        "path": "docs/smn.ttl",
        "sha256": "d5729fc87b6b8b543386ac0167a065ebece73a8cfdd888b77cdea819a47c8b9f",
    },
    "gcdfo": {
        "repository": "https://github.com/dfo-pacific-science/dfo-salmon-ontology",
        "commit": "9c05ffab76e89102b155fc48ab00ff8f34338ef1",
        "path": "docs/gcdfo.ttl",
        "sha256": "3173169d6f7fce4ec8e2a14eda0c6127635b0ec1e2ce9adee70986cd506e4bf7",
    },
}

SOSA_PROCEDURE = URIRef("http://www.w3.org/ns/sosa/Procedure")
ESTIMATE_TYPE = URIRef("https://w3id.org/gcdfo/salmon#EstimateType")
KIND_OF_TYPE = {
    SOSA_PROCEDURE: "method",
    URIRef("https://w3id.org/iadopt/ont/StatisticalModifier"): "statistical_modifier",
}


class BuildError(Exception):
    """The sources cannot give a file that the validator may use."""


def read_source(source: dict[str, str], clone: str | None) -> bytes:
    if clone:
        return subprocess.run(
            ["git", "-C", clone, "show", f"{source['commit']}:{source['path']}"],
            capture_output=True,
            check=True,
        ).stdout
    repository = source["repository"].removeprefix("https://github.com/")
    url = f"https://raw.githubusercontent.com/{repository}/{source['commit']}/{source['path']}"
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def owner(node: object) -> str | None:
    """The vocabulary whose namespace holds this term."""
    return next((name for name, iri in VOCABULARY_IRIS.items() if iri.match(str(node))), None)


def kind_of(term: URIRef, graph: Graph) -> str:
    kinds: set[str] = set()
    outside: list[str] = []
    seen: set[object] = set()
    waiting: list[object] = [term]
    while waiting:
        node = waiting.pop()
        if node in seen:
            continue
        seen.add(node)
        if node == ESTIMATE_TYPE:
            return "estimate_type"
        kinds.update(
            KIND_OF_TYPE[a_type] for a_type in graph.objects(node, RDF.type) if a_type in KIND_OF_TYPE
        )
        if owner(node) is None:
            outside.append(str(node))
        waiting.extend(
            other
            for other in graph.objects(node, SKOS.broader)
            if other != SOSA_PROCEDURE
            and (other, RDF.type, OWL.Class) not in graph
            and (other, RDF.type, RDFS.Class) not in graph
        )
    if len(kinds) > 1:
        raise BuildError(f"{term} is a method and a statistical modifier, and it may be only one")
    if kinds:
        return kinds.pop()
    if outside:
        # Neither ontology says what the outside term is, so the outcome is
        # "unresolved" and this file has no kind for that. It has not happened.
        raise BuildError(f"{term} has a skos:broader path to {outside[0]}, outside smn and gcdfo")
    return "other"


def classify(graphs: dict[str, Graph]) -> dict[str, str]:
    """The kind of each term that the vocabulary of its own namespace declares."""
    both = Graph()
    for graph in graphs.values():
        both += graph
    terms: dict[str, str] = {}
    for name, graph in graphs.items():
        declared = {
            subject
            for subject in graph.subjects(RDF.type, None)
            if isinstance(subject, URIRef) and owner(subject) == name
        }
        if not declared:
            raise BuildError(f"{name} declares no term")
        terms.update({str(term): kind_of(term, both) for term in declared})
    for kind in KIND_OF_TYPE.values():
        if kind not in terms.values():
            raise BuildError(f"no term is a {kind}")
    return terms


def render(terms: dict[str, str]) -> str:
    lines = [f"{iri},{kind}" for iri, kind in sorted(terms.items())]
    return json.dumps(
        {
            "note": (
                "Generated by scripts/build_vocabulary_terms.py from the files in `sources`. Do "
                "not edit. Each line of `terms` is the IRI of a term that smn or gcdfo declares, "
                "a comma, and its kind: method, statistical_modifier, estimate_type or other. The "
                "script says what the kinds mean. terms_sha256 is the SHA-256 of those lines as "
                "UTF-8, each with a newline after it."
            ),
            "sources": SOURCES,
            "terms_sha256": vocabulary_terms_sha256(lines),
            "terms": lines,
        },
        indent=2,
        ensure_ascii=False,
    ) + "\n"


def build(clones: dict[str, str]) -> dict[str, str]:
    graphs = {}
    for name, source in SOURCES.items():
        data = read_source(source, clones.get(name))
        found = hashlib.sha256(data).hexdigest()
        if found != source["sha256"]:
            raise BuildError(
                f"{name} {source['path']} at {source['commit']} has the SHA-256 {found}, "
                f"and SOURCES says {source['sha256']}"
            )
        graphs[name] = Graph().parse(data=data, format="turtle")
    return classify(graphs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="fail if the committed file is stale")
    parser.add_argument(
        "--clone",
        action="append",
        default=[],
        metavar="VOCABULARY=DIR",
        help="read the source of smn or gcdfo from a local clone",
    )
    args = parser.parse_args(argv)
    try:
        terms = build(dict(clone.split("=", 1) for clone in args.clone))
    except (BuildError, OSError, subprocess.CalledProcessError) as error:
        print(f"Cannot build {VOCABULARY_TERMS_PATH.name}: {error}", file=sys.stderr)
        return 1

    text = render(terms).encode("utf-8")
    if args.check:
        if not VOCABULARY_TERMS_PATH.is_file() or VOCABULARY_TERMS_PATH.read_bytes() != text:
            print(
                f"{VOCABULARY_TERMS_PATH.name} is stale. "
                "Run python scripts/build_vocabulary_terms.py.",
                file=sys.stderr,
            )
            return 1
    else:
        VOCABULARY_TERMS_PATH.parent.mkdir(exist_ok=True)
        VOCABULARY_TERMS_PATH.write_bytes(text)
    counts = Counter(terms.values())
    print(f"{len(terms)} terms: " + ", ".join(f"{counts[kind]} {kind}" for kind in sorted(counts)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
