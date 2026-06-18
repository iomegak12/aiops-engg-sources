# Block C · Lab 8b — Semantic Incident Dedup (Dedup-Before-Create)
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block C · Lab 8b — Semantic Incident Dedup**. Upgrades Lab 8's `ticket_server` so the action layer recognises when a new incident is the *same underlying problem* as an existing open ticket and **links instead of duplicating**. Noise reduction one level above L3 (which deduped alerts→incident; this dedups incidents/tickets→case). Sibling labs in this block: Lab 5–8. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. The dedup logic and the MCP wiring are Python.

**Self-contained:** Step 0 re-derives state. The sample incident set (`sample_incidents.json`) and the complete `dedup.py` are reproduced in Appendix A — runnable as-is, with an **in-memory vector store** (cosine) so no extra Azure index is required. The embedding deployment reused is the L4/L6 one; the MCP `ticket_server` upgraded is the L8 one.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L8b · Semantic Incident Dedup (Dedup-Before-Create)
**Module 4 (advanced) · Block C · 70 min · Advanced · Agentic**

**[PRE-CLASS]** **setup**
- Reuse the **embedding deployment** from L4/L6 (e.g., `text-embedding-3-small`) — same `EMBED_ENDPOINT` / `EMBED_KEY` / `EMBED_DEPLOY` env contract. Confirm the lab venv has `azure-ai-inference` and `numpy`.
- This lab **upgrades L8's `ticket_server.py`** — have that file (L8 Appendix A) and `storm.py` (L3/L4 context) in the working folder. No new Azure resource is provisioned: the vector store is in-memory.
- The sample incident set (`sample_incidents.json`) and the complete `dedup.py` are in Appendix A — both runnable as-is. The set deliberately includes **near-duplicates** (the db-failover phrased three ways) plus two genuinely distinct incidents.
- Dry-run `python scripts/dedup.py` end to end so you've seen the "3 created, 2 linked" result before class; note the embedding-call time for ~7 texts so your pacing accounts for it.

**[INSTRUCTOR]** **Timebox (70 min):** Brief 0:00–0:05 · Why dedup-before-create 0:05–0:14 · Sample + embed 0:14–0:28 · find_duplicate 0:28–0:42 · Wire into MCP 0:42–0:54 · Demo + threshold dial 0:54–1:05 · Wrap 1:05–1:10.

---

### Objectives
By the end, participants can: explain why an **agent-driven action layer** needs dedup-before-create (or it spams ITSM with duplicate incidents); embed incident texts with the L4/L6 `EmbeddingsClient` and hold them in an **in-memory cosine vector store**; write a `find_duplicate(text, threshold)` that returns the nearest existing incident above a similarity threshold; wire that into the L8 MCP `ticket_server` as `create_ticket_with_dedup` so a duplicate is **linked** rather than opened; and reason about the threshold as a precision/recall dial — the same operational tradeoff as L4's `min_cluster_size`.

**[INSTRUCTOR]** Set the stakes — this is the action layer growing judgement: *"In L8 your agent got hands: it can open tickets. But an agent that opens a ticket for every diagnosis it makes will bury your on-call in duplicates of the same db-failover, phrased five different ways. L3 deduped alerts into an incident. Here we dedup incidents into a case — one level up — and we do it *before* the ticket is created, so the action layer stays clean."*

---

### Scenario
**[PARTICIPANT]** Your L8 agent now opens tickets through MCP. But three different signals — an alert-storm cluster, a human page, and an RCA agent's conclusion — all describe the **same** db failover in different words ("primary database failed over to replica", "DB cluster failover, app seeing timeouts", "datastore promoted standby, connection errors cascading"). Without dedup, that's three INC tickets for one problem. You'll add a semantic check that recognises they're the same case and **links** the second and third to the first — while still opening fresh tickets for genuinely distinct incidents (a cache eviction, a TLS cert expiry).

---

### Architecture / flow

