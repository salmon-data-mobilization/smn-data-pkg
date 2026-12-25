# Changelog

All notable changes to the Salmon Data Package (SDP) specification will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- A test keeps each earlier version of the published profile unchanged. The documents call v0.2 frozen, but nothing checked it.
- `LICENSE`: the specification is licensed under CC BY 4.0. The repository had no license file, although the README linked to one.
- `CITATION.cff`, which gives the title, author, abstract, keywords and license that GitHub's citation box and a Zenodo archive of a release read.
- `conformance/`: packages that every SDP validator can run, two that meet every rule and at least one broken package for each rule in `schema/sdp.rules.yaml`, with the expected verdicts in `conformance/sdp-conformance.json`. CI runs `scripts/validate_package.py` on them. The first good package has the license `CC-BY-4.0`, and the second has the Open Government Licence - Canada, `OGL-Canada-2.0` (hub item B-519). The script accepts both and refuses every broken one. `conformance/known-gaps.json` is the place for a broken package that it does not refuse yet (hub item S-01).
- `vocabulary/method-and-modifier-terms.json`: the terms that the Salmon Domain Ontology (`df2ff25`) and the DFO Salmon Ontology (`9c05ffa`) declare, with one of four kinds for each: a method, a statistical modifier, an estimate type or another term. `scripts/build_vocabulary_terms.py` makes it from those two commits, and CI fails when the file is not what they give (hub item B-517).
- The rule `shared_vocabulary_terms_exist`: an address in an IRI field that is where a term of `smn` or `gcdfo` would be must be the exact IRI of a term that exists. `scripts/validate_package.py` accepted any absolute IRI there, and metasalmon and metasalmonpy already refuse such a package in strict mode. The list is theirs, `vocabulary/shared-vocabulary-terms.csv` and `.json`, byte for byte, so the three validators give one verdict, with no network. An invented name and another spelling of a real term are errors, and a retired term is a warning. A package that passed before can now fail. The conformance set has two broken packages for the rule.

### Changed
- The README names the Salmon Domain Ontology as the shared layer that columns and codes link to, and its Related Projects links point at the current repositories; the old links returned 404.
- `scripts/validate_package.py` reports a missing data file once and a missing `metadata/codes.csv` once. It also reported the missing file as a header that does not match, and the missing code list as an error for each value in the data. No verdict changes. Each error also carries the id of the rule behind it, in `Validator.error_rule_ids`.
- `scripts/validate_package.py` refuses a package whose `datapackage.json` gives a data resource another `title` than `table_label` in `metadata/tables.csv`, or another `temporal.start` or `temporal.end` than `metadata/dataset.csv`. It accepted both, and the rule `datapackage_consistent_with_csv_metadata` already forbade them. A `datapackage.json` that leaves the title or the dates out is still valid. For a package that passes, the script now prints how many titles and dates it compared, and warns when it found none (hub item B-516).
- `scripts/validate_package.py` compares each table in `metadata/tables.csv` with the data resource that has the same path and the `table_id` as its `name`. Before, two tables that share a data file were both compared with the last resource for that file. Where no resource has that name, it still uses the last one for the file. It also refuses a `datapackage.json` with more resources for a data file than `metadata/tables.csv` has tables there. Before, it accepted such a package when the last resource was right (hub item B-516).
- `scripts/validate_package.py` checks each method, protocol, method code and statistical modifier against `vocabulary/method-and-modifier-terms.json`, without a network. It accepted any absolute IRI, so a Hyatt estimate type passed as a method. The rules are not new. It reports the three outcomes that `schema/sdp.rules.yaml` defines. A term of `smn` or `gcdfo` that the ontology does not declare is absent, and one that is not a method or a modifier is unreachable. Both make the package invalid. A term from another vocabulary is unresolved: the script prints that it did not check the term, and accepts the package (hub item B-517).

