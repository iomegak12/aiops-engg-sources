# Block C · Lab 6 — Knowledge-Grounded RCA (RAG)
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block C · Lab 6 — Knowledge-Grounded RCA (RAG)**. Extends the Lab 5 RCA agent with retrieval over runbooks/postmortems. Sibling labs in this block: Lab 5 — Single-Agent RCA, Lab 7 — Multi-Agent RCA, Lab 8 — MCP Tool Integration. Part of the AIOps Engineering hands-on track (Blocks A–G).

---

### How this guide works

This is a **single unified guide** — there is no separate participant workbook. Every step exists exactly once, tagged by who it's for. You decide what to project, read aloud, or withhold.

| Tag | Meaning | Audience |
|-----|---------|----------|
| **[PARTICIPANT]** | The actual step — commands, queries, checkpoints, tasks | Share this |
| **[INSTRUCTOR]** | Pacing, narration, the "why" | Yours |
| **[ANSWER]** | Solution to the task immediately above it | Yours — reveal on demand |
| **[PRE-CLASS]** | Prep you do before the room arrives | Yours |

Other inline tags: **[CHECKPOINT]** · **[TASK]** (your turn) · **[TIP]** · **[STRETCH]** · **[WARNING]**

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. App and agent code is Python; queries are KQL.

**Self-contained:** Step 0 re-derives all state, regenerates the storm, and (re)builds the search index from the local `runbooks.json` corpus. The L5 agent it compares against is imported from `rca_agent.py` (repo root) — you do not need a live agent left over from Lab 5.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L6 · Knowledge-Grounded RCA (RAG)
**Module 4 (advanced) · Block C · 85 min · Advanced · Agentic**

**[PRE-CLASS]** **setup**
- Provision an **Azure AI Search** service (Basic tier is fine) **before class** — service creation + index build takes time. Share the endpoint + admin key (or use managed identity).
- Provision/confirm an **embedding deployment** (e.g., `text-embedding-3-small`) and the **chat deployment** from L5 (both Foundry).
- Confirm the lab venv has `azure-search-documents`, `azure-ai-inference`, `azure-identity`, plus the L5/Lab 1 deps. The corpus `runbooks.json` and the updated agent code are in `scripts/` (code) / `data/` (JSON) / Appendix A — nothing in an external bundle.
- **Pre-build and pre-ingest the index** in the delivery subscription so participants don't lose 20 minutes to ingestion; Step 1–2 lets them rebuild it if time allows.
- Dry-run; note retrieval adds a little latency per run.

**[INSTRUCTOR]** **Timebox (85 min):** Brief 0:00–0:06 · Index + ingest 0:06–0:30 · Add search tool 0:30–0:45 · Grounded RCA 0:45–1:05 · Compare grounded vs not 1:05–1:18 · Wrap 1:18–1:25.

---

### Objectives
By the end, participants can: build an **Azure AI Search** index with a vector field; ingest a runbook/postmortem corpus with **embeddings**; add a **hybrid (keyword + vector) retrieval tool** to the RCA agent; have the agent **ground** its diagnosis and remediation in retrieved knowledge and **cite** sources; and articulate why retrieval quality bounds answer quality.

**[INSTRUCTOR]** Frame the upgrade in human terms: *"The L5 agent is a brilliant new hire who's never read your wiki. It reasons from what it can see right now. Today we give it the wiki — every runbook, every postmortem — so it diagnoses like the engineer who's been here ten years and remembers the last time this exact thing happened."*

---

### Scenario
**[PARTICIPANT]** Same `db` failover incident as L5. The L5 agent correctly named `db` — but it stopped at *what's broken*. The on-call still needs *what to do about it*. Your knowledge-grounded agent retrieves the **DB Failover Runbook** and the **postmortem** from the last time this cascade happened, grounds its diagnosis in them, and returns remediation steps **with citations** an engineer can trust and act on.

---

