"""Unit tests: no database or LLM needed.  Run:  .venv/bin/python -m pytest -q tests"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import chat  # noqa: E402
import metrics  # noqa: E402
import server  # noqa: E402

ROWS = [
    {"date": "2023-01-15", "share": 100.0, "offers": 1, "distance_km": 10, "type": "Travaux", "cpv": "45233140", "object": "Route"},
    {"date": "2023-03-02", "share": 50.0, "offers": 3, "distance_km": 30, "type": "Services", "cpv": "71000000", "object": "Etude"},
    {"date": None, "share": None, "offers": None, "distance_km": None, "type": None, "cpv": None, "object": None},
]
BUYERS = [{"total": 120.0}, {"total": 30.0}]


def test_kpis():
    k = metrics.kpis(ROWS, BUYERS)
    assert k["contracts"] == 3 and k["total"] == 150.0 and k["buyers"] == 2
    assert k["single_bid"] == 1 and k["single_bid_amount"] == 100.0 and k["single_bid_known"] == 2
    assert k["avg_offers"] == 2.0 and k["avg_distance_km"] == 20.0
    assert k["top_buyer_share"] == 0.8
    assert (k["first"], k["last"]) == ("2023-01-15", "2023-03-02")


def test_kpis_empty():
    k = metrics.kpis([], [])
    assert k["total"] == 0 and k["avg_contract"] is None and k["top_buyer_share"] is None


def test_timeline_fills_gaps():
    t = metrics.timeline(ROWS)
    assert [r["month"] for r in t] == ["2023-01", "2023-02", "2023-03"]
    assert t[1]["contracts"] == 0 and t[0]["amount"] == 100.0


def test_timeline_crosses_year():
    t = metrics.timeline([{"date": "2023-12-01", "share": 1}, {"date": "2024-01-01", "share": 1}])
    assert [r["month"] for r in t] == ["2023-12", "2024-01"]


def test_breakdown_folds_other():
    rows = [{"type": f"t{i}", "share": i} for i in range(12)]
    b = metrics.breakdown(rows, "type", top=3)
    assert [r["key"] for r in b] == ["t11", "t10", "t9", "Other"]
    assert b[-1]["contracts"] == 9


def test_cpv_division():
    keys = [r["key"] for r in metrics.cpv_division(ROWS)]
    assert keys == ["45", "71", "Unknown"]


@pytest.mark.parametrize("q", ["a", "", None, "x" * 81])
def test_validate_query_rejects(q):
    assert server.validate_query(q) is None


def test_validate_id():
    assert server.validate_id(" 398762211 ") == "398762211"
    assert server.validate_id("HORS-UE:52105692028") == "HORS-UE:52105692028"
    assert server.validate_id("1' OR 1=1") is None


def test_first_key():
    assert server.first_key({"pageRank": 2.0}, server.PAGERANK_KEYS) == "pageRank"
    assert server.first_key({"pagerank": None}, server.PAGERANK_KEYS) is None


# ---------- chat guard ----------
SAFE = [
    "MATCH (c:Company) RETURN c.name LIMIT 5",
    "MATCH (c:Company) WHERE c.name CONTAINS 'SET DELETE' RETURN c.name",  # keywords inside a string
    "MATCH (c:Company) CALL { WITH c MATCH (c)-[:WON]->(k) RETURN count(k) AS n } RETURN c.name, n",
    "MATCH (c:Company) RETURN c.name; ",
    "MATCH (c:Company) WHERE c.id STARTS WITH '39' RETURN c.name",
    "MATCH (c:Company) // create nothing\nRETURN c.name",
]
UNSAFE = [
    "CREATE (n:X) RETURN n",
    "MATCH (n) DETACH DELETE n RETURN 1",
    "MATCH (c:Company) SET c.x = 1 RETURN c",
    "MERGE (n:X {id: 1}) RETURN n",
    "MATCH (c) REMOVE c.name RETURN c",
    "LOAD CSV FROM 'http://x' AS r RETURN r",
    "CALL db.labels() YIELD label RETURN label",
    "CALL apoc.cypher.runWrite('CREATE (n)', {}) YIELD value RETURN value",
    "MATCH (n) RETURN n; MATCH (m) DELETE m",
    "MATCH (n) FOREACH (x IN [1] | CREATE (:Y)) RETURN n",
    "MATCH (n) RETURN n CALL { CREATE (:Z) } IN TRANSACTIONS",
    "USE system SHOW USERS RETURN 1",
    "SHOW USERS YIELD user RETURN user",
    "SHOW SETTINGS YIELD name, value RETURN name, value",
    "MATCH (n) WITH n",  # no RETURN
    "",
]


@pytest.mark.parametrize("q", SAFE)
def test_guard_allows_reads(q):
    assert chat.check_read_only(q)


@pytest.mark.parametrize("q", UNSAFE)
def test_guard_blocks_writes(q):
    with pytest.raises(chat.ChatError):
        chat.check_read_only(q)


def test_extract_cypher():
    text = "Here you go:\n```cypher\nMATCH (n) RETURN n LIMIT 1;\n```\nHope it helps"
    assert chat.extract_cypher(text) == "MATCH (n) RETURN n LIMIT 1"
    assert chat.extract_cypher("MATCH (n) RETURN n") == "MATCH (n) RETURN n"


def test_llm_config_defaults(monkeypatch):
    for k in ("LLM_PROVIDER", "LLM_MODEL", "LLM_BASE_URL", "LLM_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    c = chat.LLMConfig.from_env()
    assert c.provider == "ollama" and c.base_url.startswith("http://127.0.0.1:11434")
    assert c.public() == {"provider": "ollama", "model": "qwen2.5-coder:7b", "local": True}
    monkeypatch.setenv("LLM_PROVIDER", "deepseek")
    monkeypatch.setenv("LLM_API_KEY", "secret")
    c = chat.LLMConfig.from_env()
    assert c.model == "deepseek-chat" and "secret" not in str(c.public())


def test_mistral_provider(monkeypatch):
    for k in ("LLM_MODEL", "LLM_BASE_URL", "LLM_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("LLM_PROVIDER", "mistral")
    monkeypatch.setenv("MISTRAL_API_KEY", " k123\n")
    c = chat.LLMConfig.from_env()
    assert c.base_url == "https://api.mistral.ai/v1" and c.model == "mistral-small-latest" and c.api_key == "k123"
    monkeypatch.delenv("MISTRAL_API_KEY")
    with pytest.raises(chat.ChatError, match="Chat is off"):
        chat.llm(chat.LLMConfig.from_env(), [])


class FakeGraph:
    def __init__(self, fail_first=False):
        self.calls, self.fail_first = [], fail_first

    def read_limited(self, cypher, max_rows, timeout_s):
        self.calls.append(cypher)
        if self.fail_first and len(self.calls) == 1:
            raise RuntimeError("syntax error")
        return [{"name": "Colas", "total": 10.0}]


def test_answer_retries_once(monkeypatch):
    replies = iter(["```cypher\nMATCH (c) RETURN c.nme\n```", "MATCH (c:Company) RETURN c.name AS name", "Colas won 10 EUR."])
    monkeypatch.setattr(chat, "llm", lambda cfg, msgs, timeout=120: next(replies))
    g = FakeGraph(fail_first=True)
    out = chat.answer(chat.LLMConfig("ollama", "http://x", "m", None), g, "who?")
    assert len(g.calls) == 2 and out["answer"] == "Colas won 10 EUR." and out["row_count"] == 1


def test_answer_refuses_write(monkeypatch):
    monkeypatch.setattr(chat, "llm", lambda cfg, msgs, timeout=120: "MATCH (n) DETACH DELETE n RETURN 1")
    g = FakeGraph()
    with pytest.raises(chat.ChatError):
        chat.answer(chat.LLMConfig("ollama", "http://x", "m", None), g, "delete all")
    assert g.calls == []


def test_answer_retries_once_on_empty(monkeypatch):
    replies = iter(["MATCH (a)<-[:X]-(b) RETURN a", "MATCH (a)-[:X]->(b) RETURN a", "Found it."])
    monkeypatch.setattr(chat, "llm", lambda cfg, msgs, timeout=120: next(replies))

    class EmptyFirst(FakeGraph):
        def read_limited(self, cypher, max_rows, timeout_s):
            self.calls.append(cypher)
            return [] if len(self.calls) == 1 else [{"a": 1}]

    g = EmptyFirst()
    out = chat.answer(chat.LLMConfig("ollama", "http://x", "m", None), g, "q?")
    assert len(g.calls) == 2 and out["row_count"] == 1


def test_chat_rate_limit(monkeypatch):
    monkeypatch.setattr(server, "CHAT_PER_HOUR", 2)
    monkeypatch.setattr(server, "_chat_times", [])
    assert server.chat_allowed(0) and server.chat_allowed(1)
    assert not server.chat_allowed(2)
    assert server.chat_allowed(3700)  # the window rolls over