### Fixed
- The examples name the QUDT unit with QUDT's own IRI, `http://qudt.org/vocab/unit/INDIV`. They used the `https` form, which opens the same page but is a different IRI, so a join on it finds nothing. No rule changes: a package that uses the `https` form is still valid. A test keeps the examples and templates on the `http` form.
- The minimal example names its observation unit, `smn:EscapementEstimate`, and passes the strict check of metasalmon and metasalmonpy. Its README links to the quick start in the main README; the old link was dead.
- The mixed-grain example uses `gcdfo:MarkRecaptureAnalysis` and `gcdfo:ExpansionMathematicalOperations` for its two method codes, with `term_type` `skos_concept`. The old codes were placeholders, which broke the rule that the example teaches.
- The review file of the mixed-grain example uses the columns `iri` and `decision` and the value `accepted`, which metasalmon and metasalmonpy read. They could not read the old columns.
- The minimal example no longer gives `NATURAL_SPAWNERS_TOTAL` the constraint `smn:NaturalOrigin`, and describes the count as NuSEDS does. "Natural" there says where the fish spawn, not their origin (hub item B-532).
- The minimal example says which year `ANALYSIS_YR` gives. Its text was "Brood/run year of escapement estimate" with no term; it is now "Analysis year", "The year the estimate is for", with the term `smn:returnYear`, as in metasalmon's Fraser coho package. A test keeps the year column of the example on that term.
- The minimal example and the conformance set name `smn:SalmonGroup` as the entity of a spawner count. They named `gcdfo:ConservationUnit` and `smn:Stock`, so a question for counts of salmon groups found neither. Which unit or stock a row is about stays in its own column. A test keeps both on that term.
- The table of the minimal example no longer names a method. It named an aerial survey count, but its two rows say "Bank Walk" and "Dead Pitch", and a table-level method must apply to every row. The README says where the method is. The dataset description says that the sample has two invented rows in the format of a NuSEDS export; it said thirty records from one. The start year is 2023, the year of the first row.
- The README of the mixed-grain example says why `observation_unit_iri` is blank and that the strict check refuses a blank. Tests check the new values, the review file and the links of the examples.

## [sdp-0.3.3] - 2026-11-24

### Changed
- The methods prose in the human-readable specification, template and
  mixed-grain example now states the ruled vocabulary-graph check: a method
  IRI may reach a resource typed `sosa:Procedure` through zero or more
  `skos:broader` steps, including direct typing at zero steps (hub item B-167).
  The table-schema field description and generated reference follow the same
  wording. Rule IDs and the machine-readable rule conditions are unchanged.

### Fixed
- Replace the minimal example's two unresolvable placeholder IRIs with released
  `gcdfo:SpawnerAbundance` (`term_type: owl_class`) and `smn:NaturalOrigin`.
  Keep `property_iri: smn:Abundance` unchanged. Tests pin the example values and
  check that each term is declared in its returned Turtle, rather than treating
  an HTTP 200 response for an arbitrary fragment as evidence of a real term
  (MetaSalmon hub item B-99).

## [sdp-0.3.2] - 2026-09-26

### Changed
- **The dataset license is recommended, not required** (Brett, 2026-09-26:
  most datasets assign none). A package whose `metadata/dataset.csv` `license`
  is blank is now valid, and its `datapackage.json` carries no `licenses`.
  Before this change only `CC-BY-4.0` and `Open Government Licence - Canada`
  passed. Now any stated license passes, whether an SPDX-style identifier, a
  license name or a URL, as long as `licenses` carries the same text as an
  entry's `name`, `title` or `path`; those two keep their canonical entry.
  Text a metadata tool leaves for a person to replace (`MISSING METADATA:`,
  `MISSING DESCRIPTION:`, `REVIEW REQUIRED:`, `REVIEW:`) is refused in the
  field, so it cannot pass as a license now that any text can. In
  `dataset.schema.json`, `license` drops `constraints.required` and takes
  `sdp:requirement: recommended`, and `docs/field-reference.md` is
  regenerated. No package that was valid before becomes invalid.
- **The files now say `sdp-0.3.2`.** `schema/sdp.rules.yaml`'s `version`,
  the v0.3 profile's `sdp:version`, `SPECIFICATION.md`,
  `docs/field-reference.md`, the `spec_version` example in
  `dataset.schema.json`, and both examples' `spec_version` and `specVersion`
  read `sdp-0.3.2`. metasalmon fills a blank `spec_version` from the rules'
  `version`, so a package it writes that uses this release's ISO instant now
  declares the version that admits it. The entries below were first filed as
  `sdp-0.3.1`, which was never tagged, and they ship in this release. The
  profile keeps its v0.3 paths and published URLs.
