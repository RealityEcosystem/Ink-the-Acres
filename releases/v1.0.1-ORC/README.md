# Ink the Acres — v1.0.0-ORC: The Disappearing Orchards

**Release:** v1.0.1-ORC (patch) · **Date:** 2026-12-09 · **License:** CC-BY-4.0
**Master DOI (all Ink the Acres releases):** `10.5281/zenodo.24722016`

**DOI:** `10.5281/zenodo.25025232` (version DOI) · concept `10.5281/zenodo.24722017`

The first public cohort of the Ink the Acres archive: the five women
illustrators of the USDA Pomological Watercolor Collection (NAL),
exported as a standards-compliant Darwin Core Archive.

## Contents

| Path | Contents |
| --- | --- |
| `dwca/` | Darwin Core Archive (`dwca_PAS-NEW-ARN-HEI-SCH.zip` + unpacked `occurrences.tsv`, `multimedia.tsv`, `resourcerelationships.tsv`, `taxa.tsv`, `meta.xml`, `eml.xml`) |
| `artists_v1.0.0_orc.csv` | Cohort roster: codes, names, verified Wikidata QIDs, lifespans, authority IDs |
| `tributes/` | Five reconciled museum-standard biographies (historical restitution essays merged into linked-open-data dossiers) |
| `SHA256SUMS.txt` | Checksums for every file in this bundle |

## Erratum — v1.0.1-ORC (2026-12-09)

The four ULAN identifiers previously shown in the tribute frontmatter
(`500096238`, `500524457`, `500524458`, `500524459`) were unverified
DB-only values; live Wikidata SPARQL confirms none of the five creators
have a P245 Getty ULAN ID. All ULAN fields are now `null` pending Getty
verification. No DwC-A records were affected — ULANs were never emitted
in `occurrences.tsv`.

## Scope

- **5,108 occurrence records** (master assets) by PAS, NEW, ARN, HEI, SCH —
  `ORC-PAS-*` through `ORC-SCH-*`, plus the 40 historical `ORB-*`
  blossom-series identifiers preserved verbatim.
- **20,432 multimedia records** — registered LIN/CUT/HAL/PLT/COL/FLD
  variants with SHA-256 digests.
- **70,407 resource relationships** — ecosystem/phenological links
  touching cohort assets.
- `taxa.tsv` is intentionally header-only: ORC masters carry no
  figure-level taxa rows yet.

`scientificName` carries the normalized modern binomial;
`verbatimScientificName` preserves the historical POM caption verbatim
(e.g., *Citrus paradisi* / *Citrus sinensis* alongside normalized
*Citrus aurantium*). `collectionCode` is always `ORC` — ORB is a blossom
sub-series identifier, not a kingdom.

## Deferred to v1.1.0-ORC

Additional USDA/ORC illustrators **POM** (Elsie Lower Pomeroy), **THO**
(Harriet L. Thompson), **COW** (Roberta Cowing), and USDA Bureau of
Plant Industry pathologist **Clara H. Hasse** (steward, awaiting ingest)
are scheduled for the next cohort. Augusta Innes Withers (WIT) remains
out of scope pending a director decision.

## Provenance disclaimer

All plates are 19th–early-20th-century publications held by the USDA
National Agricultural Library Pomological Watercolor Collection and
partner institutions; underlying artwork is public domain. Ink the
Acres claims **no new copyright** in the source plates — the archive's
value-add is provenance, attribution restoration, taxonomy linkage, and
derivative cataloging. Artist attributions follow `artist_authority`
with joint/uncertain credits preserved; unknown fields are omitted from
DwC payloads rather than emitted as placeholders. Citations should use
the DOI above once reserved.
