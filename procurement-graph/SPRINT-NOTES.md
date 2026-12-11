# Sprint notes: public procurement graph MVP

**Date:** 2026-12-10

## Scope (2-hour MVP)

- Source: DECP consolidated file (données essentielles de la commande publique, data.gouv.fr, parquet).
- Buyers in Occitanie (INSEE region 76), contracts notified since 2023-01-01, current version of each contract only.
- Loaded into Neo4j Aura: `(:Buyer)-[:AWARDED]->(:Contract)<-[:WON]-(:Company)-[:IN_SECTOR]->(:Sector)`, plus the derived `(:Buyer)-[:BUYS_FROM {contracts, total}]->(:Company)`.

## Data size

| Item | Count |
|---|---:|
| Contracts | 103,712 |
| Companies | 18,852 |
| Buyers | 2,870 |
| Sectors | 588 |

The CSV build takes about 7 s (DuckDB streams the parquet over HTTPS).

After the sprint, `build_csvs.py` was changed in two ways:

- Companies are now named by their most frequent holder name (`mode`).
- Identifier types are normalised, so `siret` counts as SIRET and `HORS UE`, `HORS_UE` and `HORS-UE` merge.

The refreshed Aura graph contains 18,852 companies. The 128,143 WON input rows represent 127,457 distinct company–contract links. Each of the 22,959 sites is linked to exactly one company.

## Findings

**(a) In-house operator.** Tisseo Collectivités Smtcat sends **52.1%** of its recorded spend (**€560.7M**) to its in-house Tisseo Ingénierie. That includes **32 single-offer wins over €200k**. This concentration is expected by design.

**(b) Colas France** (SIREN 329338883, 33 establishments merged):
- 312 buyers, the largest taking 19.2% of its recorded total.
- 45 single-offer wins over €200k, across 25 buyers.
- Highest supplier PageRank (89.09), followed by Eiffage Route Grand Sud (45.57) and SPIE Batignolles Malet (38.35).

That ranking is for a **legal entity**. Eurovia, SPIE and Eiffage are split across 7, 18 and 27 SIREN nodes respectively, so group-level centrality may differ.

**(c) Communities.** Louvain found **139 communities**, modularity **0.564765**, on 59,794 `BUYS_FROM` links (weighted by contract count).

**(d) Artefacts, not leads:**
- **Willis Towers Watson:** €74M is one group insurance contract with 2 offers. The producer flagged its amount as `suspect`.
- **Transdev:** one €49.9M Tisseo contract is listed twice, so its €99.8M total is double-counted.
- **Alterna Énergie:** mostly one €109.7M energy supply framework (Syaden).

## Step 2 and 3: directors and legal events

Both layers cover the **top 3,000 suppliers with a SIREN**, ranked by awarded amount, plus Colas France. They were built on 2026-12-10.

**Directors** (API Recherche d'entreprises; about 9 min at no more than 6 requests/s; 2 SIRENs not found; no errors):
- 4,980 people and 5,306 person→company director links.
- 1,294 corporate-director links. Corporate directors outside the procurement data are labelled `:ExternalCompany`.
- **221 people direct 2 or more of the target companies.**
- 2,130 statutory-auditor mandates were skipped on purpose: an audit firm is not a director.
- `company_extra.csv` adds the legal name, legal category, creation date, active or not, and public entity or not, for 2,998 companies.

**BODACC** (Explore API v2.1, batches of 100 SIRENs, notices since 2015; 46 s; no errors):
- 23,009 company–notice rows (22,467 distinct notices): 15,841 changes, 5,224 sales, 848 creations, 478 registrations, 395 insolvency, 223 removals.
- Insolvency notices by type: plan 93, claims filing 79, redressement 77, liquidation 57, clôture 40, sauvegarde 32, other 17.
- **117 target companies have at least one insolvency notice.**
- 2,904 sales name both the seller and the buyer SIREN (`SOLD_BUSINESS_TO`).

**Local test** (throwaway Neo4j 5 in Docker, full CSV set): all of queries 9–14 run in under 3 s.

| Query | Result |
|---|---|
| 9. Shared directors among one buyer's suppliers | Mostly group structures: Eiffage subsidiaries under one holding, Dispano and Cedeo under one person. |
| 10. People directing the most supplier companies | Up to 10 companies per person, mostly group executives and board members (Keolis, Fayat). |
| 11. Directors of several liquidated companies | 2 directors with 2 liquidated companies each. |
| 12. Contracts won after a first insolvency notice | 25 companies. The largest has 78 contracts (€243M) after a 2016 notice. |
| 14. Companies created less than 12 months before a contract over €200k | 25 companies. The top one is a €200M concession won by a company created 8 months earlier. |

**Reading these results:**
- A company under *sauvegarde*, or under a *redressement* plan, may legally keep trading and bidding.
- Companies created just before a big contract are often project vehicles set up for a concession.
- A shared director is usually a group structure.
- So these remain leads to check, not anomalies.

## Data gaps

- `offers` is missing on **43%** of contracts, so single-offer queries see only part of the data.
- `distance_km` is missing on **18%** of WON rows.
- 277 contracts have no amount, and 1,501 carry a producer anomaly flag.

## Next steps

1. Add `:Group` nodes above companies, so centrality can be compared at group level.
2. Extend directors and BODACC beyond the top 3,000 suppliers (done for those in step 2 and 3).
3. Exclude in-house and public entities by legal category (`public_entity` and `nature_juridique` are now on companies).
4. Build an Aura Dashboard and an Agent on top of the graph.

---

**Patterns are leads, not proof.**