```mermaid
flowchart LR
    SRC["New incident text<br/>(from agent / page / L4 cluster)"] --> EMB["Embed<br/>EmbeddingsClient (L4/L6)"]
    EMB --> NN["find_duplicate<br/>cosine NN vs store · threshold"]
    NN -->|"sim >= threshold"| LINK["LINK to existing ticket<br/>{status: linked}"]
    NN -->|"below threshold"| NEW["create_ticket (L8 MCP)<br/>+ add vector to store"]
    NEW --> STORE[("In-memory vector store<br/>(id, text, vector)")]
    LINK --> STORE
    NEW -. production scale .-> SEARCH["L6 Azure AI Search index"]
```

**[INSTRUCTOR]** *"Read it left to right: every new incident is embedded and checked against what's already open before a ticket exists. The fork in the middle is the whole lab — link or create. The dotted box is the only thing that changes for production: swap the in-memory store for the L6 Search index and the logic is identical."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** Re-derives state and sets the embedding env vars `dedup.py` reads. The dedup logic and sample asset are local files (Appendix A) and need no new Azure resources — the vector store is in-memory.
```powershell
$RG   = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN = az monitor app-insights component show -g $RG --query "[0].connectionString" -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8

# Embedding model (reuse the L4/L6 Azure AI Foundry / Azure OpenAI deployment)
$env:EMBED_ENDPOINT = "<https://<your-foundry>.openai.azure.com>"
$env:EMBED_KEY      = "<key>"
$env:EMBED_DEPLOY   = "text-embedding-3-small"

az login        # DefaultAzureCredential / key auth for the embedding calls
Write-Host "Bootstrap OK. Files: dedup.py, sample_incidents.json, ticket_server.py (L8)."
```

**[CHECKPOINT]** **0:** `$env:EMBED_ENDPOINT` / `$env:EMBED_KEY` / `$env:EMBED_DEPLOY` are set, and `dedup.py`, `sample_incidents.json`, and the L8 `ticket_server.py` are present in your working folder.

---

### Step 1 · The sample incidents

**[PARTICIPANT]** A small self-contained set: three different *phrasings* of one db-failover incident (the near-duplicates) plus two genuinely distinct incidents (a cache eviction, a TLS cert expiry). Full file in Appendix A.
```powershell
Get-Content sample_incidents.json
```
```json
[
  {"id": "INC-2001", "text": "primary database failed over to replica"},
  {"id": "INC-2002", "text": "DB cluster failover, app seeing timeouts"},
  {"id": "INC-2003", "text": "datastore promoted standby, connection errors cascading"},
  {"id": "INC-2004", "text": "cache evictions spiking, hit-rate collapsed and latency rising"},
  {"id": "INC-2005", "text": "TLS certificate for the public API expired, clients rejecting handshake"}
]
```

**[CHECKPOINT]** **1:** the file loads as a list of 5 `{id, text}` objects — three db-failover phrasings (2001–2003) and two distinct incidents (2004, 2005).

**[INSTRUCTOR]** *"None of these three db-failover lines share enough words for string-match dedup to catch — 'failed over to replica' vs 'promoted standby' have almost nothing in common lexically. That's exactly why this needs embeddings, not a `LIKE` query. Same reason L4 embedded alert text instead of matching strings."*

---

### Step 2 · Embed each incident and build the store

**[PARTICIPANT]** Embed every incident text with the L4/L6 `EmbeddingsClient`, and hold an in-memory list of `(id, text, vector)`. This is the seed state — the tickets already "open" before any new incident arrives.
```python
import os, json, numpy as np
from azure.ai.inference import EmbeddingsClient
from azure.core.credentials import AzureKeyCredential

_STORE = []   # list of (ticket_id, text, vector)

def embed(texts):
    client = EmbeddingsClient(endpoint=os.environ["EMBED_ENDPOINT"],
                              credential=AzureKeyCredential(os.environ["EMBED_KEY"]))
    resp = client.embed(input=texts, model=os.environ["EMBED_DEPLOY"])
    return np.array([d.embedding for d in resp.data])

incidents = json.load(open("data/sample_incidents.json", encoding="utf-8"))
vecs = embed([inc["text"] for inc in incidents])
for inc, vec in zip(incidents, vecs):
    _STORE.append((inc["id"], inc["text"], vec))
```

**[CHECKPOINT]** **2:** `len(_STORE) == 5` and each vector has the deployment's embedding dimension (e.g., `1536`).

