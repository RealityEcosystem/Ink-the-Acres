#!/usr/bin/env python3
"""export_darwin_core_archive.py — production DwC-A exporter.

Replaces export_darwin_core_archive_20261019_v3.py. Emits a compliant
Darwin Core Archive at build/dwca_ink_the_acres.zip:

  meta.xml                     TDWG descriptor (core + 3 extensions)
  eml.xml                      dataset-level EML
  occurrences.tsv              Occurrence Core      — master_assets
  multimedia.tsv               Simple Multimedia    — asset_variants
  resourcerelationships.tsv    ResourceRelationship — ecosystem_links
  taxa.tsv                     Taxon extension      — master_asset_figures

Field notes (schema reality):
  basisOfRecord   <- 'MaterialCitation'; dc:type <- 'StillImage'
                   (director ruling D-DWC-1, 2026-10-27)
  dynamicProperties omits 'UNLINKED' / sentinel identifiers
  catalogNumber    <- master_assets.source_record_id when it is a USDA
                   pomology accession (POM + 8 digits, v1.1.0-ORC ruling
                   2026-12-12); empty otherwise. asset_id stays
                   occurrenceID — see docs/DARWIN_CORE_TAXONOMY_MAPPING.md
                   §10 for the accession/creator-code/SKU namespaces.
  recordedByID     <- http://www.wikidata.org/entity/<QID> for verified
                   artist_authority QIDs (UNLINKED/sentinel -> empty);
                   dynamicProperties keeps ULAN/VIAF but no longer
                   duplicates the Wikidata QID.
  eventDate        <- master_assets.year normalized (float '.0' stripped,
                   ranges preserved, unknown -> empty).
  multimedia       identifier <- asset_variants.sku; accessURI <-
                   destination_relative_path (archive-relative file ref).
  resourcerelationships rows anchor coreid on the link's dst (object /
                   specimen-of-record) with relatedResourceID = src;
                   TAXON/HABITAT labels are symmetric.
  --exclude-variant-stages  omits stages (e.g. HAL,COL) from
                   multimedia.tsv for cohort releases.
  --artist-codes   cohort exports are closed-world: resourcerelationships
                   keeps only links whose endpoints both occur in the same
                   occurrences.tsv. ORB blossom accession aliases resolve to
                   canonical artist_authority for recordedBy/LOD fields.
  scientificName  <- master_assets.normalized_binomial
                   (no `canonical_name` column exists)
  taxa.scientificName <- master_asset_figures.normalized_binomial
                   (no `canonical_accepted_name` column exists)
  multimedia.identifier <- asset_variants.sku (the variant id)
  vernacularName  <- common_name unless status is
                   'NOT_SUPPLIED_IN_LITERATURE' (then empty); NULL ->
                   empty (UNREVIEWED)

Usage:
  python export_darwin_core_archive.py --dry-run
  python export_darwin_core_archive.py --output-dir build
"""
import argparse
import csv
import io
import json
import re
import sqlite3
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "master_archive.sqlite"
LOG_DIR = ROOT / "logs"

EXPECTED = {"occurrences": 7944, "multimedia": 31809,
            "relationships": 70450}  # recaptured 2026-12-17 post SWA/MAY

DWC = "http://rs.tdwg.org/dwc/terms/"
DC = "http://purl.org/dc/terms/"
XMP = "http://ns.adobe.com/xap/1.0/"
GBIF_RR = "http://rs.gbif.org/terms/1.0/"

# Director ruling 2026-10-27 (D-DWC-1): a plate is a published citation of
# a taxon -> MaterialCitation (GBIF: MATERIAL_CITATION); the illustration
# surrogate nature lives in dc:type (DCMI Type vocabulary).
BASIS_OF_RECORD = "MaterialCitation"
DC_TYPE = "StillImage"
# Internal sentinels never leave the archive in exported payloads.
SENTINELS = {"UNLINKED", "PRIMARY_NOT_SUPPLIED_IN_LITERATURE"}

# USDA Pomological Watercolor Collection accession format
# (master_assets.source_record_id on ORC rows; see mapping doc §10).
POM_ACCESSION_RE = re.compile(r"POM\d{8}")

# Human-readable bibliographic labels for collection_series slugs.
SERIES_LABELS = {
    "usda_pomology_harvest":
        "USDA National Agricultural Library — Pomological Watercolor "
        "Collection",
}


