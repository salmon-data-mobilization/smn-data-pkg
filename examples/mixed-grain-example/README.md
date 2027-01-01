# Mixed-grain observation structure example

This SDP demonstrates two measures stored in one wide table at different logical
grains. `total_spawners` is identified by stock and brood year, while `recruits`
is identified by stock, brood year, return year, and age. The repeated
`total_spawners` value must therefore be invariant within its declared dimension
tuple.

The example also shows both procedure patterns (sdp-0.3.0):

- The table cites an **in-package protocol** (`tables.csv.protocol_citation`
  names the *Collection protocol* section below), which specifies which method
  produces each measure — so no per-column method metadata is needed.
- `estimate_method` is a row-varying attribute bound with `sosa:usedProcedure`. Each of its codes names an estimate method of the DFO Salmon Ontology. Such an IRI must be declared by a shared vocabulary and must reach a resource typed `sosa:Procedure` through zero or more `skos:broader` steps. Direct typing qualifies at zero steps. These two reach `gcdfo:EstimateMethod` in one step.

Every term in `metadata/column_dictionary.csv` and `metadata/codes.csv` is a published term of the Salmon Domain Ontology (`smn`), the DFO Salmon Ontology (`gcdfo`) or QUDT, and its address opens. The data are invented, and `sdp@example.org` is not a real contact. `dataset_id` is a local identifier. A published package uses its DOI there, where it has one.

`observation_unit_iri` in `metadata/tables.csv` is blank because no shared term exists for a stock-recruit record. The specification recommends this field and does not require it. The strict check of the R and Python packages (`require_iris`) refuses a blank, so this example does not pass that check.

## Collection protocol

Spawner abundance (`total_spawners`) is estimated by spawning-ground survey.
Recruit abundance (`recruits`) is estimated per row by the method named in
`estimate_method`: mark-recapture or expanded count. In a real package this
section (or an external protocol document referenced by `protocol_iri`) is
the authoritative statement of which method produces which measure.

The files under `reproducibility/` are optional sidecars. They preserve review
and workflow context but do not alter SDP observation semantics.

metasalmon and metasalmonpy read the columns `iri` and `decision` of `reproducibility/reviewed_semantic_selections.csv`, and only the rows whose `decision` is `accepted`. Their strict check does so from the first release after 0.6.3. An export to EML needs more columns than this example has.
