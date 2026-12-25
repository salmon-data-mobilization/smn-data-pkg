# Minimal Example: NuSEDS Fraser-area Coho Sample

This is a minimal example of a Salmon Data Package (SDP) demonstrating the structure and metadata required for a valid SDP package.

## Package Contents

- `metadata/dataset.csv` - Dataset-level metadata
- `metadata/tables.csv` - Table metadata
- `metadata/column_dictionary.csv` - Column definitions with ontology links
- `metadata/codes.csv` - Controlled vocabulary codes (only when categorical columns exist)
- `data/nuseds-fraser-coho-sample.csv` - Minimal sample data table referenced from `metadata/tables.csv`
- `datapackage.json` - Generated package descriptor declaring the SDP Frictionless profile

## Dataset Description

This example package describes two rows in the format of the coho escapement records that NuSEDS (New Salmon Escapement Database System) exports for PFMA 29 (Fraser River watershed). The rows are invented, so no count or date here is a real one. The creator, contact and source in `metadata/dataset.csv` show how to fill those fields, and do not say where these two rows come from.

`metadata/dataset.csv` also demonstrates optional discovery/export fields (`contact_org`, `contact_position`, `update_frequency`, `topic_categories`, `keywords`, `security_classification`) that support downstream catalog export (for example EDH/GeoNetwork) without requiring source database schema changes.

This example shows semantic fields on one measurement column. `property_iri`,
`entity_iri`, optional `constraint_iri`, and optional
`statistical_modifier_iri` are I-ADOPT decomposition fields; `term_iri` is the
compound-variable pointer and `unit_iri` identifies the unit. A spawner count is
about a group of fish, so `entity_iri` is `smn:SalmonGroup`. Which group it is, here
a population of a Conservation Unit, is in the columns `POP_ID` and `FULL_CU_IN`.

`tables.csv` has no `method_iri`, because that field is for one method that applies to the whole table, and the two rows here come from different field methods: `Bank Walk` and `Dead Pitch`. The field method is in the data, in the column `ENUMERATION_METHODS`, and the method that made the estimate, which also differs between the rows, is in `ESTIMATE_METHOD`. The first column is not bound to `sosa:usedProcedure`, because one value can name several methods at once, such as `Stream Walk, Other`, and each code of a bound column needs its own term. The second is not bound either, because some of its codes, such as `Not Applicable`, name no method. A method never goes in the column dictionary, because it says how an observation was made and not what was observed. See [Methods](../../SPECIFICATION.md#methods-and-procedures).

## Usage

This example can be used to:
- Understand the SDP structure
- Test SDP validation tools
- Serve as a template for creating new SDP packages

See the [quick start](../../README.md#quick-start) for a walkthrough and the [specification](../../SPECIFICATION.md) for rules on each metadata file.
