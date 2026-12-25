# Entrypoints (What Is Actually Used?)

Purpose: keep one short, reliable map of what starts the system, what is wired in, and where to edit things.

## Build

- Build command(s): `python3 scripts/generate_artifacts.py --write`
- Vocabulary file of the validator: `python3 scripts/build_vocabulary_terms.py` (needs a network and `requirements-test.txt`; to move to newer ontologies, first change `SOURCES` in the script)

## Test

- Install test dependencies: `python3 -m pip install -r requirements-test.txt`
- Test command(s): `python3 -m pytest tests/` and `python3 scripts/generate_artifacts.py --check`
- Example vocabulary check: `python3 -m pytest tests/test_example_iri_resolution.py`
  checks the two repaired example IRIs against Turtle term declarations. The
  live check skips when its independent connectivity probe cannot reach the
  vocabulary service; the example values and fragment/type checks also run offline.
- Fastest smoke test: `python3 scripts/validate_package.py examples/minimal-example`

## Canonical Implementations (Per Feature)

- SDP validity rules (normative, meaning rules that define validity) → `SPECIFICATION.md`
- Authoritative metadata schemas → `schema/frictionless/metadata/*.schema.json`
- SDP Frictionless profile → `profiles/salmon-data-package/v0.3/profile.json` (prior version directories such as `v0.2/` are frozen published contracts, never edited)
- Custom cross-table/domain rules → `schema/sdp.rules.yaml`
- Generated blank template → `templates/salmon-data-package-template/` + `templates/salmon-data-package-template.zip`
- Generated field reference → `docs/field-reference.md`
- Column metadata schema + measurement requirements → `SPECIFICATION.md` + `schema/frictionless/metadata/column_dictionary.schema.json` + `schema/sdp.rules.yaml`
- Categorical codes meaning (canonical labels/IRIs live in codes.csv) → `SPECIFICATION.md` + `schema/frictionless/metadata/codes.schema.json` + `schema/sdp.rules.yaml`
- SOSA procedure references (sdp-0.3.0 removed the `metadata/methods.csv` registry) → `SPECIFICATION.md` + `schema/frictionless/metadata/tables.schema.json` (`method_iri`) + `schema/frictionless/metadata/codes.schema.json` (`term_iri` for row-varying procedures) + `docs/i-adopt-integration-guide.md`
- Why a method term qualifies by *reaching* `sosa:Procedure` rather than by being typed one, and what retires the `unresolved` outcome → `docs/adr/0002-sosa-procedure-reachability.md` (the rules themselves stay in `schema/sdp.rules.yaml`)
- Which `smn` and `gcdfo` terms are methods or statistical modifiers, as `scripts/validate_package.py` reads it → `vocabulary/method-and-modifier-terms.json`, made by `scripts/build_vocabulary_terms.py` from the commits that it names
- Which `smn` and `gcdfo` terms exist, and which are retired → `vocabulary/shared-vocabulary-terms.csv` and `.json`, which are metasalmon's files byte for byte, read by `scripts/shared_vocabulary_terms.py`
- Pending I-ADOPT relation-format decision (non-normative; B-154, dependent on B-114) → `docs/i-adopt-relation-options.md`
- Mixed-grain measure/dimension bindings → `schema/frictionless/metadata/observation_*.schema.json` + `schema/sdp.rules.yaml` + `docs/observation-structure-guide.md`
- Reproducibility sidecar layout → `SPECIFICATION.md` + `examples/mixed-grain-example/reproducibility/`
- Human quickstart guide → `README.md` ("Quick Start" section; no separate quickstart document exists under docs/)
- Tooling and LLM (text-generating AI system) guidance → `AGENTS.md`
- Worked core example package → `examples/minimal-example/`
- Worked extended example package → `examples/mixed-grain-example/`
