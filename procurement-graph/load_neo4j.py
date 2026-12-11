"""Load the CSVs from build_csvs.py into Neo4j Aura (option B, instead of the Import UI).

Usage:  pip install neo4j
        export NEO4J_URI=neo4j+s://xxxx.databases.neo4j.io NEO4J_USER=neo4j NEO4J_PASSWORD=...
        python3 load_neo4j.py out/                 # everything
        python3 load_neo4j.py out/ --only-sites      # add (:Site) nodes to an already loaded graph
        python3 load_neo4j.py out/ --only-directors  # add people and corporate directors (enrich_directors.py)
        python3 load_neo4j.py out/ --only-bodacc     # add BODACC events and business sales (enrich_bodacc.py)
A full load also adds directors and events when their CSVs exist.
"""
import csv, os, sys
from neo4j import GraphDatabase

args = [x for x in sys.argv[1:] if not x.startswith("--")]
FLAGS = {x for x in sys.argv[1:] if x.startswith("--")}
ONLY = {"--only-sites": "sites", "--only-directors": "directors", "--only-bodacc": "bodacc"}
unknown = FLAGS - set(ONLY)
if unknown:
    sys.exit(f"unknown option(s): {', '.join(sorted(unknown))}")
PARTS = {ONLY[f] for f in FLAGS}  # empty = full load
d = args[0] if args else "out"
drv = GraphDatabase.driver(os.environ["NEO4J_URI"],
                           auth=(os.environ.get("NEO4J_USER", "neo4j"), os.environ["NEO4J_PASSWORD"]))

