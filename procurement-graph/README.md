# Public procurement graph: 2-hour MVP

Graph of French public procurement (DECP consolidated data, data.gouv.fr) for one region, loaded into Neo4j Aura.

## Model

```
(:Buyer)-[:AWARDED]->(:Contract)<-[:WON]-(:Company)-[:IN_SECTOR]->(:Sector)
(:Buyer)-[:BUYS_FROM {contracts, total}]->(:Company)    // derived
(:Company)-[:HAS_SITE]->(:Site {id, name, commune, dept, location, contracts, total})
(:Person {id, last_name, first_names, birth})-[:DIRECTS {role}]->(:Company)    // step 2
(:Company)-[:DIRECTS {role}]->(:Company)                                     // corporate director
(:Company)-[:HAD_EVENT]->(:Event {family, type, date, tribunal, summary})    // step 3, BODACC
(:Company)-[:SOLD_BUSINESS_TO {date, event_id}]->(:Company)
```

Companies outside the procurement data that appear as corporate directors or sale counterparts also get the `:ExternalCompany` label.

A `Company` is a legal entity (SIREN, the first 9 digits of the SIRET). A `Site` is one establishment (the full 14-digit SIRET).

## Steps

1. **Build CSVs**: `python3 build_csvs.py --region 76 --out out` (DuckDB streams the DECP parquet; or download it and pass `--src data/decp.parquet`).
2. **Load into Neo4j**: set `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` in your own shell, then `python3 load_neo4j.py out/`.
3. **Query**: run `queries.cypher` in Aura Query.
4. **Explore**: open the graph in Bloom (query 8 is a good starting point).
5. **Analytics**: run Louvain (communities) and PageRank on `BUYS_FROM` in Graph Analytics.

## Sites and map

- `build_csvs.py` also writes `sites.csv`, one row per establishment. `total` sums the full value of each contract the site won, without splitting it between joint holders.
- To add sites to a graph that is already loaded: `python3 load_neo4j.py out/ --only-sites`. A full load includes them anyway.
- `python3 make_map.py out/` writes `out/map.html`, a self-contained Leaflet map. Serve it with `python3 -m http.server --bind 127.0.0.1 -d out 8000` and open http://localhost:8000/map.html (it needs internet for the base maps: Plan IGN by default, OpenStreetMap as an option. OpenStreetMap refuses tiles to a page opened straight from the file):
  - Company sites and buyers are separate layers, clustered.
  - Circle size scales with the square root of each site's total.
  - Popups show the name, commune, number of contracts and total.
  - The search box takes a company name or SIREN and highlights all of that company's sites.
- Rows without coordinates are skipped: most are foreign holders, plus some French sites the source data has no location for.

## Directors and legal events (steps 2 and 3)

Both enrich the **top 3,000 suppliers with a SIREN**, ranked by awarded amount, plus Colas France (`--top N` to change). Both read the CSVs in `out/` and cache raw API answers in `out/cache/`, so reruns are free.

- `python3 enrich_directors.py out/` calls the free **API Recherche d'entreprises** (no account; kept under its 7 requests/second limit). It writes:
  - `persons.csv`, `directs_person.csv` and `directs_company.csv`: the directors.
  - `company_extra.csv`: legal name, head-office name, legal category, creation date, active or not, public entity or not.
  - People are matched on name + first names + birth month, so homonyms born the same month merge. Shareholders are not public.
  - Statutory auditors are skipped: one audit firm would otherwise link thousands of companies.
- `python3 enrich_bodacc.py out/` calls the **BODACC** open data API (no key) in batches of 100 SIRENs, for notices since 2015. It writes:
  - `events.csv`: creations, registrations, changes, sales, insolvency proceedings and removals.
  - `sold_to.csv`: who sold a business to whom, when the notice names both SIRENs.
  - The number of annual-accounts filings goes into `company_extra.csv` (`accounts_filed`).
- Load into Neo4j: `python3 load_neo4j.py out/ --only-directors`, then `python3 load_neo4j.py out/ --only-bodacc`. A full load includes them when the CSVs exist.
- Queries 9–14 in `queries.cypher`:
  - 9: shared directors among a buyer's suppliers
  - 10: people with the most supplier companies
  - 11: directors of several liquidated companies
  - 12: contracts won after an insolvency notice
  - 13: shortest path through directors
  - 14: companies created shortly before a large contract

Setup: `python3 -m venv .venv && .venv/bin/pip install duckdb neo4j`

## Caveat

The patterns these queries surface (concentration, single offers, repeat pairs, co-winners, shared locations, shared directors, insolvency timing) are **leads, not proof** of wrongdoing. Data quality varies by producer.
