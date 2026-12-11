# AGENTS.md: guide for AI agents reading this repository

This file is for AI coding agents (Claude, Codex, Copilot, Mistral, Gemini and others). Use it in one of two modes:

- **Mode A: understand the repository.** Read the "Repository map" and "Data model" sections, then answer the user's questions.
- **Mode B: guide the user through the tutorial.** Follow the "Tutorial playbook" step by step. The user works in intention mode ("superAgile"): they decide and check, you write and run the code.

If the user hasn't said which mode they want, ask them in one sentence.

## Hard rules (both modes)

1. **Prototype, not product.** This was built in 2 hours as a test. Never present it as secure, complete or production-ready. Before anyone relies on it, it needs a security review, performance work and a test phase.
2. **Leads, not proof.** Concentration, single-bid wins, repeat pairs and anomalies are signals to check, not evidence of wrongdoing. The source data has duplicates, missing fields and flagged amounts. Say so whenever you report a finding.
3. **Secrets stay out.** Database passwords and API keys come only from environment variables or a local `.env` that is git-ignored. Never write them into a file you commit, a log, a chat answer or a URL.
4. **No personal data in public.** The directors layer (`enrich_directors.py`) creates `Person` nodes with names and birth months. Load it only into a private database. Never load it into an instance behind a public dashboard, and never publish names.
5. **Read-only by default.** The dashboard chat runs Cypher in a read transaction behind a guard. Don't weaken the guard. Prefer a database user with the `reader` role for the dashboard.
6. **Ask before anything irreversible or costly**: deleting or overwriting a database, deploying publicly, creating paid resources, or sending data to a hosted LLM.

## Repository map

| Path | What it is |
|---|---|
| `README.md` | Human overview, quick start, limits, disclaimer, contact |
| `procurement-graph/build_csvs.py` | Streams the national DECP parquet (data.gouv.fr) with DuckDB and writes CSVs for one buyer region. Options: `--region` (INSEE code, default `76` = Occitanie), `--since` (default `2023-01-01`), `--src` (local parquet instead of the URL), `--out` (default `out`) |
| `procurement-graph/load_neo4j.py` | Loads the CSVs into Neo4j (constraints, batches, derived `BUYS_FROM`). Reads `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD`. Flags: `--only-sites`, `--only-directors`, `--only-bodacc` |
| `procurement-graph/queries.cypher` | Query pack: 0 counts; 1 concentration; 2 single-offer wins; 3 repeat pairs; 4 far-away winners; 5 flagged amounts; 6 co-winners; 7 shared locations; 8 one company's neighbourhood (good Bloom start); 9–14 directors and BODACC queries |
| `procurement-graph/make_map.py` | Writes `out/map.html`, a self-contained Leaflet map of company sites and buyers (Plan IGN tiles) |
| `procurement-graph/enrich_directors.py` | Optional: directors from the free API Recherche d'entreprises (top suppliers only). **Personal data: private use only** |
| `procurement-graph/enrich_bodacc.py` | Optional: legal events (creations, sales, insolvency) from the BODACC open data API |
| `procurement-graph/README.md`, `SPRINT-NOTES.md` | Detailed steps, data sizes and findings from the original build |
| `dashboard/` | Read-only company dashboard (Python server + static JS) with an "Ask the graph" chat. Tests in `dashboard/tests/`. See `dashboard/README.md` |
| `render.yaml` | Render Blueprint to deploy the dashboard on Render's free tier |

## Data model

```
(:Buyer)-[:AWARDED]->(:Contract)<-[:WON]-(:Company)-[:IN_SECTOR]->(:Sector)
(:Buyer)-[:BUYS_FROM {contracts, total}]->(:Company)        // derived, used for analytics
(:Company)-[:HAS_SITE]->(:Site {location, contracts, total})
(:Person)-[:DIRECTS {role}]->(:Company)                     // optional, private only
(:Company)-[:HAD_EVENT]->(:Event {family, type, date})      // optional, BODACC
```
A `Company` is a legal entity (SIREN, 9 digits). A `Site` is one establishment (SIRET, 14 digits). Graph analytics write `community` (Louvain) and `pagerank` properties on buyers and companies.

