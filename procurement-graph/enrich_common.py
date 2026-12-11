"""Shared helpers for the enrichment scripts (directors, BODACC)."""
import json, os, threading, time, unicodedata, urllib.error, urllib.request

import duckdb

KEEP_SIREN = "329338883"  # Colas France: always in the target set
USER_AGENT = "procurement-graph-mvp/0.1 (open-data research)"


def target_sirens(out_dir, top):
    """Top-N companies with a 9-digit SIREN, ranked by awarded amount (contract amount split between holders)."""
    con = duckdb.connect()
    rows = con.execute(f"""
        SELECT w.company_id, sum(coalesce(k.amount, 0) / greatest(k.holders, 1)) AS spend
        FROM read_csv_auto('{os.path.join(out_dir, "won.csv")}', all_varchar=true) w
        JOIN read_csv_auto('{os.path.join(out_dir, "contracts.csv")}', types={{'amount': 'DOUBLE', 'holders': 'INTEGER'}}) k
          ON k.contract_id = w.contract_id
        WHERE regexp_matches(w.company_id, '^[0-9]{{9}}$')
        GROUP BY w.company_id ORDER BY spend DESC, w.company_id LIMIT {int(top)}""").fetchall()
    sirens = [r[0] for r in rows]
    if KEEP_SIREN not in sirens:
        sirens.append(KEEP_SIREN)
    return sirens


def strip_accents(s):
    return "".join(c for c in unicodedata.normalize("NFKD", s or "") if not unicodedata.combining(c))


def norm(s):
    return " ".join(strip_accents(s).upper().replace("-", " ").split())


class RateLimiter:
    """At most `rate` calls per second across threads."""

    def __init__(self, rate):
        self.interval, self.lock, self.next = 1.0 / rate, threading.Lock(), 0.0

    def wait(self):
        with self.lock:
            now = time.monotonic()
            delay = max(0.0, self.next - now)
            self.next = max(now, self.next) + self.interval
        if delay:
            time.sleep(delay)


def get_json(url, limiter, tries=6):
    """GET a JSON URL, backing off on 429/5xx. Returns (data, error)."""
    for attempt in range(tries):
        limiter.wait()
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r), None
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(min(30, 2 ** attempt))
                continue
            return None, f"HTTP {e.code}"
        except (urllib.error.URLError, TimeoutError) as e:
            time.sleep(min(30, 2 ** attempt))
            last = str(e)
    return None, f"gave up after {tries} tries"


def read_cache(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    return None


def write_cache(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, path)