**[INSTRUCTOR]** *"This is the same embedding call as L4 and L6 — one model, three jobs: L4 clustered alerts, L6 powered RAG retrieval, and now L8b measures incident-to-incident similarity. The vector store here is just a Python list; at scale it's the L6 Azure AI Search index, but the math is identical."*

---

### Step 3 · The dedup function — `find_duplicate`

**[PARTICIPANT]** Embed the new incident text, cosine-compare it against every stored vector, and return the best match **only if** it clears the threshold — otherwise `None`.
```python
def cosine(a, b):
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) or 1.0
    return float(np.dot(a, b) / denom)

def find_duplicate(text, threshold=0.85):
    if not _STORE:
        return None
    qvec = embed([text])[0]
    best_id, best_text, best_score = None, None, -1.0
    for tid, ttext, vec in _STORE:
        score = cosine(qvec, vec)
        if score > best_score:
            best_id, best_text, best_score = tid, ttext, score
    if best_score >= threshold:
        return {"ticket": best_id, "text": best_text, "score": round(best_score, 4)}
    return None
```

**[CHECKPOINT]** **3:** `find_duplicate("DB failover, connections timing out")` returns the db-failover ticket with `score >= 0.85`; `find_duplicate("disk almost full on log volume")` returns `None`.

**[INSTRUCTOR]** *"Nearest-neighbour by cosine — the simplest possible vector search, done by hand so nobody mistakes it for magic. The `threshold` is the entire policy: it's the line between 'same problem, link it' and 'new problem, open it.' We'll dial it live in Step 5."*

**[TASK]** L4 clustered alerts into incidents with HDBSCAN. Why is a single similarity threshold (not a clustering algorithm) the right tool *here*?

**[ANSWER]** L4 had to group an unknown number of alerts arriving together into incidents — a batch problem with no preset K, which is what HDBSCAN solves. Here each new incident arrives **one at a time** and must be matched against an existing set of open cases — an online nearest-neighbour lookup, not a batch re-partition. A threshold answers the only question that matters per arrival: "is this close enough to something we already have?" Clustering would be both overkill and wrong-shaped for a streaming, append-only decision.

---

### Step 4 · Wire it into the MCP ticket flow

**[PARTICIPANT]** Wrap L8's `create_ticket` so the agent calls `create_ticket_with_dedup` instead. It runs `find_duplicate` first: if there's a match it returns `{"status":"linked", ...}` and opens nothing; otherwise it creates a new ticket (L8 `create_ticket` semantics) **and adds it to the store** so later incidents can dedup against it.
```python
_TICKETS, _SEQ = {}, {"n": 3000}

def _create_ticket(title, severity="Sev2"):           # reuses ticket_server.create_ticket semantics
    _SEQ["n"] += 1
    tid = f"INC-{_SEQ['n']}"
    _TICKETS[tid] = {"id": tid, "title": title, "severity": severity, "status": "open"}
    return _TICKETS[tid]

def create_ticket_with_dedup(title, severity="Sev2", threshold=0.85):
    match = find_duplicate(title, threshold=threshold)
    if match is not None:
        return {"status": "linked", "ticket": match["ticket"], "score": match["score"]}
    ticket = _create_ticket(title, severity)
    _STORE.append((ticket["id"], title, embed([title])[0]))   # new ticket becomes a dedup candidate
    return {"status": "created", "ticket": ticket["id"]}
```
To expose it as an MCP tool, this becomes a drop-in replacement for L8's `create_ticket` — same `@mcp.tool()` decorator, same `ticket_server`, smarter body:
```python
@mcp.tool()
def create_ticket_with_dedup(title: str, severity: str = "Sev2") -> dict:
    """Open a ticket ONLY if no semantically-equivalent open ticket exists; else link to it (SIMULATED)."""
    ...   # body above
```

**[CHECKPOINT]** **4:** calling `create_ticket_with_dedup` twice with two phrasings of the same incident yields one `{"status":"created"}` and one `{"status":"linked"}` pointing at the first ticket's id.

