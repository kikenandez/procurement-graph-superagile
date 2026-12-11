# Company dashboard

A small read-only web app over the procurement graph in Neo4j Aura. Pick a company by name or SIREN and see:

- **Header**: SIREN, commune, size, NAF sector, legal form and status (when loaded), PageRank rank and community.
- **KPIs**: total won (amount split between co-holders), contracts, buyers, top-buyer share, single-bid wins, average bids, average winner-to-buyer distance. Tiles turn amber when the top buyer is over 50% or single-bid wins are over 30%.
- **Charts**: amount won per month, top 10 buyers.
- **Map**: company sites (blue), buyers (orange, sized by amount), lines from the head office to buyers. Plan IGN tiles, OSM as an alternative.
- **What it sells**: CPV divisions, contract types, procedures.
- **Graph neighbours**: companies that co-hold its contracts, peers in its Louvain community.
- **Directors and BODACC events**: directors (people or holding companies) and what else they direct, legal events, business transfers. These show "not loaded yet" until the directors/BODACC layer is in the database.
- **Largest contracts** table, with a single-bid filter.
- **Ask the graph**: a chat panel. Your question becomes one read-only Cypher query; you see the query, the rows and a short answer.

Deep link to a company: `http://127.0.0.1:8010/#<SIREN>`.

## Run

```bash
cd dashboard
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
export NEO4J_URI=neo4j+s://xxxx.databases.neo4j.io NEO4J_USER=neo4j NEO4J_PASSWORD=...   # your Aura instance
.venv/bin/python server.py      # http://127.0.0.1:8010  (PORT=... to change)
```

Credentials are read from the environment only and never written to disk. The server listens on 127.0.0.1 only.

## Chat LLM

Default: a local Ollama model, free, and nothing leaves your machine.

```bash
ollama pull qwen2.5-coder:7b       # default; qwen2.5-coder:32b writes better Cypher but is slower
ollama serve                       # if it is not already running
LLM_MODEL=qwen2.5-coder:32b .venv/bin/python server.py   # to use another local model
```

Other OpenAI-compatible providers plug in with env vars:

| Provider | Settings |
|---|---|
| Ollama (default) | `LLM_PROVIDER=ollama`, optional `LLM_MODEL` |
| Mistral (used on Render) | `LLM_PROVIDER=mistral MISTRAL_API_KEY=...` (model `mistral-small-latest`; needs a plan or credits that include API calls) |
| DeepSeek | `LLM_PROVIDER=deepseek DEEPSEEK_API_KEY=...` (model `deepseek-chat`) |
| OpenAI | `LLM_PROVIDER=openai LLM_API_KEY=...` |
| Anything else | `LLM_PROVIDER=custom LLM_BASE_URL=http://host/v1 LLM_MODEL=... [LLM_API_KEY=...]` |

With a hosted provider, your question, the generated query and up to 40 result rows are sent to that provider.

## Security

- All dashboard queries are fixed, parameterised Cypher; ids and search text are validated.
- Chat queries are untrusted: they run in a **read** transaction (Neo4j refuses writes there), after a guard that rejects write or admin clauses, procedure calls and multiple statements, with a 15 s timeout and a 200-row cap.
- `/api/chat` refuses cross-origin browser requests, bodies over 4 KB and questions over 500 characters.
- Responses carry a Content-Security-Policy (scripts only from self, unpkg and jsdelivr, with SRI on the CDN files), `nosniff` and no directory listings.
- For more safety on Aura, create a database user with the `reader` role and use it here.

## Tests

```bash
.venv/bin/pip install pytest && .venv/bin/python -m pytest -q tests
```

Tests cover the metrics, input validation and the read-only guard; they need no database or LLM.
To try the app without Aura, load `procurement-graph/out/` into a local Neo4j (`docker run -p 127.0.0.1:7688:7687 -e NEO4J_AUTH=neo4j/<pw> neo4j:5`, then `procurement-graph/load_neo4j.py`).

**Chat cap:** on a public deploy, `CHAT_PER_HOUR` (default 60, `0` = off) caps chat questions per rolling hour across all visitors, so the LLM credit and the database can't be drained.
