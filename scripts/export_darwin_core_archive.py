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

EXPECTED = {"occurrences": 7938, "multimedia": 31791,
            "relationships": 70450}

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
  <core encoding="UTF-8" linesTerminatedBy="\\n" fieldsTerminatedBy="\\t" fieldsEnclosedBy="" ignoreHeaderLines="1" rowType="http://rs.tdwg.org/dwc/terms/Occurrence">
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
  </core>
  <extension encoding="UTF-8" linesTerminatedBy="\\n" fieldsTerminatedBy="\\t" fieldsEnclosedBy="" ignoreHeaderLines="1" rowType="http://rs.tdwg.org/dwc/terms/Taxon">
    <files><location>taxa.tsv</location></files>
    <coreid index="0"/>
    <field index="1" term="http://rs.tdwg.org/dwc/terms/taxonID"/>
    <field index="2" term="http://rs.tdwg.org/dwc/terms/scientificName"/>
  </extension>
  <extension encoding="UTF-8" linesTerminatedBy="\\n" fieldsTerminatedBy="\\t" fieldsEnclosedBy="" ignoreHeaderLines="1" rowType="http://rs.gbif.org/terms/1.0/Multimedia">
    <files><location>multimedia.tsv</location></files>
    <coreid index="0"/>
    <field index="1" term="http://purl.org/dc/terms/identifier"/>
    <field index="2" term="http://purl.org/dc/terms/type"/>
    <field index="3" term="http://purl.org/dc/terms/format"/>
    <field index="4" term="http://rs.tdwg.org/dwc/terms/hashFunction"/>
    <field index="5" term="http://rs.tdwg.org/dwc/terms/hashValue"/>
  </extension>
  <extension encoding="UTF-8" linesTerminatedBy="\\n" fieldsTerminatedBy="\\t" fieldsEnclosedBy="" ignoreHeaderLines="1" rowType="http://rs.tdwg.org/dwc/terms/ResourceRelationship">
    <files><location>resourcerelationships.tsv</location></files>
    <coreid index="0"/>
    <field index="1" term="http://rs.tdwg.org/dwc/terms/resourceRelationshipID"/>
    <field index="2" term="http://rs.tdwg.org/dwc/terms/relatedResourceID"/>
    <field index="3" term="http://rs.tdwg.org/dwc/terms/relationshipOfResource"/>
  </extension>
</archive>
"""


def eml_xml(today):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<eml:eml xmlns:eml="https://eml.ecoinformatics.org/eml-2.2.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="https://eml.ecoinformatics.org/eml-2.2.0 https://rs.gbif.org/schema/eml-gbif-profile/1.3/eml.xsd"
         packageId="ink-the-acres-v1" system="ink-the-acres" scope="system">
  <dataset>
    <title>Ink the Acres — Historical Female Botanical &amp; Zoological Illustration Archive</title>
    <creator>
      <individualName><surName>The Director</surName></individualName>
      <organizationName>Ink the Acres</organizationName>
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
      rather than emitted as placeholders). Records whose common names are
      absent in the primary literature carry
      common_name_status='NOT_SUPPLIED_IN_LITERATURE' and emit an
      empty vernacularName rather than a sentinel value.</para>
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
      <individualName><surName>The Director</surName></individualName>
      <organizationName>Ink the Acres</organizationName>
    </contact>
  </dataset>
</eml:eml>
"""


def tsv_header(cols):
    return "\t".join(cols) + "\n"


def build_occurrences(con, out, cohort=None):
    cols = ["occurrenceID", "basisOfRecord", "type", "scientificName",
            "verbatimScientificName", "vernacularName", "recordedBy",
            "eventDate", "collectionCode", "bibliographicCitation",
            "dynamicProperties"]
    out.write(tsv_header(cols))
    n = 0
    sql = """SELECT m.asset_id, m.kingdom, m.normalized_binomial,
                  m.binomial_raw, m.common_name, m.common_name_status,
                  m.year, m.source_publication, m.source_record_id,
                  m.collection_series,
                  CASE WHEN a.full_name = 'PRIMARY_NOT_SUPPLIED_IN_LITERATURE'
                       THEN a.canonical_display_name ELSE a.full_name END,
                  a.wikidata_qid, a.ulan_id, a.viaf_id, m.artist_code
           FROM master_assets m
           LEFT JOIN artist_authority a
             ON a.canonical_artist_code = m.artist_code
           ORDER BY m.asset_id"""
    if cohort is not None:
        marks = ",".join("?" for _ in cohort)
        sql = ("SELECT m.asset_id, m.kingdom, m.normalized_binomial, "
               "m.binomial_raw, m.common_name, m.common_name_status, "
               "m.year, m.source_publication, m.source_record_id, "
               "m.collection_series, "
               "CASE WHEN a.full_name = 'PRIMARY_NOT_SUPPLIED_IN_LITERATURE' "
               "THEN a.canonical_display_name ELSE a.full_name END, "
               "a.wikidata_qid, a.ulan_id, a.viaf_id, m.artist_code "
               "FROM master_assets m LEFT JOIN artist_authority a "
               "ON a.canonical_artist_code = m.artist_code "
               f"WHERE m.artist_code IN ({marks}) ORDER BY m.asset_id")
        rows = con.execute(sql, sorted(cohort))
    else:
        rows = con.execute(sql)
    for (aid, kingdom, sci, verbatim, cn, st, year, pub, rec_id,
         series, full, qid, ulan, viaf, acode) in rows:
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
            ("artist_wikidata_qid", qid),
            ("artist_ulan_id", ulan),
            ("artist_viaf_id", viaf),
            ("collection_series", series),
            ("source_record_id", rec_id)) if v and v not in SENTINELS},
            separators=(",", ":"))
        out.write("\t".join([
            aid, BASIS_OF_RECORD, DC_TYPE, sci or "", verbatim or "",
            vern, full or "",
            str(year) if year else "",
            kingdom or "", citation, dyn]) + "\n")
        n += 1
    return n