**[INSTRUCTOR]** *"Notice we didn't change the agent at all — it still calls one tool to open a ticket. We changed what the tool *does*. That's the L8 lesson paying off: because the action sits behind an MCP tool, we made the action smarter without touching the agent. The dedup is a property of the tool, not the prompt."*

---

### Step 5 · Demo — run the full set through the action layer

**[PARTICIPANT]** Feed all five incidents in order through `create_ticket_with_dedup`. Expect the first db-failover phrasing to **create**, the next two to **link** to it, and the cache + TLS incidents to each **create** a fresh ticket.
```powershell
python scripts/dedup.py
```
Expected shape of the output:
```text
Loaded 5 sample incidents.
INC-2001   created  -> INC-3001  (primary database failed over to replica)
INC-2002   linked   -> INC-3001  (DB cluster failover, app seeing timeouts)
INC-2003   linked   -> INC-3001  (datastore promoted standby, connection errors cascading)
INC-2004   created  -> INC-3002  (cache evictions spiking, hit-rate collapsed and latency rising)
INC-2005   created  -> INC-3003  (TLS certificate for the public API expired, clients rejecting handshake)

Tickets created: 3
```

**[CHECKPOINT]** **5:** **3 tickets created** (db-failover, cache, TLS) and **2 linked** (the two extra db-failover phrasings collapse into the first).

**[TASK]** lower `threshold` to `0.5`, then raise it to `0.97`, and re-run. What happens at each end, and which failure is more dangerous?

**[ANSWER]** This is the precision/recall dial — the same shape as L4's `min_cluster_size`. At **0.5** the bar is so low that *distinct* incidents get merged: the cache or TLS incident may link onto the db-failover ticket, so a real second incident is **masked** behind a ticket nobody's looking at — the dangerous failure, because you've hidden a live problem. At **0.97** the bar is so high that even the genuine db-failover paraphrases fail to match, so all three open separate tickets — back to **duplicate spam**, annoying but visible. The asymmetry is the teaching point: a missed dedup is noise (recoverable); a false merge is a hidden incident (an outage you didn't know you had). Tune toward false-positives-are-worse and let an operator merge the leftover duplicates — exactly the L4 stance of keeping the threshold conservative and relying on the human loop.

**[INSTRUCTOR]** *"Make them feel both walls. At 0.5 they'll watch a TLS cert expiry get swallowed by a database ticket and realise the system just hid an outage. At 0.97 they get their duplicates back. The right answer is never a magic number — it's 'conservative threshold plus an operator who merges the stragglers,' the same answer as L4."*

---

### Expected end state
**[PARTICIPANT]** A runnable `dedup.py` that embeds the sample incidents into an in-memory cosine store, a `find_duplicate` that returns the nearest match above threshold, and `create_ticket_with_dedup` wired with L8 `ticket_server` semantics — demonstrably collapsing three db-failover phrasings into one ticket plus two links while opening fresh tickets for the two distinct incidents (3 created, 2 linked).

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Embedding call fails/401 | Endpoint/key/deployment wrong | Verify `$env:EMBED_ENDPOINT` / `$env:EMBED_KEY` / `$env:EMBED_DEPLOY`; check network egress |
| Everything links to one ticket | `threshold` too low | Raise toward 0.85; inspect the `score` each match returns |
| Nothing dedups (all created) | `threshold` too high or store empty | Lower toward 0.85; confirm Step 2 populated `_STORE` before the demo |
| `ModuleNotFoundError: azure.ai.inference` | Package missing in venv | `pip install azure-ai-inference`; the import is function-local so the file still compiles without it |
| Scores all ~1.0 | Same vector compared to itself | Ensure new text isn't already in the store; check you embed the *new* title, not a stored one |
| Distinct incident links to db-failover | `threshold` far too low (false merge) | Raise threshold; this is the dangerous failure — a masked second incident |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Back the vector store with the **L6 Azure AI Search index** so dedup candidates persist across restarts and scale beyond memory — the production swap the architecture diagram hints at.
2. Add a **time window** so only **OPEN or recent** tickets are dedup candidates (e.g., last 24 h) — a resolved incident from last week shouldn't absorb today's recurrence.
3. On a link, **auto-merge the incident timelines** — append the new signal's evidence to the existing ticket instead of discarding it.
4. Combine with **L4b severity** so a merged case keeps the **max** severity/score of its members — linking must never downgrade an incident.