def rows(name):
    with open(os.path.join(d, name), newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            yield {k: (v if v != "" else None) for k, v in r.items()}

def batched(it, n=5000):
    b = []
    for x in it:
        b.append(x)
        if len(b) == n:
            yield b; b = []
    if b:
        yield b

SCHEMA = [
    "CREATE CONSTRAINT buyer_id IF NOT EXISTS FOR (b:Buyer) REQUIRE b.siret IS UNIQUE",
    "CREATE CONSTRAINT company_id IF NOT EXISTS FOR (c:Company) REQUIRE c.id IS UNIQUE",
    "CREATE CONSTRAINT contract_id IF NOT EXISTS FOR (k:Contract) REQUIRE k.id IS UNIQUE",
    "CREATE CONSTRAINT sector_id IF NOT EXISTS FOR (s:Sector) REQUIRE s.naf IS UNIQUE",
    "CREATE CONSTRAINT site_id IF NOT EXISTS FOR (s:Site) REQUIRE s.id IS UNIQUE",
    "CREATE CONSTRAINT person_id IF NOT EXISTS FOR (p:Person) REQUIRE p.id IS UNIQUE",
    "CREATE CONSTRAINT event_id IF NOT EXISTS FOR (e:Event) REQUIRE e.id IS UNIQUE",
]
LOADS = [
    ("sectors.csv", "UNWIND $rows AS r MERGE (s:Sector {naf: r.naf}) SET s.label = r.label"),
    ("buyers.csv", """UNWIND $rows AS r MERGE (b:Buyer {siret: r.buyer_siret})
        SET b.name = r.name, b.category = r.category, b.commune = r.commune, b.dept = r.dept,
            b.population = toInteger(r.population),
            b.location = CASE WHEN r.lat IS NULL THEN null ELSE point({latitude: toFloat(r.lat), longitude: toFloat(r.lon)}) END"""),
    ("companies.csv", """UNWIND $rows AS r MERGE (c:Company {id: r.company_id})
        SET c.name = r.name, c.size = r.size_category, c.commune = r.commune, c.dept = r.dept,
            c.region = r.region, c.establishments = toInteger(r.establishments),
            c.location = CASE WHEN r.lat IS NULL THEN null ELSE point({latitude: toFloat(r.lat), longitude: toFloat(r.lon)}) END
        WITH c, r WHERE r.naf IS NOT NULL
        MATCH (s:Sector {naf: r.naf}) MERGE (c)-[:IN_SECTOR]->(s)"""),
    ("contracts.csv", """UNWIND $rows AS r MERGE (k:Contract {id: r.contract_id})
        SET k.object = r.object, k.type = r.type, k.cpv = r.cpv, k.procedure = r.procedure,
            k.date = date(r.date), k.months = toInteger(r.months), k.amount = toFloat(r.amount),
            k.amount_flag = r.amount_flag, k.offers = toInteger(r.offers), k.holders = toInteger(r.holders)
        WITH k, r MATCH (b:Buyer {siret: r.buyer_siret}) MERGE (b)-[:AWARDED]->(k)"""),
    ("won.csv", """UNWIND $rows AS r MATCH (c:Company {id: r.company_id}) MATCH (k:Contract {id: r.contract_id})
        MERGE (c)-[w:WON]->(k) SET w.distance_km = toInteger(r.distance_km)"""),
]
# Establishments: (:Company)-[:HAS_SITE]->(:Site). Needs the Company nodes to exist.
SITES = ("sites.csv", """UNWIND $rows AS r MERGE (s:Site {id: r.site_id})
    SET s.name = r.name, s.commune = r.commune, s.dept = r.dept, s.region = r.region,
        s.contracts = toInteger(r.contracts), s.total = toFloat(r.total),
        s.location = CASE WHEN r.lat IS NULL THEN null ELSE point({latitude: toFloat(r.lat), longitude: toFloat(r.lon)}) END
    WITH s, r MATCH (c:Company {id: r.company_id}) MERGE (c)-[:HAS_SITE]->(s)""")

# Company register details (enrich_directors.py; accounts_filed added by enrich_bodacc.py).
EXTRA = ("company_extra.csv", """UNWIND $rows AS r MATCH (c:Company {id: r.company_id})
    SET c.legal_name = r.legal_name, c.head_office_name = r.head_office_name,
        c.nature_juridique = r.nature_juridique, c.created = date(r.date_creation),
        c.active = (r.etat_administratif = 'A'), c.public_entity = (r.public_entity = 'True'),
        c.accounts_filed = toInteger(r.accounts_filed)""")
# Directors (enrich_directors.py). A corporate director outside the procurement graph becomes :ExternalCompany.
DIRECTORS = [
    ("persons.csv", """UNWIND $rows AS r MERGE (p:Person {id: r.person_id})
        SET p.last_name = r.last_name, p.first_names = r.first_names, p.birth = r.birth, p.nationality = r.nationality"""),
    ("directs_person.csv", """UNWIND $rows AS r MATCH (p:Person {id: r.person_id}) MATCH (c:Company {id: r.company_id})
        MERGE (p)-[:DIRECTS {role: coalesce(r.role, '')}]->(c)"""),
    ("directs_company.csv", """UNWIND $rows AS r
        MERGE (d:Company {id: r.director_siren}) ON CREATE SET d:ExternalCompany, d.name = r.director_name
        WITH d, r MATCH (c:Company {id: r.company_id})
        MERGE (d)-[:DIRECTS {role: coalesce(r.role, '')}]->(c)"""),
    EXTRA,
]
# BODACC (enrich_bodacc.py). Sale counterparts outside the graph become :ExternalCompany.
BODACC = [
    ("events.csv", """UNWIND $rows AS r MERGE (e:Event {id: r.event_id})
        SET e.family = r.family, e.type = r.type, e.date = date(r.date), e.tribunal = r.tribunal,
            e.summary = r.summary, e.url = r.url
        WITH e, r MATCH (c:Company {id: r.company_id}) MERGE (c)-[:HAD_EVENT]->(e)"""),
    ("sold_to.csv", """UNWIND $rows AS r
        MERGE (s:Company {id: r.seller_id}) ON CREATE SET s:ExternalCompany, s.name = r.seller_name
        MERGE (b:Company {id: r.buyer_id}) ON CREATE SET b:ExternalCompany, b.name = r.buyer_name
        MERGE (s)-[t:SOLD_BUSINESS_TO {event_id: r.event_id}]->(b) SET t.date = date(r.date)"""),
    EXTRA,
]

# Derived buyer->company edge: easier to read in Bloom and to feed Graph Analytics.
DERIVED = """MATCH (b:Buyer)-[:AWARDED]->(k:Contract)<-[:WON]-(c:Company)
WITH b, c, count(k) AS n, sum(coalesce(k.amount, 0) / k.holders) AS total
MERGE (b)-[r:BUYS_FROM]->(c) SET r.contracts = n, r.total = total"""

with drv.session() as s:
    for q in SCHEMA:
        s.run(q).consume()
    if PARTS:
        steps = ([SITES] if "sites" in PARTS else []) + (DIRECTORS if "directors" in PARTS else []) \
            + (BODACC if "bodacc" in PARTS else [])
    else:  # full load; optional layers only when their CSVs exist
        steps = LOADS + [SITES] + [x for x in DIRECTORS + BODACC if os.path.exists(os.path.join(d, x[0]))]
    done = set()
    for name, q in steps:
        if name in done:
            continue
        done.add(name)
        n = 0
        for b in batched(rows(name)):
            s.run(q, rows=b).consume(); n += len(b)
        print(f"{name}: {n}")
    if not PARTS:
        s.run(DERIVED).consume()
        print("BUYS_FROM built")
drv.close()