def build_multimedia(con, out, asset_ids=None):
    cols = ["coreid", "identifier", "type", "format",
            "hashFunction", "hashValue"]
    out.write(tsv_header(cols))
    n = 0
    sql = ("SELECT v.asset_id, v.sku, v.sha256 FROM asset_variants v "
           "ORDER BY v.sku")
    if asset_ids is not None:
        marks = ",".join("?" for _ in asset_ids)
        sql = ("SELECT v.asset_id, v.sku, v.sha256 FROM asset_variants v "
               f"WHERE v.asset_id IN ({marks}) ORDER BY v.sku")
        rows = con.execute(sql, sorted(asset_ids))
    else:
        rows = con.execute(sql)
    for aid, sku, sha in rows:
        out.write("\t".join([aid, sku, "StillImage", "image/png",
                             "SHA-256", sha or ""]) + "\n")
        n += 1
    return n


def build_relationships(con, out, asset_ids=None):
    cols = ["coreid", "resourceRelationshipID", "relatedResourceID",
            "relationshipOfResource"]
    out.write(tsv_header(cols))
    n = 0
    sql = ("SELECT src_asset_id, link_id, dst_asset_id, link_type "
           "FROM ecosystem_links ORDER BY link_id")
    if asset_ids is not None:
        # cohort-scoped: at least one endpoint must be a cohort asset
        # (ecosystem_links endpoints can be anchors/taxa outside the cohort)
        marks = ",".join("?" for _ in asset_ids)
        ids = sorted(asset_ids)
        sql = ("SELECT src_asset_id, link_id, dst_asset_id, link_type "
               "FROM ecosystem_links "
               f"WHERE src_asset_id IN ({marks}) "
               f"OR dst_asset_id IN ({marks}) ORDER BY link_id")
        rows = con.execute(sql, ids + ids)
    else:
        rows = con.execute(sql)
    for src, lid, dst, lt in rows:
        out.write("\t".join([src, lid, dst, lt]) + "\n")
        n += 1
    return n


def build_taxa(con, out, asset_ids=None):
    cols = ["coreid", "taxonID", "scientificName"]
    out.write(tsv_header(cols))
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
        out.write("\t".join([aid, fid, sci or ""]) + "\n")
        n += 1
    return n


def preview(text, k=3):
    lines = text.splitlines()
    return lines[:1 + k]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--output-dir", default=None)
    ap.add_argument("--artist-codes", default=None,
                    help="comma-separated artist codes (e.g. "
                         "PAS,NEW,ARN,HEI,SCH) to scope the export to a "
                         "release cohort; omit for the full archive")
    args = ap.parse_args()
    if not args.dry_run and not args.output_dir:
        ap.error("specify --dry-run or --output-dir")
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    today = datetime.now(timezone.utc).date().isoformat()

    con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    artist_codes = ([c.strip() for c in args.artist_codes.split(",")
                     if c.strip()] if args.artist_codes else None)
    asset_ids = cohort_assets(con, artist_codes) if artist_codes else None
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
        else:
            counts[name] = builder(con, buf, asset_ids)
        parts[fname] = buf.getvalue()

    parts["meta.xml"] = meta_xml()
    parts["eml.xml"] = eml_xml(today)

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
    ok = counts_ok and xml_ok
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
    LOG_DIR.joinpath(f"dwca_export_{ts}.json").write_text(json.dumps(
        {"timestamp": ts, "dry_run": args.dry_run, "counts": counts,
         "expected": EXPECTED, "counts_ok": counts_ok,
         "xml_valid": xml_ok, "PASS": ok}, indent=2))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
