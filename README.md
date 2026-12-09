# Ink the Acres

*A provenance-first natural-history archive — Reality Ecosystem.*

[![DOI](https://img.shields.io/badge/DOI-10.5281%2Fzenodo.24722017-blue)](https://doi.org/10.5281/zenodo.24722017)

## Canonical Links & Provenance

- **Project Repository:** [RealityEcosystem/Ink-the-Acres](https://github.com/RealityEcosystem/Ink-the-Acres)
- **Open-Science Archive (DOI):** [https://doi.org/10.5281/zenodo.25025232](https://doi.org/10.5281/zenodo.25025232)
- **Master DOI (all releases):** [`10.5281/zenodo.24722016`](https://doi.org/10.5281/zenodo.24722016)
- **Hugging Face Organization:** [RealityEcosystem](https://huggingface.co/RealityEcosystem)
- **Principal Architect (ORCID):** [`0009-0006-1210-3412`](https://orcid.org/0009-0006-1210-3412)
- **Wikidata Authority Crosswalk:** [`User:CrosswalkArchivist`](https://www.wikidata.org/wiki/User:CrosswalkArchivist)

Ink the Acres is a curated digital archive of historical botanical and
zoological illustration, built around a simple promise: **find something
exceptional, understand exactly what it is, and use it without
unpleasant surprises.**

The archive treats every plate as a chain of evidence — source
publication, taxonomy, artist attribution, and media provenance — rather
than a pretty picture with a guess attached.

## First release: v1.0.0-ORC — The Disappearing Orchards

**Zenodo DOI:** [10.5281/zenodo.24722017](https://doi.org/10.5281/zenodo.24722017)

The first public cohort is the five women illustrators of the USDA
Pomological Watercolor Collection (USDA National Agricultural Library,
Collection 0018) — artists whose names were historically erased,
misindexed, or subsumed under institutional USDA authorship:

| Code | Artist | Years | Wikidata |
| --- | --- | --- | --- |
| PAS | Deborah Griscom Passmore | 1840–1911 | [Q17421698](https://www.wikidata.org/wiki/Q17421698) |
| NEW | Amanda Almira Newton | ca. 1860–1943 | [Q19666777](https://www.wikidata.org/wiki/Q19666777) |
| ARN | Mary Daisy Arnold | ca. 1873–1955 | [Q21078944](https://www.wikidata.org/wiki/Q21078944) |
| HEI | Bertha Heiges | 1866–1956 | [Q58205453](https://www.wikidata.org/wiki/Q58205453) |
| SCH | Ellen Isham Schutt | 1873–1955 | [Q20739172](https://www.wikidata.org/wiki/Q20739172) |

### What's in the release

- **5,108 occurrence records** — master artwork assets, each carrying
  normalized *and* verbatim historical scientific names (e.g.,
  *Citrus paradisi* preserved alongside normalized *Citrus aurantium*),
  cultivar common names, publication year, and collection provenance.
- **20,432 multimedia records** — registered image variants (LIN/CUT/
  HAL/PLT/COL/FLD) with SHA-256 digests.
- **70,407 resource relationships** — ecosystem and phenological links
  (including ORB blossom → ORC fruit `BLOOM_TO_FRUIT` edges).
- **5 museum-standard artist biographies** — reconciled dossiers
  merging linked-open-data authority records with historical restitution
  essays.
- **Darwin Core Archive** — `occurrences.tsv`, `multimedia.tsv`,
  `resourcerelationships.tsv`, `taxa.tsv`, `meta.xml`, `eml.xml`,
  consumable by GBIF and standard biodiversity tooling.

## Repository layout

```text
releases/v1.0.0-ORC/   the complete release bundle (DwC-A + tributes + roster)
CITATION.cff           citation metadata (DOI-stamped)
codemeta.json          CodeMeta JSON-LD metadata
LICENSE                CC-BY-4.0 for metadata/derivatives; source plates are public domain
scripts/               reproducible export + harvest methodology
```

## Methodology

`scripts/export_darwin_core_archive.py` produces the Darwin Core Archive
from the archive's SQLite catalog; `--artist-codes` scopes exports to a
release cohort. `scripts/sparql_harvest.py` performs deduplicated
person-level Wikidata SPARQL harvests with a post-harvest
`COUNT(DISTINCT qid) == COUNT(*)` assertion.

## Attribution & license

Catalog records, metadata, taxonomic reconciliation, and derivative
works are licensed **CC-BY-4.0** — please cite the DOI above. The
underlying 19th–early-20th-century USDA plates are **public domain**;
Ink the Acres claims no new copyright in the source artworks. Please see
`LICENSE`.

## Provenance disclaimer

All data in this repository derives from public-domain publications
(USDA/NAL Pomological Watercolor Collection and partner institutions),
linked open data (Wikidata, Getty ULAN, VIAF, GBIF, IPNI), and the
archivist's own cataloging. Artist attributions follow a reviewed
`artist_authority` table; joint and uncertain historical credits are
preserved rather than resolved by guesswork. Unknown fields are omitted
from public payloads rather than emitted as placeholders. Corrections
and additional cohorts (v1.1.0-ORC is planned) will be released as new
versioned DOIs.