### Architecture / flow

```mermaid
flowchart TD
    INC["Anomaly + root-cause hypothesis<br/>(from Lab 5 reasoning)"] --> AGENT["RCA Agent (MAF on Foundry)"]
    subgraph TOOLS["Agent tools"]
        T_prev["L5 tools (rca_agent.py):<br/>anomalies · topology · errors · changes"]
        T_kb["search_knowledge()"]
    end
    AGENT <-->|"function calling"| TOOLS
    T_kb --> SEARCH["Azure AI Search<br/>hybrid: keyword + vector"]
    SEARCH --> KB["Runbooks · Postmortems · KB articles"]
    AGENT --> OUT["Grounded diagnosis + remediation<br/>+ cited sources"]
```

**[INSTRUCTOR]** *"The agent's reasoning loop is unchanged from L5 — we just handed it one more tool. That's the power of the tool model: capability grows by adding tools, not rewriting the agent."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** Re-derives all state, regenerates the storm, and sets the Search + model env vars the notebook/script read.
```powershell
$RG     = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN   = az monitor app-insights component show  -g $RG --query "[0].connectionString" -o tsv
$LAW_ID = az monitor log-analytics workspace list -g $RG --query "[0].customerId"        -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:LAW_ID = $LAW_ID

# Foundry chat + embeddings
$env:FOUNDRY_ENDPOINT = "<https://<your-foundry>.openai.azure.com>"
$env:CHAT_DEPLOY      = "gpt-4o"
$env:FOUNDRY_KEY      = "<key>"
$env:EMBED_ENDPOINT   = "<https://<your-foundry>.openai.azure.com>"
$env:EMBED_KEY        = "<key>"
$env:EMBED_DEPLOY     = "text-embedding-3-small"

# Azure AI Search
$env:SEARCH_ENDPOINT  = "<https://<your-search>.search.windows.net>"
$env:SEARCH_KEY       = "<admin-key>"

az login
python scripts/storm.py --incident db-failover --count 120          # regenerate the incident
Write-Host "Bootstrap OK."
```

**[CHECKPOINT]** **0:** all `$env:` values set, `.env` written, `storm.py` reports `Emitted 120 alerts`.

**[TIP]** Common Python clients used below, built from those env vars:
```python
import os
from azure.core.credentials import AzureKeyCredential
from azure.ai.inference import EmbeddingsClient
SEARCH_ENDPOINT = os.environ["SEARCH_ENDPOINT"]
CRED  = AzureKeyCredential(os.environ["SEARCH_KEY"])
emb   = EmbeddingsClient(endpoint=os.environ["EMBED_ENDPOINT"],
                         credential=AzureKeyCredential(os.environ["EMBED_KEY"]))
EMB_DEPLOY = os.environ["EMBED_DEPLOY"]
```

---

### Step 1 · Create the search index (with a vector field)

**[PARTICIPANT]** Define an index with text fields plus a vector field sized to your embedding model.
```python
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    SearchIndex, SearchField, SearchFieldDataType, SimpleField, SearchableField,
    VectorSearch, HnswAlgorithmConfiguration, VectorSearchProfile)

DIM = 1536                                   # text-embedding-3-small
index = SearchIndex(
    name="aiops-knowledge",
    fields=[
        SimpleField(name="id", type=SearchFieldDataType.String, key=True),
        SearchableField(name="title", type=SearchFieldDataType.String),
        SearchableField(name="content", type=SearchFieldDataType.String),
        SimpleField(name="source", type=SearchFieldDataType.String, filterable=True),
        SimpleField(name="category", type=SearchFieldDataType.String, filterable=True),
        SearchField(name="contentVector",
                    type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                    searchable=True, vector_search_dimensions=DIM,
                    vector_search_profile_name="hnsw"),
    ],
    vector_search=VectorSearch(
        algorithms=[HnswAlgorithmConfiguration(name="hnsw-alg")],
        profiles=[VectorSearchProfile(name="hnsw", algorithm_configuration_name="hnsw-alg")]),
)
SearchIndexClient(SEARCH_ENDPOINT, CRED).create_or_update_index(index)
```

