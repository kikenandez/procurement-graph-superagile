"""Step 3: legal events from BODACC open data (annonces-commerciales, Explore API v2.1, no key).

Usage:  python3 enrich_bodacc.py [out/] [--top 3000] [--since 2015-01-01]
Same target set as enrich_directors.py. Queries go in batches of SIRENs; raw responses are cached in
out/cache/bodacc/. Writes events.csv and sold_to.csv, and adds accounts_filed to company_extra.csv.

Kept families: creation, immatriculation, modification, vente (sales), collective (insolvency), radiation.
Annual-accounts filings (dpc) are only counted per company.
"""
import argparse, csv, hashlib, json, os, re, time, urllib.parse
from collections import Counter

from enrich_common import RateLimiter, get_json, read_cache, target_sirens, write_cache

API = ("https://bodacc-datadila.opendatasoft.com/api/explore/v2.1/catalog/datasets/"
       "annonces-commerciales/exports/json?")
FAMILIES = ("creation", "immatriculation", "modification", "vente", "collective", "radiation")
FIELDS = ("id,registre,familleavis,familleavis_lib,typeavis,typeavis_lib,dateparution,tribunal,commercant,"
          "listepersonnes,listeprecedentproprietaire,jugement,acte,modificationsgenerales,url_complete")

ap = argparse.ArgumentParser()
ap.add_argument("out", nargs="?", default="out")
ap.add_argument("--top", type=int, default=3000)
ap.add_argument("--since", default="2015-01-01")
ap.add_argument("--batch", type=int, default=100)
a = ap.parse_args()
cache = os.path.join(a.out, "cache", "bodacc")
limiter = RateLimiter(2.0)


def query(kind, where, select, sirens):
    key = hashlib.sha1((kind + where).encode()).hexdigest()[:16]
    path = os.path.join(cache, f"{kind}_{key}.json")
    hit = read_cache(path)
    if hit is not None:
        return hit, None, True
    data, err = get_json(API + urllib.parse.urlencode({"where": where, "select": select}), limiter)
    if err is None:
        write_cache(path, data)
    return data, err, False


def parse(v):
    """JSON-in-a-string fields; always returns a dict (notices are not always well-formed)."""
    if isinstance(v, str):
        try:
            v = json.loads(v)
        except ValueError:
            return {}
    return v if isinstance(v, dict) else {}


def g(obj, key):
    return obj.get(key) if isinstance(obj, dict) else None


def siren_of(block):
    """(SIREN, name) of the 'personne' entries in a listepersonnes-style block."""
    p = parse(block).get("personne")
    people = p if isinstance(p, list) else [p] if p else []
    out = []
    for x in people:
        if not isinstance(x, dict):
            continue
        num = g(x.get("numeroImmatriculation"), "numeroIdentification") or ""
        num = re.sub(r"\D", "", num)
        if len(num) == 9:
            name = x.get("denomination") or " ".join(filter(None, [x.get("prenom"), x.get("nom")]))
            out.append((num, " ".join(name.split())))
    return out


def insolvency_type(nature):
    n = (nature or "").lower()
    if "état des créances" in n or "état de collocation" in n:
        return "claims_filing"  # follow-up filing in an ongoing procedure
    for word, t in (("clôture", "cloture"), ("cloture", "cloture"), ("liquidation", "liquidation"),
                    ("plan", "plan"), ("redressement", "redressement"), ("sauvegarde", "sauvegarde")):
        if word in n:
            return t
    return "other"


def summary(r):
    fam = r.get("familleavis")
    j, acte, mod = parse(r.get("jugement")), parse(r.get("acte")), parse(r.get("modificationsgenerales"))
    if fam == "collective":
        text = j.get("nature") or j.get("famille")
    elif fam == "vente":
        text = g(acte.get("vente"), "categorieVente") or acte.get("descriptif")
    elif fam == "modification":
        text = mod.get("descriptif")
    elif fam in ("creation", "immatriculation"):
        text = acte.get("descriptif") or g(acte.get(fam), f"categorie{fam.capitalize()}")
    else:
        text = r.get("familleavis_lib")
    text = " ".join(str(text or r.get("familleavis_lib") or "").split())
    return (r.get("typeavis_lib") + ": " if r.get("typeavis") == "rectificatif" else "") + text[:200]


t0 = time.time()
sirens = target_sirens(a.out, a.top)
targets = set(sirens)
print(f"target companies: {len(sirens)}")
events, sold, dpc, errors, calls = [], set(), Counter(), [], 0
fam_list = ",".join(f"'{f}'" for f in FAMILIES)
for i in range(0, len(sirens), a.batch):
    batch = sirens[i:i + a.batch]
    reg = ",".join(f"'{s}'" for s in batch)
    data, err, hit = query("events", f"registre in ({reg}) and familleavis in ({fam_list}) "
                                     f"and dateparution>=date'{a.since}'", FIELDS, batch)
    calls += not hit
    if err:
        errors.append((i, "events", err))
    for r in data or []:
        regs = {re.sub(r"\D", "", x) for x in r.get("registre") or []} & targets
        fam = r.get("familleavis")
        etype = insolvency_type(parse(r.get("jugement")).get("nature")) if fam == "collective" else \
            (r.get("typeavis") or "annonce")
        for s in sorted(regs):
            events.append([r["id"], s, fam, etype, r.get("dateparution"), " ".join((r.get("tribunal") or "").split()),
                           summary(r), r.get("url_complete")])
        if fam == "vente":
            for seller, s_name in siren_of(r.get("listeprecedentproprietaire")):
                for buyer, b_name in siren_of(r.get("listepersonnes")):
                    if seller != buyer and (seller in targets or buyer in targets):
                        sold.add((seller, s_name, buyer, b_name, r.get("dateparution"), r["id"]))
    data, err, hit = query("dpc", f"registre in ({reg}) and familleavis='dpc'", "registre", batch)
    calls += not hit
    if err:
        errors.append((i, "dpc", err))
    for r in data or []:
        for s in {re.sub(r"\D", "", x) for x in r.get("registre") or []} & set(batch):
            dpc[s] += 1
    print(f"  {min(i + a.batch, len(sirens))}/{len(sirens)} companies, {len(events)} events", flush=True)


def write(name, header, rows):
    with open(os.path.join(a.out, name), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    print(f"{name}: {len(rows)} rows")


write("events.csv", ["event_id", "company_id", "family", "type", "date", "tribunal", "summary", "url"], events)
write("sold_to.csv", ["seller_id", "seller_name", "buyer_id", "buyer_name", "date", "event_id"], sorted(sold))

extra_path = os.path.join(a.out, "company_extra.csv")
if os.path.exists(extra_path):
    with open(extra_path, newline="", encoding="utf-8") as f:
        extra = list(csv.DictReader(f))
    for e in extra:
        e["accounts_filed"] = dpc.get(e["company_id"], 0)
    write("company_extra.csv", list(extra[0].keys()), [list(e.values()) for e in extra])
else:
    print("company_extra.csv not found: run enrich_directors.py first to store accounts_filed")

fam = Counter(e[2] for e in events)
pcl = {e[1] for e in events if e[2] == "collective"}
print("events by family:", dict(fam.most_common()))
print("insolvency types:", dict(Counter(e[3] for e in events if e[2] == "collective").most_common()))
print(f"target companies with an insolvency notice: {len(pcl)}")
print(f"API calls: {calls}, errors: {len(errors)}, time: {time.time() - t0:.0f} s")
for e in errors[:10]:
    print("  error", e)
