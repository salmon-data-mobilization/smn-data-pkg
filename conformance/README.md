# SDP conformance set

Three validators check a Salmon Data Package: `scripts/validate_package.py` here, metasalmon in R and metasalmonpy in Python. This folder holds the packages that all three run, so that a rule means the same thing in each.

There is one package that meets every rule, and at least one broken package for each rule in `schema/sdp.rules.yaml`. Where a rule states more than one thing, there can be a broken package for each. A broken package is the good one with one small change, and it breaks that rule and no other. A few need a second edit, and `change` says why. All the data is invented.

| File | What it is | Edited by hand |
|---|---|---|
| `good/` | The package that meets every rule | The CSV files, yes. `datapackage.json`, no |
| `cases.yaml` | The broken packages, each as an edit of the good one | Yes |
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

`good.files` has the text of each file of the good package, as a list of lines. A case has these fields:

- `id`: the rule's id. Another case for the same rule adds two underscores and what is different about it.
- `rule`: the only rule the package breaks.
- `verdict`: always `refuse`.
- `needs_network`: `true` if a validator can decide the case only by reading a published vocabulary.
- `change`: what was changed, in words.
- `changed_files`: the files that differ from the good package. `null` means that the file is deleted.

To make a broken package, write the files of the good package and then apply `changed_files`. End each line with a newline.

`datapackage.json` is derived again after each change to a CSV file. Without that, every broken CSV file would also break `datapackage_consistent_with_csv_metadata`.

## What a validator must do

It must accept the good package, and refuse each broken package under the rule in `rule` and no other. Use the strict mode if there is one (`require_iris` in metasalmon and metasalmonpy), because the default mode only warns about some of these rules.

The good package names two methods, so a validator that reads the vocabularies needs a network, or a copy of the terms, for every package here and not only where `needs_network` is `true`. The terms are `gcdfo:MarkRecaptureFieldProgram`, `gcdfo:VisualGroundCount`, `gcdfo:Type1` and `smn:EnumerationMethod`.

A validator that does not refuse a case yet lists it as a known gap, with what would retire the entry. The test must fail when a listed case starts to be refused.

## What is not in the set

- **A term that its vocabulary does not declare.** metasalmon refuses an invented term by a list that it ships (hub item B-461), and metasalmonpy gets the same list with B-462. Add the case when B-462 has merged.
- **Data columns in another order than `metadata/column_dictionary.csv`.** `scripts/validate_package.py` refuses that, and metasalmon and metasalmonpy accept it. The rule says that the rows must match the headers, and does not say whether the order counts. Add the case when the specification does.
- **A package with no `datapackage.json`.** The specification requires the file for a published package, but no rule id says so. `scripts/validate_package.py` refuses the package. metasalmon and metasalmonpy accept it, also in strict mode.
- **A `specVersion` in `datapackage.json` that differs from `spec_version` in `metadata/dataset.csv`.** None of the three validators refuses it.
