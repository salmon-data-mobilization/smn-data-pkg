# SDP conformance set

Three validators check a Salmon Data Package: `scripts/validate_package.py` here, metasalmon in R and metasalmonpy in Python. This folder holds the packages that all three run, so that a difference between them on one of these packages is either fixed or written down.

There are two packages that meet every rule, and at least one broken package for each rule in `schema/sdp.rules.yaml`. The first good package has the license `CC-BY-4.0`. The second is the first with the license Open Government Licence - Canada, which `datapackage.json` names `OGL-Canada-2.0`. Where a rule states more than one thing, there can be a broken package for each. A broken package is the first good one with one small change, and it breaks that rule and no other. A few need a second edit, and `change` says why. All the data is invented.

| File | What it is | Edited by hand |
|---|---|---|
| `good/` | The first package that meets every rule | The CSV files, yes. `datapackage.json`, no |
| `cases.yaml` | The other packages, each as an edit of `good/`. An id that starts with `good__` is a package that meets every rule, and the others are broken | Yes |
| `sdp-conformance.json` | Every package and its expected verdict, in one file that other repositories copy | No |
| `known-gaps.json` | The broken packages that this repository's validator does not refuse yet | Yes |

## Commands

```sh
python scripts/build_conformance.py                        # rebuild the generated files
python scripts/build_conformance.py --check                # fail if they are stale
python scripts/build_conformance.py --write-packages DIR   # write each package to its own folder
python scripts/run_conformance.py                          # run this repository's validator on the set
```

CI runs the second and the fourth. A rule added to `schema/sdp.rules.yaml` fails the build until `cases.yaml` has a package that breaks it.

## How to read `sdp-conformance.json`

`good.files` has the text of each file of the first good package, as a list of lines. `cases` has the broken packages. A case has these fields:

- `id`: the rule's id. Another case for the same rule adds two underscores and what is different about it.
- `rule`: the only rule the package breaks.
- `verdict`: always `refuse`.
- `needs_network`: `true` if a validator can decide the case only by reading a published vocabulary, or a copy of its terms.
- `change`: what was changed, in words.
- `changed_files`: the files that differ from the first good package. `null` means that the file is deleted.

`other_good` has the other good packages. Each has the fields of a case but no `rule`, and its `verdict` is `accept`.

To make a package of `cases` or `other_good`, write the files of `good` and then apply `changed_files`. End each line with a newline.

`datapackage.json` is derived again after each change to a CSV file. Without that, every broken CSV file would also break `datapackage_consistent_with_csv_metadata`.

## What a validator must do

It must accept `good` and each package of `other_good`, and refuse each broken package under the rule in `rule` and no other. Use the strict mode if there is one (`require_iris` in metasalmon and metasalmonpy), because the default mode only warns about some of these rules.

Each good package names two methods, so a validator that reads the vocabularies needs a network, or a copy of the terms, for every package here and not only where `needs_network` is `true`. A copy must hold every `smn` and `gcdfo` term that the packages name, and `gcdfo:EnumerationMethod`, which none of them names. The two methods are not typed `sosa:Procedure` themselves: they reach it through `skos:broader gcdfo:EnumerationMethod`. `scripts/validate_package.py` needs no network, because it reads `vocabulary/method-and-modifier-terms.json`. That file gives the result for each term that `smn` and `gcdfo` declared at two named commits: a method, a statistical modifier, an estimate type or another term.

A validator that does not refuse a case yet lists it as a known gap, with what would retire the entry. The test must fail when a listed case starts to be refused.

## Where the validators disagree today

All three accept both good packages. These broken packages of the set pass in at least one of them, and each is a known gap there. The lists that the tests read are `known-gaps.json` here, which is empty now, `conformance_known_gaps` in `tests/testthat/test-sdp-conformance.R` of metasalmon and `KNOWN_GAPS` in `tests/test_sdp_conformance.py` of metasalmonpy.

| Case | `scripts/validate_package.py` | metasalmon and metasalmonpy, strict mode |
|---|---|---|
| `datapackage_consistent_with_csv_metadata__unit_label` | refuses | accept |
| `datapackage_consistent_with_csv_metadata__unknown_field_key` | refuses | accept |

## What is not in the set

These are the differences found so far. There can be more.

Under a rule that is declared:

- **Other values in `datapackage.json`.** `scripts/validate_package.py` also accepts, and metasalmon and metasalmonpy also refuse, a data resource with another `name` or `description` than `metadata/tables.csv`, a resource for a data file that `metadata/tables.csv` does not declare, and a contact without the `contact_org` of `metadata/dataset.csv`. The other way round, metasalmon and metasalmonpy accept another `column_role`, an extra key in `constraints`, and an entry in `schema.fields` that is not an object. The cases `datapackage_consistent_with_csv_metadata__unit_label` and `datapackage_consistent_with_csv_metadata__unknown_field_key` stand for the second group. No case stands for the first.
- **A method from another vocabulary than `smn` and `gcdfo`.** All three say that the term was not checked. `scripts/validate_package.py` then accepts the package. metasalmon and metasalmonpy accept it in the default mode and refuse it in the strict mode, as `methods_are_sosa_procedures` says of a strict mode. The codes of a method column are the same. All three accept a protocol or a statistical modifier from another vocabulary. `scripts/validate_package.py` also takes another spelling of an address, such as `gcdfo:Type1` or `https://w3id.org/gcdfo/salmon/Type1`, for a term of another vocabulary. The strict mode of metasalmon and metasalmonpy refuses such a spelling in every field.
- **A term that is newer than the file.** `scripts/validate_package.py` reads the vocabularies as they were at two commits, and metasalmon and metasalmonpy read them as they are published on the day. So a new method is absent here until someone changes the commit and the SHA-256 in `SOURCES` of `scripts/build_vocabulary_terms.py` and runs the script.
- **A `component_order` of `4.0`.** `scripts/validate_package.py` and metasalmon refuse it, metasalmon without a rule id. metasalmonpy accepts it.
- **A `sosa:usedProcedure` component that is not an attribute.** All three refuse it under `observation_components_reference_columns`. `row_varying_procedures_use_codes` states it too, so no package can break only one of the two rules.

Differences that no rule settles, and one that no validator reports:

- **Data columns in another order than `metadata/column_dictionary.csv`.** `scripts/validate_package.py` refuses that, and metasalmon and metasalmonpy accept it. The rule says that the rows must match the headers, and does not say whether the order counts. Add the case when the specification does.
- **A package with no `datapackage.json`.** The specification requires the file for a published package, but no rule id says so. `scripts/validate_package.py` refuses the package. metasalmon and metasalmonpy accept it, also in strict mode.
- **A `specVersion` in `datapackage.json` that differs from `spec_version` in `metadata/dataset.csv`.** None of the three validators refuses it.
- **A term that its vocabulary does not declare**, in a field such as `term_iri`. metasalmon and metasalmonpy refuse it by a list of terms that they ship (hub items B-461 and B-462), and no rule id says so. `scripts/validate_package.py` accepts it. An invented method, method code or statistical modifier is another matter: a rule covers each of them, and all three validators refuse it.