Reference sizes for Occitanie (region 76, contracts since 2023): 103,712 contracts, 18,852 companies, 2,870 buyers, 22,959 sites, 139 Louvain communities. Building the CSVs takes about 7 seconds.

## Tutorial playbook (Mode B)

Work through these steps in order. At each **Check**, show the user the evidence and wait for their go-ahead before moving on. Keep commands copy-pasteable, one block at a time. The original build took about 2 hours; tell the user where they are against that budget.

### Step 0 · Prerequisites
Ask the user to confirm they have: Python 3.11+, git, a free Neo4j Aura account (console.neo4j.io), and optionally Ollama (free local chat) and a Render account (public link).
**Check:** `python3 --version` and `git --version` work.

### Step 1 · Intention
Help the user write a one-paragraph intention: data source, region and start date, tools, time box, security rules, and what "done" looks like (for example, "a link where anyone can search a company and see who it works for"). Keep it visible and refer back to it when the scope drifts.
**Check:** the user approves the paragraph.

### Step 2 · Database
The user creates an AuraDB Free instance in the Aura console and keeps the generated password. Explain the size cap: check the node and relationship limit shown in the console. A whole region may not fit a newer Free account; one département is a safer start. The user name shown in the console is not always `neo4j`.
Ask the user to set the credentials in their own shell, never in a committed file:
```bash
export NEO4J_URI=neo4j+s://<instance>.databases.neo4j.io NEO4J_USER=<user> NEO4J_PASSWORD=<password>
```
**Check:** the instance shows "Running".

### Step 3 · Build and load
```bash
cd procurement-graph
python3 -m venv .venv && .venv/bin/pip install duckdb neo4j
.venv/bin/python build_csvs.py --region <INSEE code> --out out
.venv/bin/python load_neo4j.py out/
```
If the data.gouv.fr URL is blocked, ask the user to download the DECP parquet and pass `--src <file>`.
**Check:** run query 0 from `queries.cypher` in Aura Query and compare the counts with the CSV row counts. Make sure they're under the Free cap.

### Step 4 · Explore and analyse
Run queries 1–8 from `queries.cypher` and explain each result in plain words, with the "leads, not proof" caveat. Then run Louvain and PageRank on `BUYS_FROM` (Aura Graph Analytics, or the user's preferred tool), writing `community` and `pagerank` back. Optionally build a Bloom scene from query 8.
**Check:** the user recognises at least one company or buyer, and its numbers look plausible. Flag outliers such as one buyer with billions over a few contracts: these are usually data-entry errors.

### Step 5 · Map
```bash
.venv/bin/python make_map.py out/
python3 -m http.server --bind 127.0.0.1 -d out 8000      # open http://localhost:8000/map.html
```
Serve it over http: OpenStreetMap refuses tiles to a page opened straight from the file. Plan IGN tiles need no key.
**Check:** sites appear, and the search box finds a company.

### Step 6 · Dashboard (local first)
```bash
cd ../dashboard
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q tests                      # should pass
ollama pull qwen2.5-coder:7b                             # free local chat model
.venv/bin/python server.py                               # http://127.0.0.1:8010, deep link /#<SIREN>
```
For a hosted chat model, set `LLM_PROVIDER` (`mistral`, `deepseek`, `openai`, or `custom` with `LLM_BASE_URL` for any OpenAI-compatible API) plus its key. A hosted model needs a plan or credits that include API calls, and questions, queries and up to 40 rows are sent to that provider: tell the user before switching.
**Check:** open a company page, then ask the chat about "this company" (open the company first). Read the Cypher it shows with the user.

### Step 7 · Public link (optional, ask first)
Only with the user's explicit go-ahead: deploy with `render.yaml` as a Render Blueprint. Set `NEO4J_*` and the chat key as secret environment variables in Render, never in the file. Use an instance without personal data. The free service sleeps after 15 minutes idle and takes about a minute to wake.
**Check:** the user opens the link on their phone.

### Step 8 · Wrap up
Summarise what was built, the time spent per step, what it cost (free tiers plus any API usage), and the open risks. Repeat the prototype disclaimer and suggest next steps: a security review, a read-only database user, tests and a performance check.

## Who is behind this
Built by AVApmo with ADP (Agentic Development Protocol). Contact: contact@avapmo.com.