**[CHECKPOINT]** **1:** the `aiops-knowledge` index appears in the Azure AI Search portal with a `contentVector` field.

**[INSTRUCTOR]** *"The vector field is what makes this semantic. We'll search it with both keywords (exact terms like 'sql-order-02') and vectors (meaning), and that hybrid is stronger than either alone."*

---

### Step 2 · Ingest the knowledge corpus

**[PARTICIPANT]** Embed each document from the local `runbooks.json` and upload it.
```python
import json
from azure.search.documents import SearchClient
docs  = json.load(open("data/runbooks.json"))                 # [{id,title,content,source,category}]
texts = [d["title"] + "\n" + d["content"] for d in docs]
vecs  = [e.embedding for e in emb.embed(input=texts, model=EMB_DEPLOY).data]
for d, v in zip(docs, vecs):
    d["contentVector"] = v
SearchClient(SEARCH_ENDPOINT, "aiops-knowledge", CRED).upload_documents(docs)
```

**[CHECKPOINT]** **2:** a portal search for "database failover" returns the **DB Failover Runbook** and the matching **postmortem** near the top.

**[INSTRUCTOR]** *"Notice what's in the corpus: runbooks (what to do), postmortems (what happened last time), and a couple of distractors (a cache runbook, an unrelated KB). Real knowledge bases are mostly noise — retrieval has to find the needle."*

---

### Step 3 · Add the retrieval tool

**[PARTICIPANT]** Add one hybrid-search tool to the agent's toolset.
```python
from azure.search.documents.models import VectorizedQuery

sc = SearchClient(SEARCH_ENDPOINT, "aiops-knowledge", CRED)

def search_knowledge(query: str) -> list[dict]:
    """Search runbooks, postmortems, and KB articles for guidance relevant to the query.
    Returns the top matching documents with title, source, and a content excerpt."""
    qvec = emb.embed(input=[query], model=EMB_DEPLOY).data[0].embedding
    results = sc.search(
        search_text=query,                                # keyword leg
        vector_queries=[VectorizedQuery(vector=qvec, k_nearest_neighbors=3,
                                        fields="contentVector")],   # vector leg
        select=["title", "content", "source", "category"], top=3)
    return [{"title": r["title"], "source": r["source"],
             "excerpt": r["content"][:300]} for r in results]
```

**[CHECKPOINT]** **3:** calling `search_knowledge("database failover cascade")` directly returns the runbook + postmortem with sources.

---

### Step 4 · Build the knowledge-grounded agent

**[PARTICIPANT]** Same L5 tools (imported from `rca_agent.py`), plus the new tool and grounding/citation instructions.
```python
import os
from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient
from rca_agent import detect_anomalies, get_topology, get_recent_errors, get_recent_changes

agent = ChatAgent(
    chat_client=AzureOpenAIChatClient(endpoint=os.environ["FOUNDRY_ENDPOINT"],
                                      deployment_name=os.environ["CHAT_DEPLOY"],
                                      api_key=os.environ["FOUNDRY_KEY"]),
    name="rca-agent-rag",
    instructions=(
        "You are an SRE root-cause analysis agent. Investigate the anomaly using the "
        "telemetry tools. Once you have a likely root cause, you MUST call "
        "search_knowledge to find relevant runbooks or postmortems, and ground your "
        "diagnosis AND recommended remediation in them. CITE every source you use by "
        "title and source id. If search_knowledge returns nothing relevant, say so "
        "explicitly and do NOT invent a runbook."),
    tools=[detect_anomalies, get_topology, get_recent_errors,
           get_recent_changes, search_knowledge],
)
```

**[CHECKPOINT]** **4:** the agent builds with **five** tools.

