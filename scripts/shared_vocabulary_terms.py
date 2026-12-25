"""Say whether an address is a term of smn or gcdfo, without a network.

`https://w3id.org/smn/<anything>` and `https://w3id.org/gcdfo/salmon#<anything>`
answer HTTP 200, because each site serves the whole ontology for any name. So a
request cannot tell a term from an invented one, and this list can.

`vocabulary/shared-vocabulary-terms.csv` has one row for each term: its IRI, its
label, its kind and whether it is retired. `vocabulary/shared-vocabulary-terms.json`
names the version and the source files of each vocabulary, and the SHA-256 of the
CSV. Both are metasalmon's files (`inst/extdata/`), byte for byte, and metasalmonpy
ships the same two. metasalmon's `scripts/build-shared-vocabulary-terms.py` builds
them. To take a newer list, copy both files; do not edit either by hand.

The judgment is the one that metasalmon (`R/shared-vocabulary-terms.R`) and
metasalmonpy (`shared_vocabulary_terms.py`) make, so the three validators refuse the
same addresses. A change here belongs in all three.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import string
from dataclasses import dataclass
from pathlib import Path


SHARED_TERMS_PATH = (
    Path(__file__).resolve().parents[1] / "vocabulary" / "shared-vocabulary-terms.json"
)


@dataclass(frozen=True)
class Term:
    iri: str
    name: str
    retired: bool


class Vocabulary:
    def __init__(self, version: str, terms: list[Term], ontologies: list[str]) -> None:
        self.version = version
        # The names of the ontology documents that sit where a term name would.
        self.ontologies = frozenset(ontologies)
        self.by_iri = {term.iri: term for term in terms}
        self.by_name = {ascii_lower(term.name): term for term in terms}
        self.current = {term.name: term for term in terms if not term.retired}


def load_shared_terms(path: Path = SHARED_TERMS_PATH) -> dict[str, Vocabulary]:
    """The list, refused when its terms file is not the one that its manifest describes.

    A row that somebody added would pass an invented term, and a row that was lost
    would refuse a real one, and neither verdict would say why.
    """
    manifest = json.loads(path.read_text(encoding="utf-8"))
    data = (path.parent / manifest["terms_file"]).read_bytes()
    found = hashlib.sha256(data).hexdigest()
    if found != manifest["terms_sha256"]:
        raise ValueError(
            f"{manifest['terms_file']} has the SHA-256 {found}, and {path.name} says "
            f"{manifest['terms_sha256']}. Copy both files from metasalmon again."
        )
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8"), newline="")))
    vocabularies = {}
    for name, described in manifest["vocabularies"].items():
        namespace = described["namespace"]
        terms = [
            Term(row["iri"], row["iri"][len(namespace):], row["retired"] == "TRUE")
            for row in rows
            if row["iri"].startswith(namespace)
        ]
        if not terms:
            raise ValueError(f"{manifest['terms_file']} has no term of {name}.")
        vocabularies[name] = Vocabulary(
            described["version"], terms, [iri.rsplit("/", 1)[-1] for iri in described["ontology_iris"]]
        )
    return vocabularies


# A term of smn is https://w3id.org/smn/<name>, and a term of gcdfo is
# https://w3id.org/gcdfo/salmon#<name>. An address that is nearly one, such as
# `http://` for `https://`, another letter case, `smn#Stock`, a trailing slash,
# `St%6Fck` or the short form `smn:Stock`, looks like a term to a reader. So each
# pattern takes the spellings of the place where a vocabulary's terms are, and what
# follows it is a term spelled exactly, another spelling of a term, or a name that
# the list does not hold. The patterns are lower case, and are matched against text
# that `ascii_lower()` has lowered.
_SITE = r"https?:/*(?:[^/?#]*@)?(?:www[.])?w3id[.]org[.]?(?::[0-9]+)?/+"

TERM_PLACES = {
    "smn": re.compile(rf"{_SITE}smn[/#]+|smn:"),
    # A fragment on `gcdfo` itself, with `salmon` left out, is a term position too,
    # because https://w3id.org/gcdfo answers 200 for it.
    "gcdfo": re.compile(rf"{_SITE}gcdfo(?:/+salmon[/#]+|/*#[/#]*)|gcdfo:"),
}

_ENCODED_PRINTABLE_ASCII = re.compile(r"%(2[1-9A-Fa-f]|[3-6][0-9A-Fa-f]|7[0-9A-Ea-e])")

_ASCII_LOWER = str.maketrans(string.ascii_uppercase, string.ascii_lowercase)


def percent_decode(text: str) -> str:
    """Decode each printable ASCII character, also where it was encoded twice."""
    while _ENCODED_PRINTABLE_ASCII.search(text):
        text = _ENCODED_PRINTABLE_ASCII.sub(lambda found: chr(int(found[1], 16)), text)
    return text


def ascii_lower(text: str) -> str:
    """Lower the 26 letters and nothing else, so that no text changes its length."""
    return text.translate(_ASCII_LOWER)


def judge_term(iri: str, vocabularies: dict[str, Vocabulary]) -> tuple[str | None, str]:
    """What the list says about one address, as an outcome and the rest of a sentence.

    None         the list is not asked: the address is not at a place of a term. It is
                 from another vocabulary, or it is the ontology itself, a version of
                 it, a path below the namespace or an ontology document
    "listed"     a current term, spelled as the list spells it
    "retired"    a term that its vocabulary has deprecated or removed
    "respelled"  another spelling of a term in the list
    "unlisted"   a name that the list does not hold
    """
    iri = iri.strip(" \t\r\n")
    # Spellings are compared with a query dropped and the encoding undone. An exact
    # term is looked up as written.
    spelled = re.sub(r"[?][^#]*", "", percent_decode(iri), count=1)
    lowered = ascii_lower(spelled)
    for vocabulary, known in vocabularies.items():
        place = TERM_PLACES[vocabulary].match(lowered)
        if place is None:
            continue
        exact = known.by_iri.get(iri)
        if exact is not None and not exact.retired:
            return "listed", ""
        root = place[0]
        rest = spelled[len(root):]
        name = rest.partition("#")[0].rstrip("/")
        if exact is None and _is_not_a_term_position(root, rest, name, known):
            return None, ""

        near = known.by_name.get(ascii_lower(name))
        listed = f"{vocabulary} {known.version}"
        elsewhere = _in_another_vocabulary(
            name if near is None else near.name,
            [other for key, other in vocabularies.items() if key != vocabulary],
        )
        retired = f"{listed} has deprecated or removed it.{elsewhere}"
        if exact is not None:
            return "retired", f"is a retired term: {retired}"
        if near is None:
            return "unlisted", (
                f"is not a term of {vocabulary}: it is not in vocabulary/"
                f"shared-vocabulary-terms.csv ({listed}). Correct the spelling, or choose a "
                f"term that is in the file.{elsewhere}"
            )
        if near.retired:
            return "respelled", (
                f"is another spelling of {near.iri}, which is a retired term: {retired}"
            )
        return "respelled", f"is not the exact IRI of a term of {listed}. Write it as {near.iri}."
    return None, ""


def _is_not_a_term_position(root: str, rest: str, name: str, known: Vocabulary) -> bool:
    if not name:
        return True
    # Only a name that follows a slash can be a version, an ontology document or the
    # head of a path. After `#`, and in a short form, it is one name.
    if not root.endswith("/") or "#" in root:
        return False
    # `Stock;https://...`, which is two addresses in a field that holds one, is not a
    # path below the namespace, because the first segment of a path is a plain name.
    if re.match(r"[A-Za-z0-9][A-Za-z0-9._~-]*/", name):
        return True
    # No term is a fragment of a version or of an ontology document.
    if "#" in rest[:-1]:
        return False
    return (
        re.fullmatch(r"[0-9]+[.][0-9]+[.][0-9]+", name) is not None or name in known.ontologies
    )


def _in_another_vocabulary(name: str, others: list[Vocabulary]) -> str:
    """Where the other vocabulary has a current term of this name. Terms have moved."""
    for other in others:
        if name in other.current:
            return f" Another vocabulary has a term of that name: {other.current[name].iri}."
    return ""
