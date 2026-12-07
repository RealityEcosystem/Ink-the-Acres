#!/usr/bin/env python3
"""sparql_harvest.py — deduplicated person-level Wikidata SPARQL harvest.

Fetches biographical/authority properties for a set of person QIDs in a
single grouped query so multi-value properties (e.g. Amanda Almira
Newton's competing birth years 1858 | 1860) never produce duplicate rows.

Query shape (per director spec 2026-12-07):
  SELECT ?person ?personLabel
         (GROUP_CONCAT(DISTINCT STR(YEAR(?dob)); separator=" | ") AS ?birthYears)
         (SAMPLE(...) AS ?ulanId ?dsiId ?bhlId ?ipniId ?commonsId ?image)
  GROUP BY ?person ?personLabel

Properties sampled: P569 dob, P570 dod, P245 ULAN, P2349 DSI,
P4081 BHL creator, P586 IPNI, P373 Commons category, P18 image,
P106 occupation (concatenated), P19/P20 birth/death places.

Output: data/staging/sparql_harvest_<UTCts>.csv (append-only; never
overwrites an existing file).

Post-harvest assertion: COUNT(DISTINCT wikidata_qid) == COUNT(*) — exits
nonzero on any duplicate.

Usage:
  python3 scripts/sparql_harvest.py --qids Q21078944,Q4815000
  python3 scripts/sparql_harvest.py --from-authority
"""

import argparse
import csv
import json
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "master_archive.sqlite"
OUT_DIR = ROOT / "data" / "staging"
ENDPOINT = "https://query.wikidata.org/sparql"
UA = {"User-Agent": "InkTheAcres/1.0 (natural-history archive; contact: local)"}

PROPS = {
    "P569": "birth_dates", "P570": "death_dates",
    "P245": "ulan_ids", "P2349": "dsi_ids", "P4081": "bhl_creator_ids",
    "P586": "ipni_ids", "P373": "commons_categories", "P18": "images",
    "P19": "birth_places", "P20": "death_places",
}


def sparql(query: str) -> list:
    url = ENDPOINT + "?query=" + urllib.parse.quote(query) + "&format=json"
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read())["results"]["bindings"]
        except Exception as e:
            if attempt == 3:
                raise
            time.sleep(2 ** attempt)


def build_query(qids: list[str]) -> str:
    values = " ".join(f"wd:{q}" for q in qids)
    # identifier props -> SAMPLE single IRI; multi-value descriptive
    # props -> GROUP_CONCAT DISTINCT so dupes collapse
    def concat_expr(p: str, name: str) -> str:
        var = f"?{p[1:]}"
        # date props report year-only per spec; everything else STR()
        inner = f"YEAR({var})" if p in ("P569", "P570") else f"STR({var})"
        return (f'  (GROUP_CONCAT(DISTINCT STR({inner}); separator=" | ")'
                f' AS ?{name})')

    concat = "\n".join(concat_expr(p, name) for p, name in PROPS.items())
    samples = "\n".join(
        f'  (SAMPLE(?{p[1:]}) AS ?{name}_sample)' for p, name in PROPS.items())
    return f"""SELECT ?person ?personLabel
{concat}
  (GROUP_CONCAT(DISTINCT ?occLabel; separator=" | ") AS ?occupations)
{samples}
WHERE {{
  VALUES ?person {{ {values} }}
  OPTIONAL {{ ?person rdfs:label ?personLabel. FILTER(LANG(?personLabel)="en") }}
  OPTIONAL {{ ?person wdt:P106 ?occ. ?occ rdfs:label ?occLabel. FILTER(LANG(?occLabel)="en") }}
  OPTIONAL {{ ?person wdt:P569 ?P569 . }}
  OPTIONAL {{ ?person wdt:P570 ?P570 . }}
  OPTIONAL {{ ?person wdt:P245 ?P245 . }}
  OPTIONAL {{ ?person wdt:P2349 ?P2349 . }}
  OPTIONAL {{ ?person wdt:P4081 ?P4081 . }}
  OPTIONAL {{ ?person wdt:P586 ?P586 . }}
  OPTIONAL {{ ?person wdt:P373 ?P373 . }}
  OPTIONAL {{ ?person wdt:P18 ?P18 . }}
  OPTIONAL {{ ?person wdt:P19 ?P19 . }}
  OPTIONAL {{ ?person wdt:P20 ?P20 . }}
}}
GROUP BY ?person ?personLabel"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--qids", help="comma-separated QIDs")
    ap.add_argument("--from-authority", action="store_true",
                    help="harvest all wikidata_qid values in artist_authority")
    ap.add_argument("--out", help="output CSV path")
    args = ap.parse_args()

    if args.from_authority:
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
        qids = [r[0] for r in con.execute(
            "SELECT DISTINCT wikidata_qid FROM artist_authority "
            "WHERE wikidata_qid IS NOT NULL AND wikidata_qid != '' "
            "AND wikidata_qid NOT LIKE 'UNLINKED%'")]
        con.close()
    elif args.qids:
        qids = [q.strip() for q in args.qids.split(",") if q.strip()]
    else:
        ap.error("provide --qids or --from-authority")
    qids = sorted(set(qids))
    if not qids:
        print("no QIDs to harvest")
        return 1

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    out = Path(args.out) if args.out else OUT_DIR / f"sparql_harvest_{ts}.csv"
    if out.exists():
        print(f"refusing to overwrite {out}")
        return 1
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    query = build_query(qids)
    (OUT_DIR / f"sparql_harvest_{ts}.rq").write_text(query)
    bindings = sparql(query)

    fields = ["wikidata_qid", "person_label"] + list(PROPS.values()) + \
        ["occupations"] + [f"{n}_sample" for n in PROPS.values()]
    rows = []
    for b in bindings:
        qid = b["person"]["value"].rsplit("/", 1)[1]
        row = {"wikidata_qid": qid,
               "person_label": b.get("personLabel", {}).get("value", "")}
        for p, name in PROPS.items():
            vals = (b.get(name, {}).get("value") or "").split(" | ")
            row[name] = " | ".join(sorted(set(v for v in vals if v)))
        row["occupations"] = b.get("occupations", {}).get("value", "")
        for p, name in PROPS.items():
            s = b.get(f"{name}_sample", {}).get("value", "")
            row[f"{name}_sample"] = s.rsplit("/", 1)[-1] if s else ""
        rows.append(row)

    with out.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    # post-harvest dedup assertion
    qid_counts = {}
    for r in rows:
        qid_counts[r["wikidata_qid"]] = qid_counts.get(r["wikidata_qid"], 0) + 1
    dupes = {q: n for q, n in qid_counts.items() if n > 1}
    distinct = len(qid_counts)
    total = len(rows)
    print(f"harvested {total} rows ({distinct} distinct QIDs) -> {out}")
    if dupes:
        print(f"FAIL: duplicate QIDs in output: {dupes}", file=sys.stderr)
        return 2
    if distinct != total:
        print("FAIL: COUNT(DISTINCT qid) != COUNT(*)", file=sys.stderr)
        return 2
    print("assertion ok: COUNT(DISTINCT wikidata_qid) == COUNT(*)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