**[INSTRUCTOR]** Underline the anti-hallucination clause: *"'If nothing relevant, say so and do NOT invent a runbook' — without that line, a RAG agent will happily fabricate a plausible-sounding 'RB-099' that doesn't exist. Grounding only helps if the agent admits when it isn't grounded."*

---

### Step 5 · Run the grounded investigation

**[PARTICIPANT]**
```python
result = await agent.run("Alert volume on 'api' is anomalous. Find the root cause and tell me how to fix it.")
print(result.text)
```

**[CHECKPOINT]** **5:** the agent names `db` (failover), **cites the DB Failover Runbook + the postmortem**, and returns concrete remediation steps drawn from them (e.g., verify replica health, confirm connection-string cutover).

**[INSTRUCTOR]** *"This is the difference between 'the database failed over' and 'the database failed over; per Runbook RB-014 and Postmortem PM-2025-11, verify the replica is healthy and confirm the app picked up the new connection string — last time, the cascade persisted because the cache held stale connections.' One is an observation; the other is an engineer."*

---

### Step 6 · Compare grounded vs. ungrounded

**[PARTICIPANT]** Build the **ungrounded** L5 agent from `rca_agent.py`, run **both** on the identical prompt, and diff.
```python
from rca_agent import build_rca_agent
l5_agent = build_rca_agent(name="rca-agent-l5")          # telemetry tools only, no search

prompt = "Alert volume on 'api' is anomalous. Find the root cause and tell me how to fix it."
ungrounded = await l5_agent.run(prompt)
grounded   = await agent.run(prompt)
print("UNGROUNDED:\n", ungrounded.text, "\n\nGROUNDED:\n", grounded.text)
```

**[CHECKPOINT]** **6:** both identify `db`, but only the grounded agent **cites sources** and gives **runbook-specific** remediation; the ungrounded one offers generic best-practice advice from model priors.

**[TASK]** ask the grounded agent about an anomaly on a service with **no runbook** in the corpus (e.g., a `payments` service you never indexed). Does it correctly say "no relevant knowledge found," or does it fabricate a citation?

**[ANSWER]** a correctly-instructed agent should state that no relevant runbook/postmortem was found and fall back to general reasoning **without inventing a source**. If it fabricates a citation, that's a grounding-failure you fix by strengthening the instruction and/or adding a **relevance threshold** (stretch goal 1) so low-scoring retrievals are treated as "no match." This is the single most important reliability property of a RAG system: knowing when it *doesn't* know.

---

### Expected end state
**[PARTICIPANT]** An Azure AI Search index with embedded runbooks/postmortems; a hybrid-search tool on the RCA agent; a grounded diagnosis that cites real sources and gives runbook-based remediation; and a side-by-side showing the value RAG adds over the telemetry-only agent.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Index create fails | Vector dims mismatch model | Set `vector_search_dimensions` to the embedding model's dim (1536 for `text-embedding-3-small`) |
| Search returns nothing | Vectors not uploaded / wrong field | Confirm `contentVector` populated; check `fields="contentVector"` |
| Agent ignores `search_knowledge` | Instruction not forceful | Use "MUST call search_knowledge once you have a root cause" |
| Agent cites a fake runbook | Missing anti-hallucination clause / no threshold | Add "do NOT invent a runbook"; add relevance threshold |
| Distractor docs dominate | Pure keyword match on common words | Rely on hybrid; raise `k`, inspect scores |
| Auth errors | Search key/endpoint or Foundry creds | Verify `$env:SEARCH_*` and `$env:FOUNDRY_*` |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Add a **relevance threshold**: if the top search score is below a cutoff, the tool returns `[]` and the agent says "no confident match." (Directly fixes the fabricated-citation risk.)
2. Enable **semantic ranking / reranking** on the index and compare result ordering.
3. **Chunk** a long runbook into sections and retrieve at chunk granularity, returning the precise step block rather than the whole doc.
4. Have the agent return the citation as a structured field (`{"runbook": "RB-014", "url": ...}`) so the on-call can click straight to it.