**[ANSWER]** (task 2 framing): keep a `created_at` (and `status`) per stored entry and filter `_STORE` to `status == "open"` AND `created_at >= now - window` before the nearest-neighbour scan. This turns the store into a sliding dedup horizon: recurrences inside the window link, a genuinely *new* occurrence of an old-but-resolved problem opens fresh. It's the incident-level analogue of L4's temporal weight — "same problem *and* happening now," not just "same problem ever."

---

### Self-check
**[PARTICIPANT]** 1. Why does an agent-driven action layer need dedup-*before*-create rather than dedup after the fact? 2. Why embeddings instead of string matching for incident text? 3. What does `find_duplicate` return, and what decides link vs. create? 4. Which threshold failure is more dangerous — too low or too high — and why? 5. How does L8b relate to L3, L4, and L8?

**[ANSWER]** (1) Because once a duplicate ticket exists you've already paged people and polluted ITSM; checking before creation keeps the action layer clean and stops agent-driven duplicate spam at the source. (2) Differently-worded incidents describing the same failure ("failed over to replica" vs "promoted standby") share little text but are semantically close — embeddings catch that; string matching can't. (3) The nearest stored incident above the cosine `threshold`, else `None`; a match → link, `None` → create. (4) Too low is more dangerous: it false-merges distinct incidents and **masks a real second incident** (a hidden outage), whereas too high only produces visible duplicate spam. (5) L3 deduped alerts→incident (rule-based); L4 deduped alerts→incident (learned); L8 gave the agent the *action* (open a ticket); L8b makes that action smarter by deduping incidents→case before it fires — the same noise-reduction theme, one level up, protecting ITSM from the very capability L8 introduced.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"You closed a gap L8 quietly opened: an agent that can open tickets will open too many. Now diagnosis and action (L5–L8) feed a dedup-before-create gate that keeps the action layer clean — three phrasings of one failure become one case, but two real incidents stay two. **Keep `dedup.py` and your tuned threshold.** Block D turns from reacting to *predicting* — forecasting the failure before the storm, so the cleanest ticket of all is the one you opened before the outage hit."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — `dedup.py` and `sample_incidents.json` (complete, in `scripts/` (code) / `data/` (JSON))

**[TIP]** the `azure-ai-inference` import is **function-local** (inside `_embed`) so the file `py_compile`s and imports without the package installed; `numpy` is a top-level import.