def cohort_assets(con, artist_codes):
    """Asset-id set for an --artist-codes cohort (None = whole archive)."""
    if not artist_codes:
        return None
    marks = ",".join("?" for _ in artist_codes)
    return {r[0] for r in con.execute(
        f"SELECT asset_id FROM master_assets "
        f"WHERE artist_code IN ({marks})", artist_codes)}


def meta_xml():
    return """<?xml version="1.0" encoding="UTF-8"?>
<archive xmlns="http://rs.tdwg.org/dwc/text/" metadata="eml.xml">
  <core encoding="UTF-8" linesTerminatedBy="\\n" fieldsTerminatedBy="\\t" fieldsEnclosedBy="&quot;" ignoreHeaderLines="1" rowType="http://rs.tdwg.org/dwc/terms/Occurrence">
    <files><location>occurrences.tsv</location></files>
    <id index="0"/>
    <field index="0" term="http://rs.tdwg.org/dwc/terms/occurrenceID"/>
    <field index="1" term="http://rs.tdwg.org/dwc/terms/basisOfRecord"/>
    <field index="2" term="http://purl.org/dc/terms/type"/>
    <field index="3" term="http://rs.tdwg.org/dwc/terms/scientificName"/>
    <field index="4" term="http://rs.tdwg.org/dwc/terms/verbatimScientificName"/>
    <field index="5" term="http://rs.tdwg.org/dwc/terms/vernacularName"/>
    <field index="6" term="http://rs.tdwg.org/dwc/terms/recordedBy"/>
    <field index="7" term="http://rs.tdwg.org/dwc/terms/eventDate"/>
    <field index="8" term="http://rs.tdwg.org/dwc/terms/collectionCode"/>
    <field index="9" term="http://rs.tdwg.org/dwc/terms/bibliographicCitation"/>
    <field index="10" term="http://rs.tdwg.org/dwc/terms/dynamicProperties"/>
    <field index="11" term="http://rs.tdwg.org/dwc/terms/catalogNumber"/>
    <field index="12" term="http://rs.tdwg.org/dwc/terms/recordedByID"/>
  </core>
  <extension encoding="UTF-8" linesTerminatedBy="\\n" fieldsTerminatedBy="\\t" fieldsEnclosedBy="&quot;" ignoreHeaderLines="1" rowType="http://rs.tdwg.org/dwc/terms/Taxon">
    <files><location>taxa.tsv</location></files>
    <coreid index="0"/>
    <field index="1" term="http://rs.tdwg.org/dwc/terms/taxonID"/>
    <field index="2" term="http://rs.tdwg.org/dwc/terms/scientificName"/>
  </extension>
  <extension encoding="UTF-8" linesTerminatedBy="\\n" fieldsTerminatedBy="\\t" fieldsEnclosedBy="&quot;" ignoreHeaderLines="1" rowType="http://rs.gbif.org/terms/1.0/Multimedia">
    <files><location>multimedia.tsv</location></files>
    <coreid index="0"/>
    <field index="1" term="http://purl.org/dc/terms/identifier"/>
    <field index="2" term="http://purl.org/dc/terms/type"/>
    <field index="3" term="http://purl.org/dc/terms/format"/>
    <field index="4" term="http://rs.tdwg.org/dwc/terms/hashFunction"/>
    <field index="5" term="http://rs.tdwg.org/dwc/terms/hashValue"/>
    <field index="6" term="http://purl.org/dc/terms/accessURI"/>
  </extension>
  <extension encoding="UTF-8" linesTerminatedBy="\\n" fieldsTerminatedBy="\\t" fieldsEnclosedBy="&quot;" ignoreHeaderLines="1" rowType="http://rs.tdwg.org/dwc/terms/ResourceRelationship">
    <files><location>resourcerelationships.tsv</location></files>
    <coreid index="0"/>
    <field index="1" term="http://rs.tdwg.org/dwc/terms/resourceRelationshipID"/>
    <field index="2" term="http://rs.tdwg.org/dwc/terms/relatedResourceID"/>
    <field index="3" term="http://rs.tdwg.org/dwc/terms/relationshipOfResource"/>
  </extension>
</archive>
"""


