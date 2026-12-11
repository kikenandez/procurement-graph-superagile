"""Step 2: company directors from API Recherche d'entreprises (free, no account).

Usage:  python3 enrich_directors.py [out/] [--top 3000]
Target set: the top-N suppliers with a SIREN, ranked by awarded amount, plus Colas France.
Raw JSON is cached in out/cache/rne/<siren>.json, so reruns cost no API calls.
Writes: persons.csv, directs_person.csv, directs_company.csv, company_extra.csv (all in out/).

People are matched on normalised last name + first names + birth month (or year): two homonyms born
the same month merge, and one person spelt two ways splits. Shareholders are not public.
Statutory auditors (commissaires aux comptes) are not directors: they are counted, not linked.
"""
import argparse, csv, os, time
from concurrent.futures import ThreadPoolExecutor

from enrich_common import RateLimiter, get_json, norm, read_cache, target_sirens, write_cache

API = "https://recherche-entreprises.api.gouv.fr/search?q={}&page=1&per_page=1"

ap = argparse.ArgumentParser()
ap.add_argument("out", nargs="?", default="out")
ap.add_argument("--top", type=int, default=3000)
ap.add_argument("--rate", type=float, default=6.0, help="requests per second (API limit is 7)")
a = ap.parse_args()
cache = os.path.join(a.out, "cache", "rne")
limiter = RateLimiter(a.rate)


def fetch(siren):
    path = os.path.join(cache, f"{siren}.json")
    hit = read_cache(path)
    if hit is not None:
        return siren, hit, None, True
    data, err = get_json(API.format(siren), limiter)
    if err:
        return siren, None, err, False
    match = next((r for r in data.get("results", []) if r.get("siren") == siren), None)
    write_cache(path, match or {})  # {} = not found, cached too
    return siren, match or {}, None, False


def birth(d):
    return d.get("date_de_naissance") or d.get("annee_de_naissance") or ""


def is_auditor(role):
    return "commissaire aux comptes" in (role or "").lower()


t0 = time.time()
sirens = target_sirens(a.out, a.top)
print(f"target companies: {len(sirens)}")
with ThreadPoolExecutor(max_workers=16) as ex:
    results = list(ex.map(fetch, sirens))

persons, d_person, d_company, extra = {}, set(), set(), []
errors, not_found, cached, auditors = [], 0, 0, 0
for siren, r, err, from_cache in results:
    cached += from_cache
    if err:
        errors.append((siren, err)); continue
    if not r:
        not_found += 1; continue
    siege = r.get("siege") or {}
    comp = r.get("complements") or {}
    extra.append({
        "company_id": siren,
        "legal_name": r.get("nom_raison_sociale") or r.get("nom_complet"),
        "head_office_name": siege.get("nom_commercial") or (siege.get("liste_enseignes") or [None])[0]
                            or r.get("nom_complet"),
        "nature_juridique": r.get("nature_juridique"),
        "date_creation": r.get("date_creation"),
        "etat_administratif": r.get("etat_administratif"),
        "public_entity": bool(comp.get("est_service_public") or comp.get("est_administration")
                              or comp.get("collectivite_territoriale")),
    })
    for d in r.get("dirigeants") or []:
        role = d.get("qualite") or ""
        if d.get("type_dirigeant") == "personne physique":
            pid = "|".join([norm(d.get("nom")), norm(d.get("prenoms")), birth(d)])
            persons.setdefault(pid, {"person_id": pid, "last_name": d.get("nom"), "first_names": d.get("prenoms"),
                                     "birth": birth(d), "nationality": d.get("nationalite")})
            d_person.add((pid, siren, role))
        elif is_auditor(role):
            auditors += 1
        elif d.get("siren"):
            d_company.add((d["siren"], d.get("denomination"), siren, role))


def write(name, header, rows):
    with open(os.path.join(a.out, name), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"{name}: {len(rows)} rows")


write("persons.csv", ["person_id", "last_name", "first_names", "birth", "nationality"],
      [list(p.values()) for p in persons.values()])
write("directs_person.csv", ["person_id", "company_id", "role"], sorted(d_person))
write("directs_company.csv", ["director_siren", "director_name", "company_id", "role"], sorted(d_company))
write("company_extra.csv", list(extra[0].keys()) if extra else ["company_id"], [list(e.values()) for e in extra])

per_person = {}
for pid, siren, _ in d_person:
    per_person.setdefault(pid, set()).add(siren)
multi = sum(1 for s in per_person.values() if len(s) >= 2)
print(f"API calls: {len(sirens) - cached}, from cache: {cached}, not found: {not_found}, errors: {len(errors)}")
print(f"people directing 2+ target companies: {multi}; auditor mandates skipped: {auditors}")
for siren, err in errors[:10]:
    print("  error", siren, err)
print(f"time: {time.time() - t0:.0f} s")
