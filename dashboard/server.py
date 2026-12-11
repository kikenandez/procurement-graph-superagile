"""Company dashboard: a small read-only web app over the procurement graph in Neo4j Aura.

Usage:
    export NEO4J_URI=neo4j+s://xxxx.databases.neo4j.io NEO4J_USER=neo4j NEO4J_PASSWORD=...
    python3 server.py            # http://127.0.0.1:8010
    PORT=8020 python3 server.py  # another port

Credentials come from the environment only; nothing is written to disk.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import threading
import time
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import chat
import metrics
import queries

log = logging.getLogger("dashboard")
STATIC = Path(__file__).parent / "static"
MAX_CONTRACTS = 20000
SEARCH_LIMIT = 20
COMPANY_ID = re.compile(r"^[A-Za-z0-9:_\-]{1,64}$")  # SIREN, or ids like HORS-UE:123


PAGERANK_KEYS = ("pagerank", "pageRank", "page_rank", "pr")
COMMUNITY_KEYS = ("community", "communityId", "community_id", "louvain")


def first_key(props: dict, keys: tuple[str, ...]) -> str | None:
    """The first of `keys` that the node actually has (Graph Analytics output names vary)."""
    return next((k for k in keys if props.get(k) is not None), None)


def validate_query(q: str | None) -> str | None:
    """A search needs 2..80 characters after trimming."""
    q = (q or "").strip()
    return q if 2 <= len(q) <= 80 else None


def validate_id(cid: str | None) -> str | None:
    cid = (cid or "").strip()
    return cid if COMPANY_ID.match(cid) else None


class Graph:
    """Thin wrapper over the Neo4j driver; every call is a read transaction."""

    def __init__(self, driver, database: str | None = None):
        self.driver = driver
        self.database = database

    def _read(self, cypher: str, **params) -> list[dict]:
        records, _, _ = self.driver.execute_query(
            cypher, params, database_=self.database, routing_="r")
        return [r.data() for r in records]

    def read_limited(self, cypher: str, max_rows: int, timeout_s: float) -> list[dict]:
        """Run untrusted (LLM-written) Cypher in a READ transaction with a timeout and a row cap.
        The server itself refuses writes in a read transaction; chat.check_read_only is a second fence."""
        from neo4j import READ_ACCESS, unit_of_work

        @unit_of_work(timeout=timeout_s)
        def work(tx):
            result = tx.run(cypher)
            rows = []
            for rec in result:
                rows.append(rec.data())
                if len(rows) >= max_rows:
                    break
            result.consume()
            return rows

        with self.driver.session(database=self.database, default_access_mode=READ_ACCESS) as s:
            return s.execute_read(work)

    def search(self, q: str) -> list[dict]:
        return self._read(queries.SEARCH, q=q, limit=SEARCH_LIMIT)

    def profile(self, cid: str) -> dict | None:
        head = self._read(queries.COMPANY, id=cid)
        if not head:
            return None
        company = head[0]["company"]
        contracts = self._read(queries.CONTRACTS, id=cid, limit=MAX_CONTRACTS)
        buyers = self._read(queries.BUYERS, id=cid)
        out = {
            "company": company,
            "sectors": [s for s in head[0]["sectors"] if s.get("naf")],
            "kpis": metrics.kpis(contracts, buyers),
            "timeline": metrics.timeline(contracts),
            "by_type": metrics.breakdown(contracts, "type"),
            "by_procedure": metrics.breakdown(contracts, "procedure"),
            "by_cpv": metrics.cpv_division(contracts),
            "buyers": buyers,
            "sites": self._read(queries.SITES, id=cid),
            "co_winners": self._read(queries.CO_WINNERS, id=cid),
            "contracts": sorted(contracts, key=lambda c: -(c.get("share") or 0))[:200],
            "truncated": len(contracts) >= MAX_CONTRACTS,
            "graph": self._graph_metrics(cid, company),
            "directors": self._read(queries.DIRECTORS, id=cid),
            "directed": self._read(queries.DIRECTED, id=cid),
            "events": self._read(queries.EVENTS, id=cid),
            "transfers": self._read(queries.TRANSFERS, id=cid),
        }
        return out

    def _graph_metrics(self, cid: str, company: dict) -> dict:
        pprop = first_key(company, PAGERANK_KEYS)
        cprop = first_key(company, COMMUNITY_KEYS)
        g = {"pagerank": company.get(pprop) if pprop else None,
             "community": company.get(cprop) if cprop else None}
        if g["pagerank"] is not None:
            r = self._read(queries.PAGERANK_RANK, prop=pprop, pr=g["pagerank"])[0]
            g.update(rank=r["rank"], ranked=r["ranked"])
        if g["community"] is not None:
            peers = self._read(queries.COMMUNITY_PEERS, cprop=cprop, pprop=pprop or "pagerank",
                               community=g["community"], id=cid)
            g["community_size"] = peers[0]["size"] if peers else 1
            g["peers"] = [{k: p[k] for k in ("id", "name", "commune", "pagerank")} for p in peers]
        return g


CSP = ("default-src 'self'; script-src 'self' https://unpkg.com https://cdn.jsdelivr.net; "
       "style-src 'self' 'unsafe-inline' https://unpkg.com; "
       "img-src 'self' data: https://data.geopf.fr https://*.tile.openstreetmap.org https://tile.openstreetmap.org https://unpkg.com; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
MAX_BODY = 4096
# Public deploys: a global cap on chat questions per rolling hour, so nobody can drain the LLM credit
# or hammer the database. Global, not per IP: forwarded IPs can be spoofed. 0 turns the cap off.
CHAT_PER_HOUR = int(os.environ.get("CHAT_PER_HOUR", "60"))
_chat_times: list[float] = []
_chat_lock = threading.Lock()


def chat_allowed(now: float | None = None) -> bool:
    if CHAT_PER_HOUR <= 0:
        return True
    now = time.monotonic() if now is None else now
    with _chat_lock:
        _chat_times[:] = [t for t in _chat_times if now - t < 3600]
        if len(_chat_times) >= CHAT_PER_HOUR:
            return False
        _chat_times.append(now)
        return True
DB_MISSING = "Database not configured: set NEO4J_URI, NEO4J_USER and NEO4J_PASSWORD."


class Handler(SimpleHTTPRequestHandler):
    graph: Graph | None = None
    llm_config: chat.LLMConfig | None = None

    def __init__(self, *a, **kw):
        super().__init__(*a, directory=str(STATIC), **kw)

    def end_headers(self):
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        super().end_headers()

    def list_directory(self, path):  # no directory listings
        self.send_error(HTTPStatus.NOT_FOUND)

    def log_message(self, fmt, *args):
        log.info("%s - %s", self.address_string(), fmt % args)

    def do_GET(self):
        url = urlparse(self.path)
        if not url.path.startswith("/api/"):
            return super().do_GET()
        params = {k: v[0] for k, v in parse_qs(url.query).items()}
        if self.graph is None and url.path != "/api/chat/config":
            return self._json({"error": DB_MISSING}, HTTPStatus.SERVICE_UNAVAILABLE)
        try:
            if url.path == "/api/search":
                q = validate_query(params.get("q"))
                if q is None:
                    return self._json({"error": "Type 2 to 80 characters."}, HTTPStatus.BAD_REQUEST)
                return self._json({"results": self.graph.search(q)})
            if url.path == "/api/chat/config":
                return self._json(self.llm_config.public())
            if url.path == "/api/company":
                cid = validate_id(params.get("id"))
                if cid is None:
                    return self._json({"error": "Invalid company id."}, HTTPStatus.BAD_REQUEST)
                data = self.graph.profile(cid)
                if data is None:
                    return self._json({"error": f"No company with id {cid}."}, HTTPStatus.NOT_FOUND)
                return self._json(data)
            return self._json({"error": "Unknown endpoint."}, HTTPStatus.NOT_FOUND)
        except Exception:  # surface a clean message, keep details in the server log
            log.exception("request failed: %s", self.path)
            return self._json({"error": "Database query failed; see the server log."},
                              HTTPStatus.BAD_GATEWAY)

    def do_POST(self):
        if urlparse(self.path).path != "/api/chat":
            return self._json({"error": "Unknown endpoint."}, HTTPStatus.NOT_FOUND)
        if self.graph is None:
            return self._json({"error": DB_MISSING}, HTTPStatus.SERVICE_UNAVAILABLE)
        if not self._same_origin():
            return self._json({"error": "Cross-origin request refused."}, HTTPStatus.FORBIDDEN)
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 < length <= MAX_BODY:
            return self._json({"error": "Request body missing or too large."}, HTTPStatus.BAD_REQUEST)
        try:
            body = json.loads(self.rfile.read(length))
            question = str(body.get("question", "")).strip()
        except (ValueError, AttributeError):
            return self._json({"error": "Body must be JSON."}, HTTPStatus.BAD_REQUEST)
        if not 3 <= len(question) <= 500:
            return self._json({"error": "Ask a question of 3 to 500 characters."}, HTTPStatus.BAD_REQUEST)
        company = None
        cid = validate_id(body.get("company_id"))
        if cid:
            company = {"id": cid, "name": str(body.get("company_name") or "")[:200]}
        if not chat_allowed():
            return self._json({"error": "Too many questions this hour; try again later."},
                              HTTPStatus.TOO_MANY_REQUESTS)
        try:
            return self._json(chat.answer(self.llm_config, self.graph, question, company))
        except chat.ChatError as e:
            return self._json({"error": str(e)}, HTTPStatus.UNPROCESSABLE_ENTITY)
        except Exception:
            log.exception("chat failed")
            return self._json({"error": "Chat failed; see the server log."}, HTTPStatus.BAD_GATEWAY)

    def _same_origin(self) -> bool:
        """Block other web pages from driving the chat through the user's browser."""
        origin = self.headers.get("Origin")
        if origin is None:
            return True  # curl and other non-browser clients
        return urlparse(origin).netloc == self.headers.get("Host")

    def _json(self, payload, status=HTTPStatus.OK):
        body = json.dumps(payload, default=str, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("neo4j").setLevel(logging.WARNING)
    # Start even when the database is missing or unreachable, so hosted deploys pass their health
    # check and the page can say what is wrong instead of the process exiting.
    driver = None
    missing = [k for k in ("NEO4J_URI", "NEO4J_PASSWORD") if not os.environ.get(k, "").strip()]
    if missing:
        log.error("%s (missing: %s)", DB_MISSING, ", ".join(missing))
    else:
        from neo4j import GraphDatabase

        try:
            driver = GraphDatabase.driver(
                os.environ["NEO4J_URI"].strip(),
                auth=(os.environ.get("NEO4J_USER", "neo4j").strip(), os.environ["NEO4J_PASSWORD"].strip()))  # pasted values often carry a newline
            driver.verify_connectivity()
        except Exception:
            log.exception("Neo4j not reachable yet; queries will retry on each request")
        if driver is not None:
            Handler.graph = Graph(driver, os.environ.get("NEO4J_DATABASE") or None)
    Handler.llm_config = chat.LLMConfig.from_env()
    log.info("Chat LLM: %s", Handler.llm_config.public())
    host, port = os.environ.get("HOST", "127.0.0.1"), int(os.environ.get("PORT", "8010"))
    srv = ThreadingHTTPServer((host, port), Handler)
    log.info("Dashboard on http://%s:%d", host, port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if driver is not None:
            driver.close()


if __name__ == "__main__":
    main()