- **A method term may now qualify through a broader term in the vocabulary that
  defines it, instead of having to be labelled a procedure itself.** The two
  rules covering method terms in `schema/sdp.rules.yaml` —
  `methods_are_sosa_procedures` and `row_varying_procedures_use_codes` — used to
  read as requiring the exact term you cite to carry that label directly, which
  would have rejected almost every specific survey-method term the DFO Salmon
  Ontology and the Salmon Domain Ontology actually publish: "aerial survey
  count", "redd count" and "trap count" each sit beneath a general
  enumeration-method term that carries the label, rather than carrying it
  themselves. Both are now accepted, so packages citing those terms are valid,
  which is what was always intended and what both vocabularies already ship. Two
  things did get stricter, and they are the parts worth checking your own package
  against. A code that says **how good a value is** — a Hyatt (1997) estimate
  type, an information- or index-quality rating, a reliability flag — is never a
  method term, because a method says **how a value was produced**; a column of
  those is an ordinary categorical column and is not bound as a procedure. And a
  validator that cannot fetch the vocabulary a term belongs to must now say it
  could not check, where the old wording said nothing and left a silent pass
  available.

  In specification terms (hub backlog #106, ruled by Brett 2026-09-14): a method
  or protocol IRI, and every `codes.csv` `term_iri` on a component bound with
  `sosa:usedProcedure`, is **declared by a shared vocabulary** and **reaches a
  resource carrying `rdf:type sosa:Procedure` by a `skos:broader` path of zero or
  more steps** — so a directly typed IRI passes as the zero-length case, and a
  SKOS narrower concept qualifies on an ancestor's typing. This is the shape
  smn's own `ontology/shapes/method-shapes.ttl` already uses
  (`sh:zeroOrMorePath skos:broader`) and the shape gcdfo's method concepts
  already have, so the spec and the shipped modelling now agree by construction
  rather than by coincidence. **The phrase "resolves to" is dropped**, because it
  read as a per-IRI HTTP dereference and neither vocabulary is served for one.
  **An asserted `skos:broader`, `skos:broadMatch` or any other sub-property of
  `skos:semanticRelation` whose other side is an `owl:Class` is refused by
  name.** Both rules now specify the three outcomes a check reports —
  **absent**, **unreachable**, **unresolved** — each with its own message, with
  **unresolved skipped rather than passed**: it is not an executing check for the
  rule id and it escalates to an error under `require_iris = TRUE`. No rule `id`
  changed, and nothing executes either rule yet — that is hub backlog #48, which
  builds its dispatch on this text. The reasoning behind all of it, the refused
  edge in full, and the retirement condition of the `unresolved` outcome are in
  the new `docs/adr/0002-sosa-procedure-reachability.md`; the rules file carries
  a two-line pointer to it rather than the argument.
- Descriptor `schema.fields` entries may carry the column dictionary's
  semantic annotation keys — `unit_iri`, `term_iri`, `term_type`,
  `property_iri`, `entity_iri`, `constraint_iri`,
  `statistical_modifier_iri` — beside the core `name`/`title`/`description`/
  `type`/`constraints` projection, named as the dictionary column with the
  dictionary value unchanged (hub backlog #90, ruled 2026-08-24: permit the
  keys). Both metasalmon and metasalmonpy project them, and
  `scripts/validate_package.py` compared the whole entry with `!=`, so every
  semantically annotated package failed strict publication validation while
  the only fixture under test carried no IRIs. The permitted keys are now
  derived from `column_dictionary.schema.json` — every dictionary column the
  core projection does not already express — rather than from a hand-written
  list, so a column added to the dictionary is permitted without editing the
  script. An unknown key is still rejected, a carried value must equal the
  CSV cell, and the core keys keep their exact comparison; the per-entry
  errors now name the key that differs. `SPECIFICATION.md` states the rule
  under "Data resource field entries". A core key the projection omits must
  be absent, not `null`: `"constraints": null` on a non-required column is
  rejected, as the whole-entry comparison rejected it (Table Schema
  `constraints` must be an object).

- `dataset.csv` `temporal_start` and `temporal_end` now also accept an ISO
  8601 instant in UTC, `YYYY-MM-DDTHH:MM:SSZ` (`T` separator, `Z` zone
  marker, four-digit year, no fractional second), alongside the existing
  year and date forms. Until now the profile admitted no instant at all, so a
  package carrying a typed datetime in its temporal coverage was invalid
  against its own profile even after both implementations were made to spell
  it the same way. Brett ruled 2026-09-16 on hub question Q-51: *"Regarding
  question 51, I rule that we go with A"* -- widen the pattern rather than
  refuse the instant at the writer. The schema pattern, both field
  descriptions and examples, the specification prose, the generated field
  reference, and the reference validator's calendar check
  (`validate_temporal_value`) all move together; the validator's second
  layer had to move because a widened pattern alone would still have
  rejected the instant one check later. An unpadded pre-1000 year
  (`999-06-05T13:45:30Z`, the readr residual, hub item B-161) is still
  rejected on purpose.

### Fixed
- The four `ObservationStructureValidationTests` that still asserted the
  pre-0.3.0 method registry (`metadata/methods.csv`, dictionary `method_iri`)
  now assert the sdp-0.3.0 shape: enumerated procedure codes need absolute
  shared-vocabulary term IRIs, the static method reference is
  `tables.csv method_iri`, the dictionary rejects a `method_iri` column, and
  the descriptor must list the structure pair when present. The suite is
  green again (23/23); the validator itself was already correct.
- The generated template README no longer instructs deleting a
  `metadata/methods.csv` the template does not contain, and
  `generate_artifacts.py` now fails (`--write` and `--check`) when the README
  source names a `metadata/*.csv` absent from the generated template — the
  previous check copied the README verbatim and could not see stale prose.
- Dead documentation references removed or repointed: `docs/quickstart.md`
  (README, SPECIFICATION, entrypoints → README "Quick Start"),
  `docs/implementation-guide.md` (SPECIFICATION, entrypoints → `AGENTS.md`),
  `docs/edh-hnap-mapping.md` (README, SPECIFICATION → removed),
  `docs/sdp-profile-schema-guide.md` (SPECIFICATION → removed), and
  `schema/frictionless/metadata/methods.schema.json` (entrypoints → the
  sdp-0.3.0 method placement in `tables.schema.json`/`codes.schema.json`).
  Stale v0.2 profile pointers in README and entrypoints now point at the
  current v0.3 profile, with v0.2 marked as a frozen published contract.
- Both shipped examples now declare `spec_version`/`specVersion` `sdp-0.3.0`
  (they declared `sdp-0.2.0` at the sdp-0.3.0 tag and nothing noticed,
  because no tool reads the field); the dataset schema's `spec_version`
  example string moved with them.

### Added
- `docs/adr/0002-sosa-procedure-reachability.md` — the reasoning behind the two
  SOSA Procedure rules: why the condition is reachability rather than direct
  typing, why an asserted `skos:broader`/`skos:broadMatch` edge to an `owl:Class`
  is refused, why estimate-type and data-quality vocabularies are never method
  vocabularies, and what retires the `unresolved` outcome. Non-normative;
  `schema/sdp.rules.yaml` remains the normative statement of both rules and now
  points here instead of carrying the argument in adjacent comments.
- Minimal GitHub Actions CI (`.github/workflows/ci.yml`): the unit tests and
  `generate_artifacts.py --check` run on every push to `main` and every pull
  request.
- A release workflow (`.github/workflows/release.yml`), run by hand with a
  version and the full SHA of the commit that made it current. It pushes an
  annotated `sdp-X.Y.Z` tag on that commit and publishes a GitHub Release
  whose body is the version's section of this file as that commit has it. It
  refuses, rather than warns, on a commit off `main`'s first-parent line, a
  changelog that does not introduce exactly one dated `## [sdp-X.Y.Z]` heading
  or still has entries under `[Unreleased]`, a profile other than the
  version's `vX.Y` profile, an existing release, and an existing tag that is
  lightweight or on another commit.

## [sdp-0.3.0] - 2026-08-14

### Changed (breaking)
- **Methods leave the column dictionary**: `column_dictionary.method_iri` is
  removed. A method describes how an observation was made, not what was
  observed; it is recorded at the coarsest level where it is still true —
  `tables.csv` `protocol_iri`/`protocol_citation` (primary; in-package
  protocols cite the package `README.md`), `tables.csv` `method_iri` (single
  method, no protocol document), or a data column bound with
  `sosa:usedProcedure` (row-varying). Migration guidance is in
  SPECIFICATION.md ("Migration from sdp-0.2.0").
- **The `metadata/methods.csv` registry is removed** (it was added in the
  observation-structures work and never released with a dated entry): methods
  are shared concepts with resolvable IRIs — labels and definitions belong to
  the vocabulary, version and citation to the protocol. `codes.csv` term IRIs
  for row-varying procedures resolve directly to shared-vocabulary
  `sosa:Procedure` concepts.

### Added
- `column_dictionary.statistical_modifier_iri`: the fifth I-ADOPT component
  column (`iop:StatisticalModifier`) stating what a reported value represents
  across the observations it summarizes; recommended vocabulary
  `smn:StatisticalModifierScheme` (smn 0.0.3).
- `tables.csv` `protocol_iri`, `protocol_citation`, `method_iri`;
  `dataset.csv` `protocol_iri`, `protocol_citation` (convenience).
- Rules: `methods_are_sosa_procedures` rewritten to the three placements;
  new `statistical_modifier_is_variable_identity`.

### Fixed
- The sdp-0.2.0 body of work (Frictionless-first schemas, v0.2 profile,
  `sdp.rules.yaml`, canonical layout) had no dated changelog entry; recorded
  here retroactively as released 2026-08-11 with the metasalmon 0.2.0
  re-vendor.

### Added

- Optional `metadata/methods.csv` registry for SOSA Procedure resources, with fixed procedures associated through the compatibility `column_dictionary.method_iri` field and row-varying procedures associated through `sosa:usedProcedure` observation attributes.
- Optional paired `metadata/structure/observation_structures.csv` and `observation_components.csv` resources for measure-specific dimension bindings and mixed-grain validation.
- Optional extended `reproducibility/` sidecar layout containing `reviewed_semantic_selections.csv`, `workflow/`, `provenance/`, and `source/`.
- Mixed-grain example, strict validation checks, Data Cube alignment guide, corrected I-ADOPT/SOSA guide, and architecture decision record.
- Dataset-level metadata fields to support EDH/GeoNetwork export when not derivable from data: `contact_org`, `contact_position`, `update_frequency`, `topic_categories`, `keywords`, and `security_classification`.
- Non-normative exporter guide `docs/edh-hnap-mapping.md` with an SDP `dataset.csv` → HNAP XML mapping table, including compact value-mapping dictionaries for `update_frequency` and `security_classification`.
- New `docs/quickstart.md` exporter-first quickstart clarifying SDP as an export-time metadata contract (no source database schema changes required).
- Authoritative Frictionless Table Schema files under `schema/frictionless/metadata/`.
- SDP Frictionless package profile at `profiles/salmon-data-package/v0.2/profile.json`.
- Custom SDP validation rules at `schema/sdp.rules.yaml` for cross-table/domain rules that Table Schema cannot express.
- Generated blank package template at `templates/salmon-data-package-template/` and `templates/salmon-data-package-template.zip`.
- Generated field reference at `docs/field-reference.md`.

### Changed

- Moved canonical SDP profile, rules, and metadata-schema URLs to the active
  `salmon-data-mobilization.github.io/smn-data-pkg` GitHub Pages site. The
  previously documented `dfo-pacific-science.github.io` URLs did not resolve.
- Observation-structure validation now requires complete measurement coverage and at least one dimension per structure when the optional extension is present, resolves its static and enumerated procedure references to the required method registry while retaining extension-free legacy packages, and compares grain/invariance using dictionary-typed values.
- Corrected example organism-count units to QUDT `INDIV` and use the shared Salmon Domain Ontology `Abundance` characteristic instead of nonexistent QUDT terms.
- Canonical SDP package layout is now explicitly documented as `metadata/*.csv` + `data/*.csv`; complete/published packages require generated root `datapackage.json` declaring the SDP Frictionless profile.
- Updated `SPECIFICATION.md`, `docs/quickstart.md`, and `examples/minimal-example/` to align with the same canonical folder layout used by `metasalmon`.
- Harmonized `dataset.csv` field semantics to reduce overlap: clarified distinction among `creator`, `contact_name`, `contact_org`, `contact_position`, `topic_categories`, and `keywords`.
- Replaced hand-maintained `schemas/*.csv` schema summaries and the custom YAML field registry with Frictionless-first schema artifacts.

## [0.1.1] - 2026-2026-01-14

### Added

- SDP semantic columns (`property_iri`, `entity_iri`, `constraint_iri`, and the separate SOSA-aligned `method_iri`) in `column_dictionary.csv` (the compound variable remains in `term_iri`, and units stay in `unit_iri`). This historical entry is clarified because Method is not an I-ADOPT component.
- Documentation for measurement-required I-ADOPT components in `SPECIFICATION.md` and updated minimal example showing required measurement fields.
- ExecPlan for I-ADOPT adoption across SDP, ontology docs, and metasalmon tooling.
- Initial project structure
- Schema definitions in `schemas/` directory
- Specification document (SPECIFICATION.md)
- Minimal example package

### Changed

- Condensed `SPECIFICATION.md` to normative rules and added `docs/quickstart.md` and `docs/implementation-guide.md` for guidance.

## [0.1.0] - 2025-12-21

### Added

- Initial specification draft
- Core metadata schemas: `dataset.csv`, `tables.csv`, `column_dictionary.csv`, `codes.csv`
- Support for ontology linking via IRIs
- Support for SKOS concept schemes
- Column role classification system
- Frictionless Data Package compatibility and integration
- Comprehensive validation framework (structural, semantic, domain-specific)
- IRI field harmonization with "Recommended" category
- Clarified distinction between `observation_unit_iri` (table-level unit-of-observation) and `term_iri` (column-level variable), and aligned naming with SSN/OMS/OBOE mapping
