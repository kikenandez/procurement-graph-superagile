"""Cypher read queries for the company dashboard. All take parameters, never string-built input."""

# A company's share of a contract: amount split evenly between co-holders (same rule as BUYS_FROM.total).
_SHARE = "coalesce(k.amount, 0.0) / CASE WHEN coalesce(k.holders, 0) > 0 THEN k.holders ELSE 1 END"

SEARCH = """
MATCH (c:Company)
WHERE c.id STARTS WITH $q OR toLower(c.name) CONTAINS toLower($q)
OPTIONAL MATCH (:Buyer)-[r:BUYS_FROM]->(c)
WITH c, sum(r.total) AS total, sum(r.contracts) AS contracts
RETURN c.id AS id, c.name AS name, c.commune AS commune, c.dept AS dept,
       total, contracts
ORDER BY total DESC
LIMIT $limit
"""

COMPANY = """
MATCH (c:Company {id: $id})
OPTIONAL MATCH (c)-[:IN_SECTOR]->(s:Sector)
RETURN c {.*, location: null,
          lat: c.location.latitude, lon: c.location.longitude} AS company,
       collect(s {.naf, .label}) AS sectors
"""

CONTRACTS = f"""
MATCH (c:Company {{id: $id}})-[w:WON]->(k:Contract)
OPTIONAL MATCH (b:Buyer)-[:AWARDED]->(k)
RETURN k.id AS id, k.object AS object, k.type AS type, k.procedure AS procedure,
       k.cpv AS cpv, toString(k.date) AS date, k.amount AS amount, {_SHARE} AS share,
       k.offers AS offers, k.holders AS holders, k.amount_flag AS amount_flag,
       w.distance_km AS distance_km, b.siret AS buyer_siret, b.name AS buyer
ORDER BY k.date DESC
LIMIT $limit
"""

BUYERS = """
MATCH (b:Buyer)-[r:BUYS_FROM]->(:Company {id: $id})
RETURN b.siret AS siret, b.name AS name, b.commune AS commune, b.category AS category,
       r.contracts AS contracts, r.total AS total,
       b.location.latitude AS lat, b.location.longitude AS lon
ORDER BY r.total DESC
LIMIT 1000
"""

SITES = """
MATCH (:Company {id: $id})-[:HAS_SITE]->(s:Site)
RETURN s.id AS id, s.name AS name, s.commune AS commune, s.dept AS dept,
       s.contracts AS contracts, s.total AS total,
       s.location.latitude AS lat, s.location.longitude AS lon
ORDER BY s.total DESC
LIMIT 1000
"""

CO_WINNERS = """
MATCH (c:Company {id: $id})-[:WON]->(k:Contract)<-[:WON]-(o:Company)
RETURN o.id AS id, o.name AS name, o.commune AS commune, count(k) AS together
ORDER BY together DESC
LIMIT 10
"""

# Graph Analytics writes these under a name chosen at run time, so the property key is a parameter.
PAGERANK_RANK = """
MATCH (o:Company) WHERE o[$prop] IS NOT NULL
RETURN count(o) AS ranked, sum(CASE WHEN o[$prop] > $pr THEN 1 ELSE 0 END) + 1 AS rank
"""

COMMUNITY_PEERS = """
MATCH (o:Company) WHERE o[$cprop] = $community
WITH count(o) AS size, collect(o) AS members
UNWIND members AS o
WITH size, o WHERE o.id <> $id
RETURN size, o.id AS id, o.name AS name, o.commune AS commune, o[$pprop] AS pagerank
ORDER BY pagerank DESC
LIMIT 10
"""

# ---------- directors and BODACC events (procurement-graph directors-bodacc layer) ----------
# Directors are (:Person) or (:Company) nodes; both use DIRECTS. Empty lists until that layer is loaded.
DIRECTORS = """
MATCH (d)-[r:DIRECTS]->(c:Company {id: $id})
OPTIONAL MATCH (d)-[:DIRECTS]->(o:Company) WHERE o <> c
WITH d, r, collect(DISTINCT o {.id, .name}) AS others
RETURN CASE WHEN d:Person THEN 'person' ELSE 'company' END AS kind, d.id AS id,
       coalesce(d.name, trim(coalesce(d.first_names, '') + ' ' + coalesce(d.last_name, ''))) AS name,
       d.birth AS birth, r.role AS role, size(others) AS other_count, others[..8] AS others
ORDER BY other_count DESC, name
LIMIT 100
"""

DIRECTED = """
MATCH (:Company {id: $id})-[r:DIRECTS]->(o:Company)
RETURN o.id AS id, o.name AS name, o.commune AS commune, r.role AS role
LIMIT 50
"""

EVENTS = """
MATCH (:Company {id: $id})-[:HAD_EVENT]->(e:Event)
RETURN e.id AS id, e.family AS family, e.type AS type, toString(e.date) AS date,
       e.tribunal AS tribunal, e.summary AS summary
ORDER BY date DESC
LIMIT 100
"""

TRANSFERS = """
MATCH (c:Company {id: $id})-[s:SOLD_BUSINESS_TO]-(o:Company)
RETURN CASE WHEN startNode(s) = c THEN 'sold to' ELSE 'bought from' END AS direction,
       o.id AS id, o.name AS name, toString(s.date) AS date
ORDER BY date DESC
LIMIT 50
"""
