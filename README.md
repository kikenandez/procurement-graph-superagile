# Procurement graph: a 2-hour superAgile build

Who wins French public contracts? This repository turns the French open data on public procurement (DECP, data.gouv.fr) into a **Neo4j graph**, with communities (Louvain), centrality (PageRank), a map of company sites and a small web dashboard with a "ask the graph" chat.

It was built in a 2-hour hackathon by one person working in **intention mode** ("superAgile"): the person set the goal and the limits, and several AI agents (Claude, an OpenAI agent, Mistral) wrote and ran the code.

> **⚠ Disclaimer: a prototype, not a product.**
> This was built in 2 hours as a test. It is far from a completely secure and bug-free app. Before offering anything like it to people who will rely on it, you need at least a proper security review, performance work and a minimum test phase.
> The patterns it surfaces (concentration, single-bid wins, repeat pairs, anomalies) are **leads, not proof** of wrongdoing. The source data has duplicates, missing fields and flagged amounts.

## What's inside

| Folder | What it does |
|---|---|
| `procurement-graph/` | Build CSVs from the DECP parquet (DuckDB), load them into Neo4j, Cypher queries, Leaflet map. Optional enrichment with directors (API Recherche d'entreprises) and legal events (BODACC). See its README. |
| `dashboard/` | Read-only company dashboard + chat (question → read-only Cypher). Runs locally with a free Ollama model, or with a hosted model. See its README. |
| `render.yaml` | Render Blueprint to deploy the dashboard on Render's free tier. |
| `AGENTS.md` | Guide for AI agents: understand the repo, or walk you through rebuilding it step by step. |

## Quick start

```bash
# 1. Build and load the graph (pick your region: INSEE code, 76 = Occitanie)
cd procurement-graph
python3 -m venv .venv && .venv/bin/pip install duckdb neo4j
.venv/bin/python build_csvs.py --region 76 --out out
export NEO4J_URI=neo4j+s://<your-instance>.databases.neo4j.io NEO4J_USER=<user> NEO4J_PASSWORD=<password>
.venv/bin/python load_neo4j.py out/

# 2. Run the dashboard locally
cd ../dashboard
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
ollama pull qwen2.5-coder:7b        # free local chat model
.venv/bin/python server.py          # http://127.0.0.1:8010
```

Communities and centrality: run Louvain and PageRank on the `BUYS_FROM` relationships (Neo4j Aura Graph Analytics).

## Limits to check first

- **Neo4j AuraDB Free** caps the graph size; check the limit in your Aura console. One region fitted on an older account (about 200k nodes / 400k relationships); newer accounts may get a lower cap, so start with one département.
- **Render free** web services sleep after 15 minutes without traffic and take about a minute to wake.
- **Hosted chat models** need a plan or credits that include API calls. A local Ollama model is free.

## Privacy and security rules

- Credentials only from environment variables; never commit them.
- Directors are personal data: keep them out of any public instance or output.
- The chat runs in a read transaction behind a query guard; use a read-only database user when you can.

## Who is behind this

Built by **[AVApmo](https://adp.avapmo.com)**. AVApmo designs and builds solutions and AI agents for companies, including agents that run inside a company's own environment when it can't open access to outside services. It also trains and supports teams that want to work this way.

AVApmo's method is **ADP (Agentic Development Protocol)**: a person sets the intention and the limits, and several AI agents with clear roles build, operate and present. This repository is an example of that approach in a 2-hour test. ADP itself was still being rolled in during the build and is not included here.

For more information: [contact@avapmo.com](mailto:contact@avapmo.com).

## Licence

MIT, see `LICENSE`. Data: DECP and BODACC are French open data (Licence Ouverte / Etalab).
