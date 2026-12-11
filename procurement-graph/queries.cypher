// ---------- Public procurement graph: MVP query pack ----------
// Model: (:Buyer)-[:AWARDED]->(:Contract)<-[:WON]-(:Company)-[:IN_SECTOR]->(:Sector)
//        (:Buyer)-[:BUYS_FROM {contracts, total}]->(:Company)   (derived)

// 0. Sanity check: counts per label
MATCH (n) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY n DESC;

// 1. Supplier concentration: buyers giving > 50% of their spend to one company (spend > 1 M EUR)
MATCH (b:Buyer)-[r:BUYS_FROM]->(c:Company)
WITH b, collect({c: c.name, t: r.total}) AS rows, sum(r.total) AS total
WHERE total > 1000000
UNWIND rows AS x
WITH b, x, total WHERE x.t > 0.5 * total
RETURN b.name AS buyer, x.c AS company, round(100.0 * x.t / total) AS pct, round(total) AS buyer_spend
ORDER BY pct DESC, buyer_spend DESC LIMIT 25;

// 2. Single-offer contracts: who wins big contracts with no competition?
MATCH (b:Buyer)-[:AWARDED]->(k:Contract {offers: 1})<-[:WON]-(c:Company)
WHERE k.amount > 200000
RETURN c.name AS company, count(k) AS single_offer_wins, round(sum(k.amount)) AS amount,
       collect(DISTINCT b.name)[..5] AS buyers
ORDER BY amount DESC LIMIT 25;

// 3. Repeat pairs: the same buyer and company again and again
MATCH (b:Buyer)-[r:BUYS_FROM]->(c:Company)
WHERE r.contracts >= 5
RETURN b.name, c.name, r.contracts, round(r.total) AS total ORDER BY r.contracts DESC LIMIT 25;

// 4. Far-away winners: companies winning > 300 km from the buyer
MATCH (b:Buyer)-[:AWARDED]->(k:Contract)<-[w:WON]-(c:Company)
WHERE w.distance_km > 300
RETURN c.name, c.dept, b.name, w.distance_km, k.object, k.amount ORDER BY k.amount DESC LIMIT 25;

// 5. Amounts flagged as anomalous by the data producer
MATCH (b:Buyer)-[:AWARDED]->(k:Contract)<-[:WON]-(c:Company)
WHERE k.amount_flag IS NOT NULL AND k.amount_flag <> ''
RETURN k.amount_flag, b.name, c.name, k.object, k.amount LIMIT 25;

// 6. Co-winners: companies that often win together (consortia, possible cartels)
MATCH (c1:Company)-[:WON]->(k:Contract)<-[:WON]-(c2:Company)
WHERE elementId(c1) < elementId(c2)
RETURN c1.name, c2.name, count(k) AS together ORDER BY together DESC LIMIT 25;

// 7. Same location, different companies, same buyer (shared address signal)
MATCH (b:Buyer)-[:BUYS_FROM]->(c1:Company), (b)-[:BUYS_FROM]->(c2:Company)
WHERE elementId(c1) < elementId(c2) AND c1.location IS NOT NULL AND c1.location = c2.location
RETURN b.name, c1.name, c2.name, c1.commune LIMIT 25;

// 8. Neighbourhood of one company (good starting point for Bloom)
MATCH p = (c:Company)<-[:BUYS_FROM]-(b:Buyer)-[:BUYS_FROM]->(other:Company)
WHERE c.name CONTAINS 'NAME HERE'
RETURN p LIMIT 100;

// ---------- Step 2 and 3: directors and BODACC events ----------
// (:Person)-[:DIRECTS {role}]->(:Company)    (:Company)-[:DIRECTS {role}]->(:Company)   corporate director
// (:Company)-[:HAD_EVENT]->(:Event {family, type, date})    (:Company)-[:SOLD_BUSINESS_TO {date}]->(:Company)
// Only the top suppliers by awarded amount are enriched (see SPRINT-NOTES.md).

// 9. Suppliers of the same buyer that share a director (person or company)
MATCH (b:Buyer)-[:BUYS_FROM]->(c1:Company)<-[:DIRECTS]-(d)-[:DIRECTS]->(c2:Company)<-[:BUYS_FROM]-(b)
WHERE elementId(c1) < elementId(c2)
WITH b, d, c1, c2
RETURN b.name AS buyer, coalesce(d.name, d.first_names + ' ' + d.last_name) AS shared_director,
       labels(d)[0] AS director_kind, c1.name AS company_1, c2.name AS company_2
ORDER BY buyer LIMIT 25;

// 10. People directing the most supplier companies
MATCH (p:Person)-[:DIRECTS]->(c:Company)
WHERE EXISTS { (c)-[:WON]->(:Contract) }
WITH p, collect(DISTINCT c.name) AS companies
RETURN p.first_names + ' ' + p.last_name AS person, p.birth AS born, size(companies) AS n, companies[..8] AS companies
ORDER BY n DESC LIMIT 25;

// 11. Directors linked to two or more companies that went into liquidation
MATCH (d)-[:DIRECTS]->(c:Company)-[:HAD_EVENT]->(e:Event {family: 'collective', type: 'liquidation'})
WITH d, collect(DISTINCT c.name) AS liquidated
WHERE size(liquidated) >= 2
RETURN coalesce(d.name, d.first_names + ' ' + d.last_name) AS director, labels(d)[0] AS kind,
       size(liquidated) AS n, liquidated
ORDER BY n DESC LIMIT 25;

// 12. Contracts won after the company's first insolvency notice (sauvegarde, redressement, liquidation)
MATCH (c:Company)-[:HAD_EVENT]->(e:Event {family: 'collective'})
WHERE e.type IN ['sauvegarde', 'redressement', 'liquidation']
WITH c, min(e.date) AS first_notice
MATCH (b:Buyer)-[:AWARDED]->(k:Contract)<-[:WON]-(c)
WHERE k.date > first_notice
RETURN c.name AS company, first_notice, count(k) AS contracts_after, round(sum(k.amount)) AS amount,
       collect(DISTINCT b.name)[..3] AS buyers
ORDER BY amount DESC LIMIT 25;

// 13. Shortest path between two companies through directors (replace the two SIRENs)
MATCH (a:Company {id: '329338883'}), (z:Company {id: 'SIREN HERE'})
MATCH p = shortestPath((a)-[:DIRECTS*..6]-(z))
RETURN p;

// 14. Companies created less than 12 months before winning a contract over 200k
MATCH (c:Company)-[:WON]->(k:Contract)<-[:AWARDED]-(b:Buyer)
WHERE c.created IS NOT NULL AND k.amount > 200000
  AND k.date >= c.created AND k.date < c.created + duration({months: 12})
RETURN c.name AS company, c.created AS created, k.date AS contract_date, round(k.amount) AS amount,
       b.name AS buyer, left(k.object, 80) AS object
ORDER BY amount DESC LIMIT 25;
