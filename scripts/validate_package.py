#!/usr/bin/env python3
"""Strict publication validator for Salmon Data Package directories."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import Counter, defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable, Iterator
from urllib.parse import urlparse

import jsonschema

import generate_artifacts
from shared_vocabulary_terms import judge_term, load_shared_terms


TABLE_ORDER = generate_artifacts.TABLE_ORDER
PROFILE_URL = generate_artifacts.PROFILE_URL
SOSA_USED_PROCEDURE = "http://www.w3.org/ns/sosa/usedProcedure"

# The terms of smn and gcdfo, each with its kind: a method, a statistical
# modifier, an estimate type or another term. The file names the commits of
# the ontologies that scripts/build_vocabulary_terms.py made it from, so a
# verdict needs no network and does not change on the day an ontology does.
VOCABULARY_TERMS_PATH = (
    Path(__file__).resolve().parents[1] / "vocabulary" / "method-and-modifier-terms.json"
)

# The IRIs that each vocabulary decides. metasalmon and metasalmonpy use the same
# two patterns, so the three agree on which IRIs are from another vocabulary.
VOCABULARY_IRIS = {
    "smn": re.compile(r"https?://w3id\.org/smn(#|/|$)"),
    "gcdfo": re.compile(r"https?://w3id\.org/gcdfo/salmon(#|$)"),
}

# The rule that a term of smn or gcdfo exists. It asks another list than the one
# above: the list that metasalmon and metasalmonpy ship.
TERM_EXISTS_RULE = "shared_vocabulary_terms_exist"

# What a field asks for, by the kind of term that it takes.
WANTED_TYPES = {
    "method": "sosa:Procedure",
    "statistical_modifier": "iop:StatisticalModifier",
}

# The license is recommended, not required, and any stated license is
# accepted (Brett, 2026-09-26: most datasets assign none). These two keep the
# canonical descriptor entry they had when they were the only two accepted: a
# dataset that states one of them must carry exactly this name, title and path.
KNOWN_LICENSES = {
    "Open Government Licence - Canada": {
        "name": "OGL-Canada-2.0",
        "title": "Open Government Licence - Canada",
        "path": "https://open.canada.ca/en/open-government-licence-canada",
    },
    "CC-BY-4.0": {
        "name": "CC-BY-4.0",
        "title": "Creative Commons Attribution 4.0 International",
        "path": "https://creativecommons.org/licenses/by/4.0/",
    },
}

# Text a metadata tool leaves in a field for a person to replace: the three
# prose markers metasalmon and metasalmonpy write, and the REVIEW: marker on a
# value still awaiting confirmation. It is a prompt, not a value. The pattern
# is the union of metasalmon's `.ms_is_review_placeholder()` and
# `.ms_is_review_iri()`: leading space and any case are allowed.
#
# It is applied to the license alone. The two-license allowlist refused every
# placeholder there only because it refused everything else too, so accepting
# any stated license would have let one through as a license.
UNRESOLVED_PLACEHOLDER = re.compile(
    r"^\s*(MISSING METADATA|MISSING DESCRIPTION|REVIEW REQUIRED|REVIEW)\s*:",
    re.IGNORECASE,
)

IRI_FIELDS = {
    "dataset": ("protocol_iri",),
    "tables": ("observation_unit_iri", "protocol_iri", "method_iri"),
    "column_dictionary": (
        "unit_iri",
        "term_iri",
        "property_iri",
        "entity_iri",
        "constraint_iri",
        "statistical_modifier_iri",
    ),
    "codes": ("vocabulary_iri", "term_iri"),
    "observation_components": ("component_relation_iri",),
}

# The metadata/column_dictionary.csv columns the core Frictionless field
# projection already expresses, mapped to the descriptor key each one becomes.
# `dataset_id` and `table_id` are the data resource's identity rather than a
# key of one field entry. Every OTHER column of column_dictionary.schema.json
# is a permitted optional key of a descriptor field entry, carried under the
# dictionary column's own name with the dictionary value unchanged.
#
# This is the projection contract, which the script has to own; it is not a
# copy of the dictionary contract. The permitted extra keys are derived from
# the schema at run time (`descriptor_annotation_keys()`), so a column added to
# the dictionary — as statistical_modifier_iri was in sdp-0.3.0 — is permitted
# without editing this script. Hub backlog #90, ruled 2026-08-24: both
# metasalmon and metasalmonpy project the term and I-ADOPT columns into the
# field entry, and the whole-entry `!=` this replaced rejected every annotated
# package.
DESCRIPTOR_PROJECTED_COLUMNS: dict[str, str | None] = {
    "dataset_id": None,
    "table_id": None,
    "column_name": "name",
    "column_label": "title",
    "column_description": "description",
    "value_type": "type",
    "required": "constraints",
}
DESCRIPTOR_CORE_KEYS = tuple(
    key for key in DESCRIPTOR_PROJECTED_COLUMNS.values() if key is not None
)


@dataclass
class PackageData:
    metadata: dict[str, list[dict[str, str]]]
    data_headers: dict[str, list[str]]
    data_rows: dict[str, list[dict[str, str]]]
    descriptor: dict | None


class Validator:
    def __init__(self, package_path: Path) -> None:
        self.package_path = package_path.resolve()
        self.bundle = generate_artifacts.load_schema_bundle()
        self.schemas = self.bundle["metadata_schemas"]
        self.errors: list[str] = []
        # The schema/sdp.rules.yaml id behind each entry of `errors`, or None
        # for a check no rule states, such as a CSV header or a field's type.
        self.error_rule_ids: list[str | None] = []
        # How many values each of these checks looked at. A package may leave
        # them out, and a check that found nothing to look at says nothing
        # about the package, so main() prints the numbers.
        self.looked_at = {
            "data resource titles": 0,
            "temporal values in datapackage.json": 0,
            "data files of metadata/tables.csv": 0,
            "methods and protocols of smn or gcdfo": 0,
            "statistical modifiers of smn or gcdfo": 0,
            "method codes of smn or gcdfo": 0,
            "addresses of terms of smn or gcdfo": 0,
        }
        # IRIs from another vocabulary, which no rule here could check. They do
        # not make the package invalid, and main() prints them.
        self.unresolved: list[str] = []
        # Terms that their vocabulary has deprecated or removed. They were real when
        # the package was written, so they do not make it invalid either.
        self.retired: list[str] = []
        self.vocabulary = load_vocabulary_terms()
        self.shared_terms = load_shared_terms()
        # The cells that a rule about methods or modifiers refused as absent, so that
        # one wrong address is one error.
        self._absent: set[str] = set()

        self._rule: str | None = None

    def error(self, message: str, rule: str | None = None) -> None:
        self.errors.append(message)
        self.error_rule_ids.append(rule or self._rule)

    @contextmanager
    def checking(self, rule: str) -> Iterator[None]:
        """Every error raised inside belongs to `rule`."""
        self._rule = rule
        try:
            yield
        finally:
            self._rule = None

    def validate(self) -> list[str]:
        if not self.package_path.exists():
            return [f"Package path does not exist: {self.package_path}"]
        if not self.package_path.is_dir():
            return [f"Package path is not a directory: {self.package_path}"]

        data = self.load_package()
        self.validate_metadata(data.metadata)
        self.validate_identity_and_joins(data)
        self.validate_vocabulary_terms(data.metadata)
        self.validate_terms_exist(data.metadata)
        self.validate_descriptor(data)
        return self.errors

    def load_package(self) -> PackageData:
        metadata: dict[str, list[dict[str, str]]] = {}
        for table_name in TABLE_ORDER:
            schema = self.schemas[table_name]
            path = self.package_path / schema["sdp:path"]
            if not path.exists():
                if schema["sdp:requirement"] == "required":
                    self.error(f"Missing required metadata file: {schema['sdp:path']}")
                metadata[table_name] = []
                continue
            metadata[table_name] = self.read_metadata_csv(table_name, path)

        descriptor_path = self.package_path / "datapackage.json"
        descriptor = None
        if descriptor_path.exists():
            try:
                descriptor = json.loads(descriptor_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError as exc:
                self.error(f"datapackage.json is not valid JSON: {exc}")
        else:
            self.error("Missing datapackage.json for strict publication validation.")

        return PackageData(
            metadata=metadata,
            data_headers={},
            data_rows={},
            descriptor=descriptor,
        )

    def read_metadata_csv(self, table_name: str, path: Path) -> list[dict[str, str]]:
        schema = self.schemas[table_name]
        expected_header = [field["name"] for field in schema["fields"]]
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as handle:
                reader = csv.DictReader(handle)
                actual_header = reader.fieldnames or []
                if actual_header != expected_header:
                    self.error(
                        f"{schema['sdp:path']} header must exactly be "
                        f"{expected_header}; found {actual_header}."
                    )
                rows = [
                    {key: normalize_cell(value) for key, value in row.items()}
                    for row in reader
                    if any(not is_blank(value) for value in row.values())
                ]
        except OSError as exc:
            self.error(f"Cannot read {schema['sdp:path']}: {exc}")
            return []

        for row_index, row in enumerate(rows, start=2):
            for field in schema["fields"]:
                value = row.get(field["name"], "")
                location = f"{schema['sdp:path']} row {row_index} field {field['name']}"
                self.validate_field_value(table_name, field, value, location)
        return rows

    def validate_metadata(self, metadata: dict[str, list[dict[str, str]]]) -> None:
        dataset_rows = metadata["dataset"]
        if len(dataset_rows) != 1:
            self.error(
                f"metadata/dataset.csv must contain exactly one dataset row; found {len(dataset_rows)}."
            )

        categorical_columns = [
            row
            for row in metadata["column_dictionary"]
            if row.get("column_role") == "categorical"
        ]
        if categorical_columns and not (self.package_path / "metadata" / "codes.csv").exists():
            self.error(
                "metadata/codes.csv is required because column_dictionary.csv has categorical columns.",
                rule="codes_required_for_categorical_columns",
            )

        for row_index, row in enumerate(metadata["column_dictionary"], start=2):
            if row.get("column_role") == "measurement":
                for field_name in ("unit_iri", "term_iri", "property_iri", "entity_iri"):
                    if is_blank(row.get(field_name)):
                        self.error(
                            "metadata/column_dictionary.csv row "
                            f"{row_index} measurement column {row.get('column_name', '<blank>')} "
                            f"requires {field_name}.",
                            rule="measurement_columns_require_iadopt_fields",
                        )

        for row_index, row in enumerate(metadata["codes"], start=2):
            if is_blank(row.get("code_value")) and is_blank(row.get("vocabulary_iri")):
                self.error(
                    "metadata/codes.csv row "
                    f"{row_index} requires code_value unless vocabulary_iri is provided.",
                    rule="code_value_required_without_vocabulary_iri",
                )

    def validate_field_value(
        self, table_name: str, field: dict, value: str, location: str
    ) -> None:
        constraints = field.get("constraints", {})
        if constraints.get("required") is True and is_blank(value):
            self.error(f"{location} is required.")
            return
        if is_blank(value):
            return

        if "enum" in constraints and value not in constraints["enum"]:
            self.error(
                f"{location} must be one of {constraints['enum']}; found {value!r}."
            )

        if "pattern" in constraints and re.fullmatch(constraints["pattern"], value) is None:
            self.error(f"{location} must match pattern {constraints['pattern']!r}.")

        if not value_matches_type(value, field["type"]):
            self.error(f"{location} must be a {field['type']} value; found {value!r}.")

        if "minimum" in constraints and field["type"] in {"integer", "number"}:
            try:
                if float(value) < float(constraints["minimum"]):
                    self.error(
                        f"{location} must be at least {constraints['minimum']}; found {value!r}."
                    )
            except ValueError:
                pass

        if field["name"] in ("temporal_start", "temporal_end"):
            self.validate_temporal_value(value, location)

        if table_name == "dataset" and field["name"] == "license":
            self.validate_license_value(value, location)

        if field["name"] in IRI_FIELDS.get(table_name, ()):
            for iri in cell_iris(field["name"], value):
                if not is_absolute_iri(iri):
                    self.error(f"{location} must be an absolute IRI; found {iri!r}.")

    def validate_temporal_value(self, value: str, location: str) -> None:
        # Second layer behind the schema pattern: the pattern fixes the shape,
        # this checks the calendar. The three shapes are the ones the profile
        # admits -- a year, a date, or an ISO 8601 instant in UTC. The instant
        # form is the one Brett ruled 2026-09-16 (hub question Q-51, option A):
        # T separator, Z zone marker, four-digit year, no fractional second.
        # strptime's %Y takes exactly four digits, so an unpadded pre-1000
        # year (hub item B-161, the readr residual) stays rejected here too.
        if re.fullmatch(r"\d{4}", value):
            year = int(value)
            if year < 1:
                self.error(f"{location} year must be between 0001 and 9999.")
            return
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
            try:
                datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                self.error(
                    f"{location} must be a valid YYYY-MM-DDTHH:MM:SSZ instant."
                )
            return
        try:
            date.fromisoformat(value)
        except ValueError:
            self.error(
                f"{location} must be a valid YYYY year, YYYY-MM-DD date, "
                "or YYYY-MM-DDTHH:MM:SSZ instant."
            )

    def validate_license_value(self, value: str, location: str) -> None:
        # Reached only for a non-blank value: a blank license states none,
        # which is valid. Refused here, against the CSV field, rather than in
        # the descriptor comparison, so a placeholder is refused whatever the
        # descriptor carries, including the placeholder text itself.
        if is_unresolved_placeholder(value):
            self.error(
                f"{location} holds an unresolved placeholder, {value!r}; "
                "state a license or leave the field blank."
            )

    def validate_identity_and_joins(self, data: PackageData) -> None:
        metadata = data.metadata
        dataset_ids = [row.get("dataset_id", "") for row in metadata["dataset"]]
        if len(dataset_ids) != len(set(dataset_ids)):
            self.error("metadata/dataset.csv dataset_id values must be unique.")
        dataset_id = dataset_ids[0] if len(dataset_ids) == 1 else None

        tables_by_key: dict[tuple[str, str], dict[str, str]] = {}
        for row_index, row in enumerate(metadata["tables"], start=2):
            key = (row.get("dataset_id", ""), row.get("table_id", ""))
            if dataset_id and row.get("dataset_id") != dataset_id:
                self.error(
                    f"metadata/tables.csv row {row_index} dataset_id does not match dataset.csv."
                )
            if key in tables_by_key:
                self.error(
                    f"metadata/tables.csv row {row_index} duplicates table_id "
                    f"{row.get('table_id')!r} within dataset {row.get('dataset_id')!r}."
                )
            tables_by_key[key] = row

            file_name = row.get("file_name", "")
            with self.checking("table_file_paths_exist"):
                target = self.validate_safe_table_path(
                    file_name, f"metadata/tables.csv row {row_index}"
                )
            if target is not None:
                header, rows = read_data_csv(target, self)
                data.data_headers[row.get("table_id", "")] = header
                data.data_rows[row.get("table_id", "")] = rows

        columns_by_table: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
        columns_by_key: dict[tuple[str, str, str], dict[str, str]] = {}
        seen_columns: set[tuple[str, str, str]] = set()
        for row_index, row in enumerate(metadata["column_dictionary"], start=2):
            table_key = (row.get("dataset_id", ""), row.get("table_id", ""))
            if table_key not in tables_by_key:
                self.error(
                    "metadata/column_dictionary.csv row "
                    f"{row_index} references unknown table_id {row.get('table_id')!r}."
                )
            column_key = (
                row.get("dataset_id", ""),
                row.get("table_id", ""),
                row.get("column_name", ""),
            )
            if column_key in seen_columns:
                self.error(
                    "metadata/column_dictionary.csv row "
                    f"{row_index} duplicates column_name {row.get('column_name')!r} "
                    f"within table {row.get('table_id')!r}."
                )
            seen_columns.add(column_key)
            columns_by_table[table_key].append(row)
            columns_by_key[column_key] = row

        self.validate_primary_keys(metadata["tables"], columns_by_table)
        self.validate_data_files(metadata["tables"], columns_by_table, data)
        self.validate_codes(metadata, columns_by_table, data)
        self.validate_observation_structures(
            metadata,
            dataset_id,
            tables_by_key,
            columns_by_key,
            data,
        )

    def validate_observation_structures(
        self,
        metadata: dict[str, list[dict[str, str]]],
        dataset_id: str | None,
        tables_by_key: dict[tuple[str, str], dict[str, str]],
        columns_by_key: dict[tuple[str, str, str], dict[str, str]],
        data: PackageData,
    ) -> None:
        structures_path = self.package_path / self.schemas["observation_structures"]["sdp:path"]
        components_path = self.package_path / self.schemas["observation_components"]["sdp:path"]
        structures_present = structures_path.exists()
        components_present = components_path.exists()
        if structures_present != components_present:
            self.error(
                "metadata/structure/observation_structures.csv and "
                "metadata/structure/observation_components.csv must be present together.",
                rule="observation_structure_files_are_paired",
            )
        if not structures_present or not components_present:
            return

        structures_by_key: dict[tuple[str, str, str], dict[str, str]] = {}
        for row_index, structure in enumerate(metadata["observation_structures"], start=2):
            if dataset_id and structure.get("dataset_id") != dataset_id:
                self.error(
                    "metadata/structure/observation_structures.csv row "
                    f"{row_index} dataset_id does not match dataset.csv."
                )
            table_key = (structure.get("dataset_id", ""), structure.get("table_id", ""))
            if table_key not in tables_by_key:
                self.error(
                    "metadata/structure/observation_structures.csv row "
                    f"{row_index} references unknown table_id {structure.get('table_id')!r}."
                )
            key = table_key + (structure.get("observation_structure_id", ""),)
            if key in structures_by_key:
                self.error(
                    "metadata/structure/observation_structures.csv row "
                    f"{row_index} duplicates observation_structure_id "
                    f"{structure.get('observation_structure_id')!r} within table "
                    f"{structure.get('table_id')!r}."
                )
            structures_by_key[key] = structure

        components_by_structure: dict[
            tuple[str, str, str], list[dict[str, str]]
        ] = defaultdict(list)
        seen_component_orders: set[tuple[str, str, str, str]] = set()
        seen_component_columns: set[tuple[str, str, str, str]] = set()
        for row_index, component in enumerate(metadata["observation_components"], start=2):
            structure_key = (
                component.get("dataset_id", ""),
                component.get("table_id", ""),
                component.get("observation_structure_id", ""),
            )
            if structure_key not in structures_by_key:
                self.error(
                    "metadata/structure/observation_components.csv row "
                    f"{row_index} references unknown observation structure {structure_key!r}."
                )
            column_key = (
                component.get("dataset_id", ""),
                component.get("table_id", ""),
                component.get("column_name", ""),
            )
            if column_key not in columns_by_key:
                self.error(
                    "metadata/structure/observation_components.csv row "
                    f"{row_index} references unknown column {component.get('column_name')!r}.",
                    rule="observation_components_reference_columns",
                )

            order_key = structure_key + (component.get("component_order", ""),)
            if order_key in seen_component_orders:
                self.error(
                    "metadata/structure/observation_components.csv row "
                    f"{row_index} duplicates component_order within {structure_key!r}.",
                    rule="observation_component_order",
                )
            seen_component_orders.add(order_key)

            bound_column_key = structure_key + (component.get("column_name", ""),)
            if bound_column_key in seen_component_columns:
                self.error(
                    "metadata/structure/observation_components.csv row "
                    f"{row_index} binds column {component.get('column_name')!r} more than once.",
                    rule="observation_component_order",
                )
            seen_component_columns.add(bound_column_key)
            components_by_structure[structure_key].append(component)

        measure_bindings: dict[tuple[str, str, str], tuple[str, str, str]] = {}
        for structure_key in structures_by_key:
            components = components_by_structure.get(structure_key, [])
            measure_components = [
                component
                for component in components
                if component.get("component_role") == "measure"
            ]
            if len(measure_components) != 1:
                self.error(
                    f"Observation structure {structure_key!r} must have exactly one measure component; "
                    f"found {len(measure_components)}.",
                    rule="one_measure_per_observation_structure",
                )
            dimension_count = sum(
                component.get("component_role") == "dimension"
                for component in components
            )
            if dimension_count < 1:
                self.error(
                    f"Observation structure {structure_key!r} must have at least one "
                    "dimension component.",
                    rule="dimensions_define_measure_grain",
                )

            orders = sorted(
                int(component["component_order"])
                for component in components
                if re.fullmatch(r"[+-]?\d+", component.get("component_order", ""))
            )
            if orders != list(range(1, len(components) + 1)):
                self.error(
                    f"Observation structure {structure_key!r} component_order values must be "
                    f"contiguous from 1; found {orders}.",
                    rule="observation_component_order",
                )

            for component in components:
                role = component.get("component_role")
                column_key = structure_key[:2] + (component.get("column_name", ""),)
                column = columns_by_key.get(column_key)
                if role == "measure":
                    if column is not None and column.get("column_role") != "measurement":
                        self.error(
                            f"Observation structure {structure_key!r} measure component "
                            f"{component.get('column_name')!r} must bind a measurement column.",
                            rule="observation_components_reference_columns",
                        )
                    if column_key in measure_bindings:
                        self.error(
                            f"Measurement column {column_key!r} is bound as the measure of more "
                            "than one observation structure.",
                            rule="one_measure_per_observation_structure",
                        )
                    measure_bindings[column_key] = structure_key
                if role in {"measure", "dimension"} and parse_bool(
                    component.get("required_when_observed")
                ) is not True:
                    self.error(
                        f"Observation structure {structure_key!r} {role} component "
                        f"{component.get('column_name')!r} must set required_when_observed to TRUE.",
                        rule="dimensions_define_measure_grain",
                    )
                if component.get("component_relation_iri") == SOSA_USED_PROCEDURE:
                    if role != "attribute":
                        self.error(
                            f"Observation structure {structure_key!r} sosa:usedProcedure "
                            "component must have component_role attribute.",
                            rule="observation_components_reference_columns",
                        )
                    if column is not None and column.get("column_role") != "categorical":
                        self.error(
                            f"Observation structure {structure_key!r} sosa:usedProcedure "
                            "component must bind a categorical column.",
                            rule="observation_components_reference_columns",
                        )

            if len(measure_components) == 1:
                self.validate_structure_data(
                    structure_key,
                    components,
                    measure_components[0],
                    metadata,
                    columns_by_key,
                    data,
                )

        measurement_columns = {
            key
            for key, column in columns_by_key.items()
            if column.get("column_role") == "measurement"
        }
        missing_measurements = sorted(measurement_columns - set(measure_bindings))
        if missing_measurements:
            self.error(
                "When observation structures are present, every measurement column "
                "must be bound as exactly one measure; missing "
                f"{missing_measurements!r}.",
                rule="one_measure_per_observation_structure",
            )

    def validate_structure_data(
        self,
        structure_key: tuple[str, str, str],
        components: list[dict[str, str]],
        measure_component: dict[str, str],
        metadata: dict[str, list[dict[str, str]]],
        columns_by_key: dict[tuple[str, str, str], dict[str, str]],
        data: PackageData,
    ) -> None:
        table_id = structure_key[1]
        measure_name = measure_component.get("column_name", "")
        dimensions = [
            component
            for component in components
            if component.get("component_role") == "dimension"
        ]
        attributes = [
            component
            for component in components
            if component.get("component_role") == "attribute"
        ]
        invariant_components = [measure_component, *attributes]
        values_by_dimensions: dict[tuple[str, ...], tuple[str, ...]] = {}

        codes_by_key = {
            (
                code.get("dataset_id", ""),
                code.get("table_id", ""),
                code.get("column_name", ""),
                code.get("code_value", ""),
            ): code
            for code in metadata["codes"]
            if not is_blank(code.get("code_value"))
        }
        procedure_attributes = [
            component
            for component in attributes
            if component.get("component_relation_iri") == SOSA_USED_PROCEDURE
        ]
        reported_procedure_codes: set[tuple[str, str]] = set()

        # A code list declares the complete allowed procedure domain. Validate
        # every enumerated value, even if this particular data version does not
        # use it, so a future row cannot activate an unregistered procedure.
        for procedure_component in procedure_attributes:
            column_name = procedure_component.get("column_name", "")
            procedure_codes = [
                code
                for code in metadata["codes"]
                if code.get("dataset_id", "") == structure_key[0]
                and code.get("table_id", "") == structure_key[1]
                and code.get("column_name", "") == column_name
                and not is_blank(code.get("code_value"))
            ]
            for code in procedure_codes:
                code_value = normalize_cell(code.get("code_value"))
                method_iri = normalize_cell(code.get("term_iri"))
                if is_blank(method_iri):
                    self.error(
                        f"Observation structure {structure_key!r} sosa:usedProcedure code "
                        f"{code_value!r} in column {column_name!r} requires a term_iri in "
                        "metadata/codes.csv.",
                        rule="row_varying_procedures_use_codes",
                    )
                elif not is_absolute_iri(method_iri):
                    self.error(
                        f"Observation structure {structure_key!r} sosa:usedProcedure code "
                        f"{code_value!r} term_iri must be an absolute IRI resolving to a "
                        f"shared-vocabulary sosa:Procedure concept: {method_iri!r}.",
                        rule="row_varying_procedures_use_codes",
                    )

        component_columns = {
            component.get("column_name", ""): columns_by_key.get(
                structure_key[:2] + (component.get("column_name", ""),),
                {},
            )
            for component in components
        }

        for row_index, row in enumerate(data.data_rows.get(table_id, []), start=2):
            measure_value = normalize_cell(row.get(measure_name, ""))
            if is_blank(measure_value):
                continue

            for component in components:
                if parse_bool(component.get("required_when_observed")) is True:
                    column_name = component.get("column_name", "")
                    if is_blank(row.get(column_name)):
                        self.error(
                            f"{table_id} row {row_index} observation structure "
                            f"{structure_key[2]!r} component {column_name!r} is empty but "
                            "required_when_observed is TRUE.",
                            rule="dimensions_define_measure_grain",
                        )

            dimension_values = tuple(
                normalize_typed_cell(
                    row.get(component.get("column_name", ""), ""),
                    component_columns[component.get("column_name", "")].get(
                        "value_type", "string"
                    ),
                )
                for component in dimensions
            )
            if all(not is_blank(value) for value in dimension_values):
                invariant_values = tuple(
                    normalize_typed_cell(
                        row.get(component.get("column_name", ""), ""),
                        component_columns[component.get("column_name", "")].get(
                            "value_type", "string"
                        ),
                    )
                    for component in invariant_components
                )
                previous = values_by_dimensions.get(dimension_values)
                if previous is not None and previous != invariant_values:
                    self.error(
                        f"Observation structure {structure_key!r} has conflicting values at "
                        f"dimension tuple {dimension_values!r}: {previous!r} and "
                        f"{invariant_values!r}.",
                        rule="dimensions_define_measure_grain",
                    )
                else:
                    values_by_dimensions[dimension_values] = invariant_values

            for procedure_component in procedure_attributes:
                column_name = procedure_component.get("column_name", "")
                code_value = normalize_cell(row.get(column_name, ""))
                if is_blank(code_value):
                    continue
                report_key = (column_name, code_value)
                if report_key in reported_procedure_codes:
                    continue
                reported_procedure_codes.add(report_key)
                code_key = structure_key[:2] + (column_name, code_value)
                code = codes_by_key.get(code_key, {})
                method_iri = normalize_cell(code.get("term_iri"))
                if is_blank(method_iri):
                    self.error(
                        f"Observation structure {structure_key!r} sosa:usedProcedure code "
                        f"{code_value!r} in column {column_name!r} requires a term_iri in "
                        "metadata/codes.csv.",
                        rule="row_varying_procedures_use_codes",
                    )
                elif not is_absolute_iri(method_iri):
                    self.error(
                        f"Observation structure {structure_key!r} sosa:usedProcedure code "
                        f"{code_value!r} term_iri must be an absolute IRI resolving to a "
                        f"shared-vocabulary sosa:Procedure concept: {method_iri!r}.",
                        rule="row_varying_procedures_use_codes",
                    )

    def validate_vocabulary_terms(self, metadata: dict[str, list[dict[str, str]]]) -> None:
        with self.checking("methods_are_sosa_procedures"):
            for table_name, field in (
                ("tables", "method_iri"),
                ("tables", "protocol_iri"),
                ("dataset", "protocol_iri"),
            ):
                self.validate_term_kind(
                    metadata, table_name, field, "method",
                    "methods and protocols of smn or gcdfo",
                )
        with self.checking("statistical_modifier_is_variable_identity"):
            self.validate_term_kind(
                metadata, "column_dictionary", "statistical_modifier_iri", "statistical_modifier",
                "statistical modifiers of smn or gcdfo",
            )

        def column_key(row: dict[str, str]) -> tuple[str, str, str]:
            return (row.get("dataset_id", ""), row.get("table_id", ""), row.get("column_name", ""))

        method_columns = {
            column_key(component)
            for component in metadata["observation_components"]
            if component.get("component_relation_iri") == SOSA_USED_PROCEDURE
        }
        with self.checking("row_varying_procedures_use_codes"):
            self.validate_term_kind(
                metadata, "codes", "term_iri", "method",
                "method codes of smn or gcdfo",
                applies=lambda code: column_key(code) in method_columns,
            )

    def validate_term_kind(
        self,
        metadata: dict[str, list[dict[str, str]]],
        table_name: str,
        field: str,
        wanted: str,
        looked_at: str,
        applies: Callable[[dict[str, str]], bool] = lambda row: True,
    ) -> None:
        """Report each IRI of a field that is absent, unreachable or unresolved.

        The three outcomes are the ones that schema/sdp.rules.yaml defines. A
        blank cell and a value that is not an absolute IRI are left out here,
        because other checks report them.
        """
        for row_index, row in enumerate(metadata[table_name], start=2):
            iri = normalize_cell(row.get(field))
            if is_blank(iri) or not is_absolute_iri(iri) or not applies(row):
                continue
            place = f"{self.schemas[table_name]['sdp:path']} row {row_index} field {field}: {iri}"
            home = next((name for name, own in VOCABULARY_IRIS.items() if own.match(iri)), None)
            if home is None:
                self.unresolved.append(
                    f"{place} is unresolved: it is not in a vocabulary that this script knows "
                    f"({', '.join(VOCABULARY_IRIS)}), so {self._rule} was not checked for it."
                )
                continue
            self.looked_at[looked_at] += 1
            kind = self.vocabulary.kinds.get(iri)
            source = f"{home} at commit {self.vocabulary.commits[home][:7]}"
            if kind is None:
                self.error(f"{place} is absent: {source} does not declare it.")
                self._absent.add(place)
            elif kind == "estimate_type":
                self.error(
                    f"{place} is unreachable: it is gcdfo:EstimateType or a term below it, which "
                    "classifies the quality of an estimate and is neither a method nor a "
                    "statistical modifier."
                )
            elif kind != wanted:
                self.error(
                    f"{place} is unreachable: {source} declares it, and no skos:broader path "
                    f"from it ends at a resource typed {WANTED_TYPES[wanted]}."
                )

    def validate_terms_exist(self, metadata: dict[str, list[dict[str, str]]]) -> None:
        """Refuse an address where a term of smn or gcdfo would be, and there is none.

        Every IRI field is asked, also the ones that a rule about methods or
        modifiers reads: such a rule leaves out another spelling of an address.
        """
        with self.checking(TERM_EXISTS_RULE):
            for table_name, fields in IRI_FIELDS.items():
                path = self.schemas[table_name]["sdp:path"]
                for row_index, row in enumerate(metadata[table_name], start=2):
                    for field in fields:
                        for iri in cell_iris(field, normalize_cell(row.get(field))):
                            outcome, detail = judge_term(iri, self.shared_terms)
                            if outcome is None:
                                continue
                            self.looked_at["addresses of terms of smn or gcdfo"] += 1
                            place = f"{path} row {row_index} field {field}: {iri}"
                            if outcome == "listed" or place in self._absent:
                                continue
                            if outcome == "retired":
                                self.retired.append(f"{place} {detail}")
                                continue
                            self.error(f"{place} {detail}")
                            # The refusal says more than "not checked" does.
                            self.unresolved = [
                                message for message in self.unresolved
                                if not message.startswith(f"{place} ")
                            ]

    def validate_safe_table_path(self, file_name: str, location: str) -> Path | None:
        if is_blank(file_name):
            self.error(f"{location} file_name is required.")
            return None
        if "://" in file_name or file_name.startswith("//"):
            self.error(f"{location} file_name must not be a URL: {file_name!r}.")
            return None
        if "\\" in file_name:
            self.error(f"{location} file_name must use forward slashes, not backslashes.")
            return None
        if re.match(r"^[A-Za-z]:", file_name):
            self.error(f"{location} file_name must not be a Windows drive path.")
            return None

        posix_path = PurePosixPath(file_name)
        if posix_path.is_absolute() or ".." in posix_path.parts:
            self.error(f"{location} file_name must be a safe relative path: {file_name!r}.")
            return None

        target = self.package_path / Path(*posix_path.parts)
        if not target.exists():
            self.error(f"{location} file_name points to missing file: {file_name!r}.")
            return None
        try:
            target_real = target.resolve(strict=True)
            target_real.relative_to(self.package_path)
        except (OSError, ValueError):
            self.error(f"{location} file_name escapes the package root: {file_name!r}.")
            return None
        if not target.is_file():
            self.error(f"{location} file_name must point to a file: {file_name!r}.")
            return None
        return target

    def validate_primary_keys(
        self,
        table_rows: list[dict[str, str]],
        columns_by_table: dict[tuple[str, str], list[dict[str, str]]],
    ) -> None:
        for row_index, table in enumerate(table_rows, start=2):
            primary_key = table.get("primary_key", "")
            if is_blank(primary_key):
                continue
            if ", " in primary_key or " ," in primary_key:
                self.error(
                    f"metadata/tables.csv row {row_index} primary_key must be comma-separated with no spaces."
                )
            column_names = {
                column["column_name"]
                for column in columns_by_table[(table.get("dataset_id", ""), table.get("table_id", ""))]
            }
            for key_part in [part.strip() for part in primary_key.split(",") if part.strip()]:
                if key_part not in column_names:
                    self.error(
                        f"metadata/tables.csv row {row_index} primary_key references missing column {key_part!r}."
                    )

    def validate_data_files(
        self,
        table_rows: list[dict[str, str]],
        columns_by_table: dict[tuple[str, str], list[dict[str, str]]],
        data: PackageData,
    ) -> None:
        for table in table_rows:
            table_id = table.get("table_id", "")
            if table_id not in data.data_headers:
                # The file could not be read, which is already an error. It has
                # no header to compare.
                continue
            table_key = (table.get("dataset_id", ""), table_id)
            dictionary_rows = columns_by_table[table_key]
            expected_header = [row["column_name"] for row in dictionary_rows]
            actual_header = data.data_headers.get(table_id, [])
            if actual_header != expected_header:
                self.error(
                    f"{table.get('file_name')} header must exactly match "
                    "metadata/column_dictionary.csv rows for table "
                    f"{table_id!r}; expected {expected_header}, found {actual_header}.",
                    rule="column_dictionary_matches_data_headers",
                )

            for data_index, data_row in enumerate(data.data_rows.get(table_id, []), start=2):
                for column in dictionary_rows:
                    column_name = column["column_name"]
                    value = normalize_cell(data_row.get(column_name, ""))
                    location = f"{table.get('file_name')} row {data_index} field {column_name}"
                    if parse_bool(column.get("required")) is True and is_blank(value):
                        self.error(f"{location} is required by column_dictionary.csv.")
                        continue
                    if not is_blank(value) and not value_matches_type(
                        value, column.get("value_type", "string")
                    ):
                        self.error(
                            f"{location} must be a {column.get('value_type')} value; found {value!r}."
                        )

    def validate_codes(
        self,
        metadata: dict[str, list[dict[str, str]]],
        columns_by_table: dict[tuple[str, str], list[dict[str, str]]],
        data: PackageData,
    ) -> None:
        categorical_columns = {
            (row.get("dataset_id", ""), row.get("table_id", ""), row.get("column_name", ""))
            for row in metadata["column_dictionary"]
            if row.get("column_role") == "categorical"
        }

        code_rows_by_key: dict[tuple[str, str, str, str], dict[str, str]] = {}
        conflict_fields = (
            "code_label",
            "code_description",
            "vocabulary_iri",
            "term_iri",
            "term_type",
        )
        for row_index, code in enumerate(metadata["codes"], start=2):
            column_key = (
                code.get("dataset_id", ""),
                code.get("table_id", ""),
                code.get("column_name", ""),
            )
            if column_key not in categorical_columns:
                self.error(
                    f"metadata/codes.csv row {row_index} targets a non-categorical or unknown column: "
                    f"{column_key!r}."
                )
            code_key = column_key + (code.get("code_value", ""),)
            if code_key in code_rows_by_key:
                existing = code_rows_by_key[code_key]
                differing = [
                    field
                    for field in conflict_fields
                    if normalize_cell(existing.get(field)) != normalize_cell(code.get(field))
                ]
                if differing:
                    self.error(
                        f"metadata/codes.csv row {row_index} conflicts with another row for "
                        f"{code_key!r} on {', '.join(differing)}."
                    )
            else:
                code_rows_by_key[code_key] = code

        if not (self.package_path / self.schemas["codes"]["sdp:path"]).exists():
            # A missing codes.csv is already an error where a categorical column
            # needs one. It does not become an error for every value as well.
            return

        for table_key, dictionary_rows in columns_by_table.items():
            table_id = table_key[1]
            categorical_names = [
                row["column_name"]
                for row in dictionary_rows
                if row.get("column_role") == "categorical"
            ]
            for data_index, data_row in enumerate(data.data_rows.get(table_id, []), start=2):
                for column_name in categorical_names:
                    observed = normalize_cell(data_row.get(column_name, ""))
                    if is_blank(observed):
                        continue
                    code_key = table_key + (column_name, observed)
                    if code_key not in code_rows_by_key:
                        self.error(
                            f"{table_id} row {data_index} field {column_name} observed value "
                            f"{observed!r} has no matching metadata/codes.csv code_value."
                        )

    def validate_descriptor(self, data: PackageData) -> None:
        descriptor = data.descriptor
        if descriptor is None:
            return

        expected_profile = generate_artifacts.render_profile(self.bundle)
        validator = jsonschema.Draft7Validator(expected_profile)
        for error in sorted(validator.iter_errors(descriptor), key=str):
            self.error(f"datapackage.json profile validation: {error.message}")

        if descriptor.get("profile") != PROFILE_URL:
            self.error(f"datapackage.json profile must be {PROFILE_URL}.")

        with self.checking("datapackage_consistent_with_csv_metadata"):
            self.validate_descriptor_agreement(descriptor, data)

    def validate_descriptor_agreement(self, descriptor: dict, data: PackageData) -> None:
        metadata = data.metadata
        dataset = metadata["dataset"][0] if len(metadata["dataset"]) == 1 else {}
        if dataset:
            descriptor_checks = {
                "id": "dataset_id",
                "title": "title",
                "description": "description",
            }
            for descriptor_field, csv_field in descriptor_checks.items():
                if normalize_cell(descriptor.get(descriptor_field)) != normalize_cell(dataset.get(csv_field)):
                    self.error(
                        f"datapackage.json {descriptor_field} must match "
                        f"metadata/dataset.csv {csv_field}."
                    )
            self.validate_descriptor_license(descriptor, dataset)
            self.validate_descriptor_contributors(descriptor, dataset)
            self.validate_descriptor_temporal(descriptor, dataset)

        resources = descriptor.get("resources", [])
        if not isinstance(resources, list):
            self.error("datapackage.json resources must be an array.")
            return
        with_path = [
            resource
            for resource in resources
            if isinstance(resource, dict) and isinstance(resource.get("path"), str)
        ]
        resources_by_path = {resource["path"]: resource for resource in with_path}

        self.validate_descriptor_metadata_resources(resources_by_path)
        self.validate_descriptor_data_resources(with_path, resources_by_path, data)

    def validate_descriptor_license(self, descriptor: dict, dataset: dict[str, str]) -> None:
        license_text = normalize_cell(dataset.get("license"))
        licenses = descriptor.get("licenses")
        if is_blank(license_text):
            # No license stated, so the descriptor claims none: `licenses` is
            # absent or an empty array. The key's presence is tested rather
            # than its value, because an explicit null is neither, and
            # Frictionless requires an array whenever the key is present.
            if "licenses" in descriptor and licenses != []:
                self.error(
                    "datapackage.json licenses must be absent, or an empty array, "
                    "when metadata/dataset.csv states no license."
                )
            return
        if is_unresolved_placeholder(license_text):
            # Already refused against the CSV field; there is no license here
            # to compare the descriptor with.
            return
        if not isinstance(licenses, list) or not licenses:
            self.error("datapackage.json licenses must include the dataset license.")
            return
        entries = [entry for entry in licenses if isinstance(entry, dict)]
        expected = KNOWN_LICENSES.get(license_text)
        if expected is not None:
            if not any(
                all(entry.get(key) == value for key, value in expected.items())
                for entry in entries
            ):
                self.error(
                    "datapackage.json licenses must map "
                    f"{license_text!r} to name={expected['name']!r}, "
                    f"title={expected['title']!r}, and path={expected['path']!r}."
                )
            return
        # Any other stated license: an SPDX-style identifier, a name or a URL.
        # One entry must carry the same text in whichever of the three keys
        # suits it.
        if not any(
            entry.get(key) == license_text
            for entry in entries
            for key in ("name", "title", "path")
        ):
            self.error(
                "datapackage.json licenses must carry the dataset license "
                f"{license_text!r} as a license name, title, or path."
            )

    def validate_descriptor_contributors(self, descriptor: dict, dataset: dict[str, str]) -> None:
        contributors = descriptor.get("contributors")
        if not isinstance(contributors, list):
            self.error("datapackage.json contributors must be an array.")
            return
        if not any(
            contributor.get("role") == "creator"
            and contributor.get("title") == dataset.get("creator")
            for contributor in contributors
            if isinstance(contributor, dict)
        ):
            self.error("datapackage.json contributors must include the dataset creator.")
        if not any(
            contributor.get("role") == "contact"
            and contributor.get("title") == dataset.get("contact_name")
            and contributor.get("email") == dataset.get("contact_email")
            for contributor in contributors
            if isinstance(contributor, dict)
        ):
            self.error("datapackage.json contributors must include the dataset contact.")

    def validate_descriptor_temporal(self, descriptor: dict, dataset: dict[str, str]) -> None:
        # A descriptor that leaves a bound out omits it, and one that carries
        # another value contradicts the CSV. metasalmon and metasalmonpy draw
        # the same line, here and for the title of a data resource.
        temporal = descriptor.get("temporal")
        if not isinstance(temporal, dict):
            return
        for bound in ("start", "end"):
            if bound not in temporal:
                continue
            self.looked_at["temporal values in datapackage.json"] += 1
            expected = normalize_cell(dataset.get(f"temporal_{bound}"))
            if normalize_cell(temporal[bound]) != expected:
                self.error(
                    f"datapackage.json temporal.{bound} must match metadata/dataset.csv "
                    f"temporal_{bound} {expected!r}; found {temporal[bound]!r}."
                )

    def validate_descriptor_metadata_resources(self, resources_by_path: dict[str, dict]) -> None:
        for table_name in TABLE_ORDER:
            schema = self.schemas[table_name]
            path = schema["sdp:path"]
            if (
                schema["sdp:requirement"] != "required"
                and not (self.package_path / path).exists()
            ):
                continue
            expected = generate_artifacts.metadata_resource(table_name, schema)
            resource = resources_by_path.get(path)
            if resource is None:
                self.error(f"datapackage.json resources must include {path}.")
                continue
            for field in ("name", "path", "profile", "schema"):
                if resource.get(field) != expected[field]:
                    self.error(
                        f"datapackage.json resource {path} field {field} must be "
                        f"{expected[field]!r}; found {resource.get(field)!r}."
                    )

    def validate_descriptor_data_resources(
        self, resources: list[dict], resources_by_path: dict[str, dict], data: PackageData
    ) -> None:
        metadata = data.metadata
        columns_by_table: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
        for column in metadata["column_dictionary"]:
            columns_by_table[(column.get("dataset_id", ""), column.get("table_id", ""))].append(column)

        # Two tables can share a data file, and each has its own resource. So the
        # name tells them apart, and the path alone counts only where no resource
        # at that path has the table_id as its name.
        resources_by_path_and_name = {
            (resource["path"], normalize_cell(resource.get("name"))): resource
            for resource in resources
        }
        # With more resources than tables at a path, one of them would be compared
        # with nothing.
        listed = Counter(resource["path"] for resource in resources)
        declared = Counter(table.get("file_name", "") for table in metadata["tables"])
        self.looked_at["data files of metadata/tables.csv"] += len(declared)
        for path, tables in declared.items():
            if listed[path] > tables:
                self.error(
                    f"datapackage.json has {listed[path]} resources for {path}, and "
                    f"metadata/tables.csv declares {tables} there."
                )

        for table in metadata["tables"]:
            path = table.get("file_name", "")
            resource = resources_by_path_and_name.get(
                (path, normalize_cell(table.get("table_id"))), resources_by_path.get(path)
            )
            if resource is None:
                self.error(f"datapackage.json resources must include data resource {path}.")
                continue
            if resource.get("title") is not None:
                self.looked_at["data resource titles"] += 1
                table_label = normalize_cell(table.get("table_label"))
                if normalize_cell(resource["title"]) != table_label:
                    self.error(
                        f"datapackage.json resource {path} title must match metadata/tables.csv "
                        f"table_label {table_label!r}; found {resource['title']!r}."
                    )
            if resource.get("profile") != "tabular-data-resource":
                self.error(f"datapackage.json resource {path} must use tabular-data-resource.")
            schema = resource.get("schema")
            if not isinstance(schema, dict):
                self.error(f"datapackage.json resource {path} must include an inline schema.")
                continue

            expected_primary_key = descriptor_primary_key(table.get("primary_key", ""))
            if expected_primary_key and schema.get("primaryKey") != expected_primary_key:
                self.error(
                    f"datapackage.json resource {path} primaryKey must be {expected_primary_key!r}; "
                    f"found {schema.get('primaryKey')!r}."
                )

            fields = schema.get("fields")
            if not isinstance(fields, list):
                self.error(f"datapackage.json resource {path} schema.fields must be an array.")
                continue
            dictionary_schema = self.schemas["column_dictionary"]
            expected_fields = [
                descriptor_field_from_column(column, dictionary_schema)
                for column in columns_by_table[(table.get("dataset_id", ""), table.get("table_id", ""))]
            ]
            actual_names = [
                field.get("name") if isinstance(field, dict) else None for field in fields
            ]
            if actual_names != [field["name"] for field in expected_fields]:
                self.error(
                    f"datapackage.json resource {path} schema.fields must match "
                    "metadata/column_dictionary.csv-derived fields."
                )
                continue
            annotation_keys = descriptor_annotation_keys(dictionary_schema)
            for field, expected in zip(fields, expected_fields):
                for issue in descriptor_field_issues(field, expected, annotation_keys):
                    self.error(
                        f"datapackage.json resource {path} schema.fields entry "
                        f"{expected['name']}: {issue}."
                    )


@dataclass(frozen=True)
class VocabularyTerms:
    kinds: dict[str, str]
    commits: dict[str, str]


def vocabulary_terms_sha256(lines: list[str]) -> str:
    return hashlib.sha256("".join(f"{line}\n" for line in lines).encode("utf-8")).hexdigest()


def load_vocabulary_terms(path: Path = VOCABULARY_TERMS_PATH) -> VocabularyTerms:
    """The terms file, refused when its terms are not the ones it was built with.

    A line that somebody added by hand would pass an invented method, and a line
    that was lost would refuse a real one, and neither verdict would say why.
    """
    content = json.loads(path.read_text(encoding="utf-8"))
    lines = content["terms"]
    found = vocabulary_terms_sha256(lines)
    if not lines or found != content["terms_sha256"]:
        raise ValueError(
            f"{path.name} has {len(lines)} terms with the SHA-256 {found}, and must have at least "
            f"one term and the SHA-256 {content['terms_sha256']}. "
            "Run python scripts/build_vocabulary_terms.py."
        )
    return VocabularyTerms(
        kinds=dict(line.rsplit(",", 1) for line in lines),
        commits={name: source["commit"] for name, source in content["sources"].items()},
    )


def normalize_cell(value: object) -> str:
    if value is None:
        return ""
    return str(value).strip()


def normalize_typed_cell(value: object, field_type: str) -> str:
    """Canonicalize already validated values for semantic equality checks."""
    text = normalize_cell(value)
    if text == "":
        return ""
    if field_type == "integer":
        return str(int(text))
    if field_type == "number":
        try:
            number = Decimal(text)
        except InvalidOperation:
            return text
        if number == 0:
            return "0"
        return format(number.normalize(), "f")
    if field_type == "boolean":
        return "true" if parse_bool(text) is True else "false"
    if field_type == "date":
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            return text
    if field_type == "datetime":
        candidate = text[:-1] + "+00:00" if text.endswith("Z") else text
        try:
            parsed = datetime.fromisoformat(candidate)
        except ValueError:
            return text
        if parsed.tzinfo is not None:
            parsed = parsed.astimezone(timezone.utc)
        return parsed.isoformat()
    if field_type == "year":
        return f"{int(text):04d}"
    return text


def cell_iris(field: str, value: str) -> list[str]:
    """The IRIs of one cell. Only constraint_iri holds more than one."""
    values = value.split(";") if field == "constraint_iri" else [value]
    return [iri.strip() for iri in values if iri.strip()]


def is_blank(value: object) -> bool:
    return normalize_cell(value) == ""


def is_unresolved_placeholder(value: object) -> bool:
    return UNRESOLVED_PLACEHOLDER.match(normalize_cell(value)) is not None


def parse_bool(value: object) -> bool | None:
    normalized = normalize_cell(value).lower()
    if normalized in {"true", "1", "yes"}:
        return True
    if normalized in {"false", "0", "no", ""}:
        return False
    return None


def value_matches_type(value: str, field_type: str) -> bool:
    if field_type == "string":
        return True
    if field_type == "integer":
        return re.fullmatch(r"[+-]?\d+", value) is not None
    if field_type == "number":
        try:
            float(value)
        except ValueError:
            return False
        return True
    if field_type == "boolean":
        return parse_bool(value) is not None
    if field_type == "date":
        try:
            date.fromisoformat(value)
        except ValueError:
            return False
        return True
    if field_type == "datetime":
        candidate = value[:-1] + "+00:00" if value.endswith("Z") else value
        try:
            datetime.fromisoformat(candidate)
        except ValueError:
            return False
        return True
    if field_type == "year":
        return re.fullmatch(r"\d{4}", value) is not None
    return False


def is_absolute_iri(value: str) -> bool:
    if any(char.isspace() for char in value):
        return False
    parsed = urlparse(value)
    if not parsed.scheme:
        return False
    if parsed.scheme in {"http", "https"} and not parsed.netloc:
        return False
    return True


def read_data_csv(path: Path, validator: Validator) -> tuple[list[str], list[dict[str, str]]]:
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            rows = [
                {key: normalize_cell(value) for key, value in row.items()}
                for row in reader
                if any(not is_blank(value) for value in row.values())
            ]
            return reader.fieldnames or [], rows
    except OSError as exc:
        validator.error(f"Cannot read data file {path.relative_to(validator.package_path)}: {exc}")
        return [], []


def descriptor_primary_key(primary_key: str) -> str | list[str] | None:
    if is_blank(primary_key):
        return None
    parts = [part.strip() for part in primary_key.split(",") if part.strip()]
    if len(parts) == 1:
        return parts[0]
    return parts


def descriptor_annotation_keys(schema: dict) -> list[str]:
    """Descriptor field keys permitted beyond the core projection.

    Derived from column_dictionary.schema.json: every dictionary column the
    core projection (`DESCRIPTOR_PROJECTED_COLUMNS`) does not already express,
    in schema order. There is deliberately no hand-written list to keep in
    step with the schema.
    """
    return [
        field["name"]
        for field in schema["fields"]
        if field["name"] not in DESCRIPTOR_PROJECTED_COLUMNS
    ]


def descriptor_field_from_column(column: dict[str, str], schema: dict) -> dict:
    """The descriptor field entry one column_dictionary.csv row projects to.

    The core keys are always present. Each annotation key permitted by
    `schema` is present when the dictionary cell is non-blank; a descriptor
    may omit any of them (see `descriptor_field_issues()`).
    """
    field = {
        "name": column.get("column_name", ""),
        "title": column.get("column_label", ""),
        "description": column.get("column_description", ""),
        "type": column.get("value_type", "string"),
    }
    if parse_bool(column.get("required")) is True:
        field["constraints"] = {"required": True}
    for key in descriptor_annotation_keys(schema):
        value = normalize_cell(column.get(key))
        if value != "":
            field[key] = value
    return field


def descriptor_field_issues(
    field: object, expected: dict, annotation_keys: list[str]
) -> list[str]:
    """Why a descriptor field entry disagrees with its dictionary-derived form.

    Core keys must match exactly, as before, presence included: a core key
    the projection omits (`constraints` on a non-required column) must be
    absent, not null, since `.get()` alone would read null as absent and
    Table Schema requires a carried `constraints` to be an object. Any other
    key must be a permitted annotation key (the descriptor MAY carry it) and,
    when carried, must equal the dictionary value exactly, untrimmed; a
    blank dictionary cell may be carried as an empty string or null. A key
    with no dictionary column behind it is an error, which is what the exact
    comparison this replaced was for.
    """
    if not isinstance(field, dict):
        return ["must be an object"]
    issues: list[str] = []
    for key in DESCRIPTOR_CORE_KEYS:
        if (key in field) != (key in expected) or field.get(key) != expected.get(key):
            wanted = "absent" if key not in expected else repr(expected[key])
            issues.append(f"{key} must be {wanted}; found {field.get(key)!r}")
    for key, actual in field.items():
        if key in DESCRIPTOR_CORE_KEYS:
            continue
        if key not in annotation_keys:
            issues.append(
                f"{key!r} is not a metadata/column_dictionary.csv column; "
                f"a field entry may carry only {annotation_keys}"
            )
            continue
        # The expected value is the CSV cell as read_metadata_csv() loaded it:
        # normalize_cell() strips every metadata cell on read (and
        # descriptor_field_from_column() strips it again), so the stripped
        # cell is the only rendering of the CSV value this validator holds,
        # and it is the baseline. The carried side is compared exactly,
        # untrimmed: the spec says the value is carried unchanged, and
        # stripping it here let " <iri> " pass although it is neither the
        # cell nor an absolute IRI (B-90 review follow-up). A blank cell may
        # be carried as "" or null, nothing else.
        expected_value = expected.get(key, "")
        carried = "" if actual is None else actual
        if not isinstance(carried, str) or carried != expected_value:
            issues.append(
                f"{key} must equal the metadata/column_dictionary.csv value "
                f"{expected_value!r}; found {actual!r}"
            )
    return issues


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package_path", help="Path to an SDP package directory")
    args = parser.parse_args(argv)

    validator = Validator(Path(args.package_path))
    errors = validator.validate()
    if errors:
        print(f"Strict SDP validation failed for {args.package_path}:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
    else:
        print(f"Strict SDP validation passed: {args.package_path}")
        found = [f"{name} {count}" for name, count in validator.looked_at.items() if count]
        missing = [name for name, count in validator.looked_at.items() if not count]
        if found:
            print(f"Checked: {'; '.join(found)}")
        if missing:
            print(f"Warning: the package has none of these, so nothing checked them: {'; '.join(missing)}")
    for message in validator.unresolved:
        print(f"Not checked: {message}")
    for message in validator.retired:
        print(f"Warning: {message}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
