"""Build Neo4j import CSVs from the consolidated DECP file (public procurement, France).

Usage:  python3 build_csvs.py [--region 76] [--since 2023-01-01] [--src decp.parquet] [--out out/]
--src may be a local path or the data.gouv.fr URL (DuckDB reads it over HTTPS).
Needs: pip install duckdb
"""
import argparse, os, duckdb

URL = ("https://static.data.gouv.fr/resources/donnees-essentielles-de-la-commande-publique-"
       "consolidees-format-tabulaire/11cea8e8-df3e-4ed1-932b-781e2635e432/20261210-051153/decp.parquet")

ap = argparse.ArgumentParser()
ap.add_argument("--region", default="76", help="INSEE region code of the BUYER (76 = Occitanie)")
ap.add_argument("--since", default="2023-01-01")
ap.add_argument("--src", default=URL)
ap.add_argument("--out", default="out")
a = ap.parse_args()
os.makedirs(a.out, exist_ok=True)

con = duckdb.connect()
if a.src.startswith("http"):
    con.execute("INSTALL httpfs; LOAD httpfs;")

# Current version of each contract line (one row per contract x holder), buyer in region, since date.
con.execute(f"""
CREATE TABLE m AS
SELECT *,
  CASE WHEN upper(replace(replace(titulaire_typeIdentifiant,' ','-'),'_','-')) = 'SIRET' AND length(titulaire_id) >= 9
       THEN substr(titulaire_id, 1, 9)
       ELSE coalesce(upper(replace(replace(titulaire_typeIdentifiant,' ','-'),'_','-')), 'ID') || ':' || titulaire_id END AS company_id,
  CASE WHEN upper(replace(replace(titulaire_typeIdentifiant,' ','-'),'_','-')) = 'SIRET'
       THEN titulaire_id
       ELSE coalesce(upper(replace(replace(titulaire_typeIdentifiant,' ','-'),'_','-')), 'ID') || ':' || titulaire_id END AS site_id
FROM read_parquet('{a.src}')
WHERE donneesActuelles
  AND acheteur_region_code = '{a.region}'
  AND dateNotification >= DATE '{a.since}'
  AND acheteur_id IS NOT NULL AND titulaire_id IS NOT NULL
""")

def dump(sql, name):
    path = os.path.join(a.out, name)
    con.execute(f"COPY ({sql}) TO '{path}' (HEADER, DELIMITER ',')")
    n = con.execute(f"SELECT count(*) FROM ({sql})").fetchone()[0]
    print(f"{name}: {n} rows")

dump("""SELECT acheteur_id AS buyer_siret, any_value(acheteur_nom) AS name,
          any_value(acheteur_categorie) AS category, any_value(acheteur_commune_nom) AS commune,
          any_value(acheteur_departement_code) AS dept, any_value(acheteur_population) AS population,
          any_value(acheteur_latitude) AS lat, any_value(acheteur_longitude) AS lon
        FROM m GROUP BY acheteur_id""", "buyers.csv")

dump("""SELECT company_id, mode(titulaire_nom) AS name, any_value(titulaire_categorie) AS size_category,
          any_value(titulaire_activite_code) AS naf, any_value(titulaire_commune_nom) AS commune,
          any_value(titulaire_departement_code) AS dept, any_value(titulaire_region_nom) AS region,
          any_value(titulaire_latitude) AS lat, any_value(titulaire_longitude) AS lon,
          count(DISTINCT titulaire_id) AS establishments
        FROM m GROUP BY company_id""", "companies.csv")

dump("""SELECT DISTINCT titulaire_activite_code AS naf, titulaire_activite_libelle AS label
        FROM m WHERE titulaire_activite_code IS NOT NULL""", "sectors.csv")

dump("""SELECT uid AS contract_id, any_value(objet) AS object, any_value(type) AS type,
          any_value(codeCPV) AS cpv, any_value(procedure) AS procedure,
          any_value(dateNotification) AS date, any_value(dureeMois) AS months,
          any_value(montant_rationalise) AS amount, any_value(montant_anomalie) AS amount_flag,
          any_value(offresRecues) AS offers, count(DISTINCT company_id) AS holders,
          any_value(acheteur_id) AS buyer_siret
        FROM m GROUP BY uid""", "contracts.csv")

dump("""SELECT DISTINCT company_id, uid AS contract_id, titulaire_distance AS distance_km
        FROM m""", "won.csv")
# One row per establishment (holder SIRET). total = sum of full contract values (not split between holders).
dump("""SELECT site_id, any_value(company_id) AS company_id, mode(titulaire_nom) AS name,
          any_value(titulaire_commune_nom) AS commune, any_value(titulaire_departement_code) AS dept,
          any_value(titulaire_region_nom) AS region,
          any_value(titulaire_latitude) AS lat, any_value(titulaire_longitude) AS lon,
          count(DISTINCT uid) AS contracts, round(sum(amount), 2) AS total
        FROM (SELECT DISTINCT site_id, company_id, titulaire_nom, titulaire_commune_nom,
                titulaire_departement_code, titulaire_region_nom, titulaire_latitude, titulaire_longitude,
                uid, montant_rationalise AS amount FROM m)
        GROUP BY site_id""", "sites.csv")
print("done ->", a.out)