**[ANSWER]** (task 1 — tool tweak):
```python
results = sc.search(..., top=3)
ranked = [r for r in results if r.get("@search.score", 0) >= SCORE_CUTOFF]
return [...] if ranked else []     # empty -> agent reports "no confident match"
```

---

### Self-check
**[PARTICIPANT]** 1. What does RAG add over the L5 telemetry-only agent? 2. Why hybrid (keyword + vector) search instead of pure vector? 3. What happens to answer quality if the knowledge base is wrong or outdated? 4. Why force the agent to cite sources? 5. How does grounding reduce hallucination?

**[ANSWER]** (1) Institutional knowledge — runbook-based remediation and references to past incidents — plus citations, turning "what's broken" into "what to do, and how we fixed it last time." (2) Keyword catches exact tokens (IDs, error codes, resource names) that embeddings blur; vectors catch semantic matches reworded differently; hybrid gets both. (3) The agent confidently cites bad guidance — **retrieval quality bounds answer quality**, so KB hygiene (curation, freshness, dedup) is part of the system, not an afterthought. (4) Auditability and trust — engineers can verify the source, and citation pressure reduces fabrication. (5) Answers are anchored to retrieved text rather than the model's priors, so the model is summarizing real documents instead of inventing plausible ones.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"Your agent now reasons over live telemetry **and** institutional knowledge, and cites its sources — that's a production-grade single agent. But one agent doing everything hits a ceiling on complex, multi-domain incidents. **Keep your index and agent.** Next, in **L6b**, the agent that just learned to *read* postmortems learns to **write** one and file it back into this index — closing the knowledge loop — and then L7 splits the work across a **team** of specialist agents (triage, infra, database, network), coordinated by handoff and Magentic patterns."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — Assets

`runbooks.json` (in `scripts/` (code) / `data/` (JSON))
```json
[
  {"id":"RB-014","title":"DB Failover Runbook","category":"runbook","source":"wiki/RB-014",
   "content":"On primary DB failover: 1) confirm replica sql-order-02 is healthy and promoted; 2) verify the app picked up the new connection string; 3) flush stale cache connections; 4) watch error rate recovery; 5) if cascade persists >10m, page DBA."},
  {"id":"PM-2025-11","title":"Postmortem: DB failover cascade (Nov 2025)","category":"postmortem","source":"wiki/PM-2025-11",
   "content":"A primary DB failover cascaded to api/cache/queue. Root cause: cache held stale DB connections after failover, prolonging timeouts. Fix: forced cache connection flush. Action item: automate connection-flush on failover."},
  {"id":"RB-022","title":"Cache Eviction Runbook","category":"runbook","source":"wiki/RB-022",
   "content":"On high cache eviction rate: review memory pressure, key TTLs, and hot keys; scale the cache tier if sustained; verify client retry/backoff is configured."},
  {"id":"KB-101","title":"API Latency Troubleshooting","category":"kb","source":"wiki/KB-101",
   "content":"General API latency checklist: downstream dependency health, thread pool saturation, GC pauses, connection pool limits, and slow external calls."}
]
```

### Appendix B — `rca_agent_rag.py` (assembly)
```text
[1] imports + clients (Search, embeddings, chat) from Step 0 env vars
[2] Step 1-2  build index + ingest runbooks.json (or point at the shared index)
[3] Step 3    search_knowledge tool (hybrid)
[4] Step 4    ChatAgent: L5 tools (from rca_agent) + search_knowledge + grounding instructions
[5] Step 5-6  run grounded; build_rca_agent() ungrounded; compare
```

### Appendix C — Cleanup
```powershell
# Delete the Search service at course end (it bills hourly):
az search service delete -n <search-service> -g rg-aiops-lab --yes
```