def eml_xml(today, cohort_scoped=False):
    scope_note = ""
    if cohort_scoped:
        scope_note = """
      <para>Scope Note: This package is a cohort-scoped release. To preserve strict
      Darwin Core referential integrity, resourcerelationships.tsv is filtered to
      closed-world relationships in which both resourceID and relatedResourceID
      resolve within this package's occurrences.tsv; cross-collection ecological
      links are retained in the master archive and emitted in multi-collection
      releases.</para>"""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<eml:eml xmlns:eml="https://eml.ecoinformatics.org/eml-2.2.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="https://eml.ecoinformatics.org/eml-2.2.0 https://rs.gbif.org/schema/eml-gbif-profile/1.3/eml.xsd"
         packageId="ink-the-acres-v1" system="ink-the-acres" scope="system">
  <dataset>
    <title>Ink the Acres — Historical Female Botanical &amp; Zoological Illustration Archive</title>
    <creator>
      <individualName>
        <givenName>Dan</givenName><surName>Haschke</surName>
      </individualName>
      <organizationName>Ink the Acres</organizationName>
      <userId label="ORCID">https://orcid.org/0009-0006-1210-3412</userId>
    </creator>
    <metadataProvider>
      <organizationName>Ink the Acres</organizationName>
    </metadataProvider>
    <pubDate>{today}</pubDate>
    <language>eng</language>
    <abstract>
      <para>Provenance-first archive of 19th-century public-domain
      botanical and zoological illustration, with deliberate focus on
      forgotten and under-credited female illustrators. Occurrence
      records represent master artwork assets published as plates:
      basisOfRecord is MaterialCitation (a published citation of a taxon)
      and dc:type is StillImage (illustration surrogate); extensions carry
      derivative media variants, per-plate figure taxa, and the
      ecosystem relationship graph. Artist authority records are
      reconciled to Wikidata QIDs, Getty ULAN, and VIAF identifiers
      (exposed in dynamicProperties; unlinked identifiers are omitted
      rather than emitted as placeholders). ORC plates carry the USDA
      Pomological Watercolor accession (POM########) as dwc:catalogNumber.
      Records whose common names are
      absent in the primary literature carry
      common_name_status='NOT_SUPPLIED_IN_LITERATURE' and emit an
      empty vernacularName rather than a sentinel value.</para>{scope_note}
    </abstract>
    <intellectualRights>
      <para>This work is licensed under a
      <ulink url="https://creativecommons.org/licenses/by/4.0/legalcode"><citetitle>Creative Commons Attribution (CC-BY) 4.0 License</citetitle></ulink>.</para>
    </intellectualRights>
    <coverage>
      <geographicCoverage>
        <geographicDescription>Global — historical botanical and
        zoological publications (primarily 18th–19th century
        Europe/North America).</geographicDescription>
        <boundingCoordinates>
          <westBoundingCoordinate>-180</westBoundingCoordinate>
          <eastBoundingCoordinate>180</eastBoundingCoordinate>
          <northBoundingCoordinate>90</northBoundingCoordinate>
          <southBoundingCoordinate>-90</southBoundingCoordinate>
        </boundingCoordinates>
      </geographicCoverage>
      <temporalCoverage>
        <rangeOfDates>
          <beginDate><calendarDate>1699</calendarDate></beginDate>
          <endDate><calendarDate>1911</calendarDate></endDate>
        </rangeOfDates>
      </temporalCoverage>
      <taxonomicCoverage>
        <generalTaxonomicCoverage>Plantae (botanical plates) and
        Animalia (ornithological and lepidopteran plates).</generalTaxonomicCoverage>
        <taxonomicClassification>
          <taxonRankName>kingdom</taxonRankName>
          <taxonRankValue>Plantae</taxonRankValue>
        </taxonomicClassification>
        <taxonomicClassification>
          <taxonRankName>kingdom</taxonRankName>
          <taxonRankValue>Animalia</taxonRankValue>
        </taxonomicClassification>
      </taxonomicCoverage>
    </coverage>
    <contact>
      <individualName>
        <givenName>Dan</givenName><surName>Haschke</surName>
      </individualName>
      <organizationName>Ink the Acres</organizationName>
      <userId label="ORCID">https://orcid.org/0009-0006-1210-3412</userId>
    </contact>
  </dataset>
</eml:eml>
"""


def clean_event_date(year):
    """Normalize master_assets.year for dwc:eventDate.

    Emits a clean year or ISO-style value; strips float artifacts
    ('1891.0' -> '1891'); leaves genuine ranges ('1829-1847') intact;
    returns '' for NULL/sentinel/empty (genuinely unknown)."""
    if year is None:
        return ""
    s = str(year).strip()
    if not s or s in SENTINELS:
        return ""
    if re.fullmatch(r"\d+\.0+", s):
        s = s.split(".")[0]
    return s


def wikidata_uri(qid):
    """dwc:recordedByID value for a verified artist_authority QID."""
    if not qid or qid in SENTINELS:
        return ""
    return f"http://www.wikidata.org/entity/{qid}"


def build_occurrences(con, out, cohort=None):
    cols = ["occurrenceID", "basisOfRecord", "type", "scientificName",
            "verbatimScientificName", "vernacularName", "recordedBy",
            "eventDate", "collectionCode", "bibliographicCitation",
            "dynamicProperties", "catalogNumber", "recordedByID"]
    writer = csv.writer(out, delimiter="\t", lineterminator="\n")
    writer.writerow(cols)
    select = """SELECT m.asset_id, m.kingdom, m.normalized_binomial,
                  m.binomial_raw, m.common_name, m.common_name_status,
                  m.year, m.source_publication, m.source_record_id,
                  m.collection_series,
                  CASE WHEN a.full_name = 'PRIMARY_NOT_SUPPLIED_IN_LITERATURE'
                       THEN a.canonical_display_name ELSE a.full_name END,
                  a.wikidata_qid, a.ulan_id, a.viaf_id,
                  COALESCE(aa.canonical_artist_code, m.artist_code),
                  m.artist_code
           FROM master_assets m
           LEFT JOIN artist_authority_aliases aa
             ON aa.alias_code = m.artist_code
            AND aa.context_scope = 'ORB_ACCESSION'
            AND m.collection_series = 'orchard_spring_blossoms'
           LEFT JOIN artist_authority a
             ON a.canonical_artist_code =
                COALESCE(aa.canonical_artist_code, m.artist_code)"""
    if cohort is not None:
        marks = ",".join("?" for _ in cohort)
        rows = con.execute(
            select + f" WHERE m.artist_code IN ({marks}) "
                     "ORDER BY m.asset_id", sorted(cohort))
    else:
        rows = con.execute(select + " ORDER BY m.asset_id")
    n = 0
    for (aid, kingdom, sci, verbatim, cn, st, year, pub, rec_id,
         series, full, qid, ulan, viaf, acode, source_acode) in rows:
        vern = "" if (cn is None or st == "NOT_SUPPLIED_IN_LITERATURE") \
            else cn
        # bibliographicCitation: prefer source_publication; fall back to
        # the human-readable collection series + POM source_record_id.
        if pub and pub not in SENTINELS:
            citation = pub
        else:
            label = SERIES_LABELS.get(series or "", series or "")
            parts = [p for p in (label, rec_id) if p]
            citation = "; ".join(parts)
        dyn = json.dumps({k: v for k, v in (
            ("common_name_status", st),
            ("artist_code", acode),
            ("artist_source_code",
             source_acode if source_acode != acode else None),
            ("artist_ulan_id", ulan),
            ("artist_viaf_id", viaf),
            ("collection_series", series),
            ("source_record_id", rec_id)) if v and v not in SENTINELS},
            separators=(",", ":"))
        # catalogNumber: institutional accession only. USDA pomology
        # POM######## accessions are promoted from source_record_id
        # (v1.1.0-ORC); every other row emits empty rather than
        # duplicating occurrenceID.
        cat = rec_id if rec_id and POM_ACCESSION_RE.fullmatch(rec_id) \
            else ""
        writer.writerow([
            aid, BASIS_OF_RECORD, DC_TYPE, sci or "", verbatim or "",
            vern, full or "",
            clean_event_date(year),
            kingdom or "", citation, dyn, cat,
            wikidata_uri(qid)])
        n += 1
    return n


def build_multimedia(con, out, asset_ids=None, exclude_stages=None):
    cols = ["coreid", "identifier", "type", "format",
            "hashFunction", "hashValue", "accessURI"]
    writer = csv.writer(out, delimiter="\t", lineterminator="\n")
    writer.writerow(cols)
    n = 0
    excl = (f" AND v.stage NOT IN ({','.join('?' for _ in exclude_stages)})"
            if exclude_stages else "")
    params = []
    if exclude_stages:
        params.extend(exclude_stages)
    if asset_ids is not None:
        marks = ",".join("?" for _ in asset_ids)
        sql = ("SELECT v.asset_id, v.sku, v.sha256, v.destination_relative_path "
               "FROM asset_variants v "
               f"WHERE v.asset_id IN ({marks}){excl} ORDER BY v.sku")
        rows = con.execute(sql, sorted(asset_ids) + params)
    else:
        sql = ("SELECT v.asset_id, v.sku, v.sha256, v.destination_relative_path "
               f"FROM asset_variants v WHERE 1=1{excl} ORDER BY v.sku")
        rows = con.execute(sql, params)
    for aid, sku, sha, dst in rows:
        # identifier = variant SKU (file identifier, mapping doc §10.3);
        # accessURI = archive-relative destination path of the derivative
        # file (repo-relative, not a RAW path).
        writer.writerow([aid, sku, "StillImage", "image/png",
                         "SHA-256", sha or "", dst or ""])
        n += 1
    return n


def build_relationships(con, out, asset_ids=None):
    cols = ["coreid", "resourceRelationshipID", "relatedResourceID",
            "relationshipOfResource"]
    writer = csv.writer(out, delimiter="\t", lineterminator="\n")
    writer.writerow(cols)
    n = 0
    sql = ("SELECT src_asset_id, link_id, dst_asset_id, link_type "
           "FROM ecosystem_links ORDER BY link_id")
    if asset_ids is not None:
        # closed-world cohort export: both endpoints must be cohort assets
        marks = ",".join("?" for _ in asset_ids)
        ids = sorted(asset_ids)
        sql = ("SELECT src_asset_id, link_id, dst_asset_id, link_type "
               "FROM ecosystem_links "
               f"WHERE src_asset_id IN ({marks}) "
               f"AND dst_asset_id IN ({marks}) ORDER BY link_id")
        rows = con.execute(sql, ids + ids)
    else:
        rows = con.execute(sql)
    for src, lid, dst, lt in rows:
        # DwC ResourceRelationship reads "coreid --relationshipOfResource-->
        # relatedResourceID". ecosystem_links are authored src->dst with
        # src as the asserting companion (e.g. ORB blossom verified
        # against the ORC fruit specimen). The exported row is anchored
        # on the link's object (dst — the specimen of record, e.g. the
        # ORC pomology plate) pointing back to the src companion;
        # relationshipOfResource values (TAXON/HABITAT) are symmetric
        # labels, so no term inversion is required. Both endpoints are
        # still validated closed-world against occurrences.tsv.
        writer.writerow([dst, lid, src, lt])
        n += 1
    return n


def build_taxa(con, out, asset_ids=None):
    cols = ["coreid", "taxonID", "scientificName"]
    writer = csv.writer(out, delimiter="\t", lineterminator="\n")
    writer.writerow(cols)
    n = 0
    sql = ("SELECT asset_id, figure_id, normalized_binomial "
           "FROM master_asset_figures ORDER BY figure_id")
    if asset_ids is not None:
        marks = ",".join("?" for _ in asset_ids)
        sql = ("SELECT asset_id, figure_id, normalized_binomial "
               "FROM master_asset_figures "
               f"WHERE asset_id IN ({marks}) ORDER BY figure_id")
        rows = con.execute(sql, sorted(asset_ids))
    else:
        rows = con.execute(sql)
    for aid, fid, sci in rows:
        writer.writerow([aid, fid, sci or ""])
        n += 1
    return n


def tsv_rows(text):
    return csv.reader(io.StringIO(text), delimiter="\t")


def closed_world_missing(parts):
    occ = tsv_rows(parts["occurrences.tsv"])
    next(occ, None)
    occurrence_ids = {r[0] for r in occ if r}
    rel = tsv_rows(parts["resourcerelationships.tsv"])
    next(rel, None)
    missing = []
    for r in rel:
        if len(r) < 3:
            continue
        for endpoint in (r[0], r[2]):
            if endpoint not in occurrence_ids:
                missing.append((r[1], endpoint))
    return missing


def preview(text, k=3):
    lines = text.splitlines()
    return lines[:1 + k]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--output-dir", default=None)
    ap.add_argument("--artist-codes", default=None,
                    help="comma-separated master_assets.artist_code values "
                         "(canonical codes plus ORB accession aliases such "
                         "as APR,BEH,DGP,EBR,LWL,MDA,TWN,WAL) to scope the "
                         "export to a release cohort; omit for the full "
                         "archive")
    ap.add_argument("--exclude-variant-stages", default=None,
                    help="comma-separated asset_variants.stage values to "
                         "omit from multimedia.tsv (e.g. HAL,COL for the "
                         "v1.1.0-ORC cohort export)")
    args = ap.parse_args()
    if not args.dry_run and not args.output_dir:
        ap.error("specify --dry-run or --output-dir")
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    today = datetime.now(timezone.utc).date().isoformat()

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    artist_codes = ([c.strip() for c in args.artist_codes.split(",")
                     if c.strip()] if args.artist_codes else None)
    asset_ids = cohort_assets(con, artist_codes) if artist_codes else None
    exclude_stages = ([s.strip() for s in
                       args.exclude_variant_stages.split(",")
                       if s.strip()]
                      if args.exclude_variant_stages else None)
    parts = {}
    counts = {}

    for name, builder, fname in (
            ("occurrences", build_occurrences, "occurrences.tsv"),
            ("multimedia", build_multimedia, "multimedia.tsv"),
            ("relationships", build_relationships,
             "resourcerelationships.tsv"),
            ("taxa", build_taxa, "taxa.tsv")):
        buf = io.StringIO()
        if name == "occurrences":
            counts[name] = builder(con, buf, artist_codes)
        elif name == "multimedia":
            counts[name] = builder(con, buf, asset_ids, exclude_stages)
        else:
            counts[name] = builder(con, buf, asset_ids)
        parts[fname] = buf.getvalue()

    parts["meta.xml"] = meta_xml()
    parts["eml.xml"] = eml_xml(today, cohort_scoped=bool(artist_codes))

    missing_relationship_endpoints = (
        closed_world_missing(parts) if artist_codes else [])

    # XML validity check
    xml_ok = True
    for f in ("meta.xml", "eml.xml"):
        try:
            ET.fromstring(parts[f])
        except ET.ParseError as e:
            xml_ok = False
            print(f"XML INVALID {f}: {e}")

    print("=== DwC-A dry-run validation ===")
    for k, v in counts.items():
        exp = EXPECTED.get(k)
        flag = "" if exp is None else ("  OK" if v == exp
                                       else f"  EXPECTED {exp}!")
        print(f"{k:<15}{v}{flag}")
    print(f"taxa (no fixed expectation): {counts['taxa']}")
    print(f"meta.xml valid: {xml_ok}   eml.xml valid: {xml_ok}")
    if artist_codes:
        if missing_relationship_endpoints:
            print("closed-world FAIL: "
                  f"{len(missing_relationship_endpoints)} unresolved "
                  "relationship endpoint(s); sample: "
                  f"{missing_relationship_endpoints[:5]}")
        else:
            print("closed-world relationship endpoints: OK")
    else:
        print("closed-world check: skipped (full archive)")
    print()
    for f in ("occurrences.tsv", "multimedia.tsv",
              "resourcerelationships.tsv", "taxa.tsv"):
        print(f"--- {f} (header + first 3 rows) ---")
        for line in preview(parts[f]):
            print("  " + line[:200])
        print()

    if artist_codes:
        counts_ok = True  # cohort scope: EXPECTED table is full-archive only
    else:
        counts_ok = all(counts[k] == v for k, v in EXPECTED.items())
    ok = counts_ok and xml_ok and not missing_relationship_endpoints
    if not args.dry_run and ok:
        outdir = ROOT / args.output_dir
        outdir.mkdir(parents=True, exist_ok=True)
        zname = ("dwca_ink_the_acres.zip" if not artist_codes
                 else "dwca_" + "-".join(artist_codes) + ".zip")
        zpath = outdir / zname
        with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
            for fname, content in parts.items():
                z.writestr(fname, content)
        print(f"written: {zpath} "
              f"({zpath.stat().st_size:,} bytes)")
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.joinpath(f"dwca_export_{ts}.json").write_text(json.dumps(
        {"timestamp": ts, "dry_run": args.dry_run,
         "artist_codes": artist_codes, "counts": counts,
         "expected": EXPECTED, "counts_ok": counts_ok,
         "xml_valid": xml_ok,
         "closed_world_missing": len(missing_relationship_endpoints),
         "PASS": ok}, indent=2))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