`dedup.py`
```python
"""Semantic incident/ticket dedup (Block C · Lab 8b).

Embeds incident texts, stores them in an in-memory vector store, and detects when
a NEW incident describes the SAME underlying problem as an existing ticket using
nearest-neighbour cosine similarity. Wires the result into the L8 MCP ticket flow
as create_ticket_with_dedup: a duplicate is LINKED instead of opening a new ticket.

Run:  python scripts/dedup.py
Env:  EMBED_ENDPOINT, EMBED_KEY, EMBED_DEPLOY  (Azure AI Foundry / Azure OpenAI embedding deployment)
"""

import os
import json
import numpy as np

# In-memory vector store: list of (ticket_id, text, vector).
# Production-scale alternative: back this with the L6 Azure AI Search index.
_STORE: list[tuple[str, str, np.ndarray]] = []

# Reuse ticket_server.create_ticket semantics (INC-id, in-memory _TICKETS).
_TICKETS: dict[str, dict] = {}
_SEQ = {"n": 3000}


def _embed(texts: list[str]) -> np.ndarray:
    """Embed a list of texts with the Azure AI Foundry embedding deployment.

    The azure-ai-inference import is function-local so this file py_compiles and
    imports without the package installed (same EmbeddingsClient pattern as L4/L6).
    """
    from azure.ai.inference import EmbeddingsClient
    from azure.core.credentials import AzureKeyCredential

    client = EmbeddingsClient(
        endpoint=os.environ["EMBED_ENDPOINT"],
        credential=AzureKeyCredential(os.environ["EMBED_KEY"]),
    )
    resp = client.embed(input=texts, model=os.environ["EMBED_DEPLOY"])
    return np.array([d.embedding for d in resp.data])


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity between two 1-D vectors."""
    denom = (np.linalg.norm(a) * np.linalg.norm(b)) or 1.0
    return float(np.dot(a, b) / denom)


def load_sample_incidents(path: str = "sample_incidents.json") -> list[dict]:
    """Load the self-contained sample incident set."""
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def build_store(incidents: list[dict]) -> None:
    """Embed each incident text and populate the in-memory vector store."""
    texts = [inc["text"] for inc in incidents]
    vecs = _embed(texts)
    for inc, vec in zip(incidents, vecs):
        _STORE.append((inc["id"], inc["text"], vec))


def find_duplicate(text: str, threshold: float = 0.85) -> dict | None:
    """Return the best matching stored incident if cosine similarity >= threshold, else None.

    threshold is the precision/recall dial: too low merges distinct incidents
    (dangerous — masks a real second incident); too high misses real duplicates
    (ticket spam). Same tradeoff as L4's min_cluster_size.
    """
    if not _STORE:
        return None
    qvec = _embed([text])[0]
    best_id, best_text, best_score = None, None, -1.0
    for tid, ttext, vec in _STORE:
        score = _cosine(qvec, vec)
        if score > best_score:
            best_id, best_text, best_score = tid, ttext, score
    if best_score >= threshold:
        return {"ticket": best_id, "text": best_text, "score": round(best_score, 4)}
    return None


def _create_ticket(title: str, severity: str = "Sev2") -> dict:
    """Open an incident ticket (SIMULATED) — reuses ticket_server.create_ticket semantics."""
    _SEQ["n"] += 1
    tid = f"INC-{_SEQ['n']}"
    _TICKETS[tid] = {"id": tid, "title": title, "severity": severity, "status": "open"}
    return _TICKETS[tid]


def create_ticket_with_dedup(title: str, severity: str = "Sev2", threshold: float = 0.85) -> dict:
    """Dedup-before-create wrapper around the L8 MCP create_ticket.

    Calls find_duplicate first. If an existing ticket describes the same problem,
    LINK to it ({"status":"linked", ...}) instead of opening a duplicate. Otherwise
    create a new ticket, add it to the vector store, and return it.
    """
    match = find_duplicate(title, threshold=threshold)
    if match is not None:
        return {"status": "linked", "ticket": match["ticket"], "score": match["score"]}
    ticket = _create_ticket(title, severity)
    # Add the brand-new ticket to the store so later incidents can dedup against it.
    vec = _embed([title])[0]
    _STORE.append((ticket["id"], title, vec))
    return {"status": "created", "ticket": ticket["id"]}


def _demo() -> None:
    """Feed the 3 db-failover phrasings + 2 distinct incidents; expect 1 new db ticket,
    2 links, then 2 more new tickets (3 created, 2 linked)."""
    incidents = load_sample_incidents()
    print(f"Loaded {len(incidents)} sample incidents.")
    for inc in incidents:
        result = create_ticket_with_dedup(inc["text"])
        print(f"{inc['id']:<10} {result['status']:<8} -> {result.get('ticket')}  ({inc['text']})")
    created = sum(1 for _ in _TICKETS)
    print(f"\nTickets created: {created}")


if __name__ == "__main__":
    _demo()
```

`sample_incidents.json`
```json
[
  {"id": "INC-2001", "text": "primary database failed over to replica"},
  {"id": "INC-2002", "text": "DB cluster failover, app seeing timeouts"},
  {"id": "INC-2003", "text": "datastore promoted standby, connection errors cascading"},
  {"id": "INC-2004", "text": "cache evictions spiking, hit-rate collapsed and latency rising"},
  {"id": "INC-2005", "text": "TLS certificate for the public API expired, clients rejecting handshake"}
]
```

### Appendix B — Cleanup
```powershell
# Nothing persistent to tear down — the vector store is in-memory and dies with the process.
# Remove the compiled cache if you want a clean tree:
Remove-Item -Recurse -Force __pycache__ -ErrorAction SilentlyContinue
# No new persistent Azure resources. Resource-group teardown handled course-wide (Lab 1, Appendix D).
```
