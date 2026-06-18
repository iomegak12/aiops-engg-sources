# Block C · Lab 6b — Auto-Postmortem Generation
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block C · Lab 6b — Auto-Postmortem Generation**. Closes the knowledge loop from Lab 6: the agent that *retrieves* postmortems now also *writes* one and indexes it for future RCAs to retrieve. Sibling labs in this block: Lab 5 — Single-Agent RCA, Lab 6 — Knowledge-Grounded RCA (RAG), Lab 7 — Multi-Agent RCA. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Self-contained:** Step 0 re-derives all state, regenerates the storm, and sets the Foundry + Search + embedding env vars. The timeline is built from the storm telemetry; the root-cause line and KQL helper are imported from `rca_agent.py` (repo root). The new postmortem is written into the **same** `aiops-knowledge` index L6 built — reuse that index; you do not rebuild it here. One Python artifact: `postmortem.py` (Appendix A / repo root).

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L6b · Auto-Postmortem Generation
**Module 4 (advanced) · Block C · 85 min · Advanced · Agentic**

**[PRE-CLASS]** **setup**
- Reuse the **Azure AI Search** index `aiops-knowledge` and the **embedding deployment** from L6, plus the L5/L6 **chat deployment** (Foundry). No new Azure resource is provisioned in this lab — confirm the L6 index still exists and answers a portal search.
- Confirm the lab venv has `azure-search-documents`, `azure-ai-inference`, `azure-identity`, `agent-framework`, plus the L5/Lab 1 deps. The artifact `postmortem.py` is in `scripts/` (code) / `data/` (JSON) / Appendix A — nothing in an external bundle.
- **Dry-run `postmortem.py --no-index` once** so the live demo shows a clean JSON postmortem before the write-back. Agents are nondeterministic — knowing the typical shape keeps the demo calm.
- Decide your **write-back policy for the room**: write straight to the shared index, or have each participant use a unique `--doc-id` (e.g., their initials) so the demo index doesn't collide. Note the auto-PM doc is trivially deletable (Appendix B).

**[INSTRUCTOR]** **Timebox (85 min):** Brief 0:00–0:06 · Build the timeline 0:06–0:22 · Postmortem agent 0:22–0:42 · Generate + inspect 0:42–0:58 · Write-back to the index 0:58–1:12 · Close the loop 1:12–1:22 · Wrap 1:22–1:25.

---

### Objectives
By the end, participants can: assemble a resolved incident's **timeline** from telemetry (time-ordered KQL over the storm by `incident_id`); build a **postmortem agent** that turns that timeline + a root-cause line into a **structured postmortem** (title, summary, root_cause, timeline[], impact, action_items[]); **embed and write the postmortem back** into the L6 `aiops-knowledge` index as a new document; **confirm the next grounded RCA retrieves it**; and articulate the **guardrails** that keep an auto-write loop from polluting the knowledge base.

**[INSTRUCTOR]** Frame the loop in human terms: *"In L6 the agent finally read your wiki. But who writes the wiki? After every incident, someone is supposed to write a postmortem and someone never does — so the next on-call repeats the same investigation from scratch. Today the agent that read PM-2025-11 in L6 writes PM-AUTO-001 itself, and files it where the next RCA will find it. The system that reads postmortems now writes them. That's a learning loop — the knowledge base compounds instead of decaying."*

---

### Scenario
**[PARTICIPANT]** The `db` failover incident from L5/L6 is **resolved**. The on-call diagnosed it (L5), grounded the fix in the runbook and the old postmortem (L6), and restored service. Now the boring-but-critical part: capture what happened so the *next* engineer benefits. Instead of a blank wiki page, your postmortem agent reads the incident's own telemetry timeline, drafts a structured postmortem grounded in that timeline, and files it into the same knowledge index L6 retrieves from — so the loop you built in L6 now feeds itself.

---

### Architecture / flow

```mermaid
flowchart TD
    STORM["Resolved incident telemetry<br/>(traces · storm.py, incident_id)"] --> TL["gather_timeline()<br/>KQL: ordered alerts"]
    RCA["rca_agent.py<br/>root-cause line"] --> PM
    TL --> PM["Postmortem Agent (ChatAgent on Foundry)<br/>structured JSON"]
    PM --> WB["write_to_index()<br/>embed + upload"]
    WB --> IDX["Azure AI Search 'aiops-knowledge'<br/>(the L6 index)"]
    IDX -->|"next RCA retrieves it"| L6["L6 search_knowledge()<br/>grounded RCA"]
    L6 -.->|"reads postmortems"| IDX
```

**[INSTRUCTOR]** *"Trace the cycle on the board: L6's `search_knowledge` reads from the index (dashed arrow); L6b's `write_to_index` writes back to the same index (solid arrows). Same index, both directions. That cycle is the whole point — and it's also the danger, which is why Step 5 is about guardrails, not features."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** Re-derives all state, regenerates the storm, and sets the Foundry + Search + embedding env vars `postmortem.py` reads.
```powershell
$RG     = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN   = az monitor app-insights component show  -g $RG --query "[0].connectionString" -o tsv
$LAW_ID = az monitor log-analytics workspace list -g $RG --query "[0].customerId"        -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:LAW_ID = $LAW_ID                                       # rca_agent.py tools read this

# Foundry chat + embeddings (reuse the L5/L6 deployments)
$env:FOUNDRY_ENDPOINT = "<https://<your-foundry>.openai.azure.com>"
$env:CHAT_DEPLOY      = "gpt-4o"
$env:FOUNDRY_KEY      = "<key>"
$env:EMBED_ENDPOINT   = "<https://<your-foundry>.openai.azure.com>"
$env:EMBED_KEY        = "<key>"
$env:EMBED_DEPLOY     = "text-embedding-3-small"

# Azure AI Search (the SAME service + index L6 built)
$env:SEARCH_ENDPOINT  = "<https://<your-search>.search.windows.net>"
$env:SEARCH_KEY       = "<admin-key>"

az login                                                    # DefaultAzureCredential (telemetry tools)
python scripts/storm.py --incident db-failover --count 120          # regenerate the resolved incident
Write-Host "Bootstrap OK. LAW_ID=$LAW_ID"
```

**[CHECKPOINT]** **0:** all `$env:` values set, `.env` written, and `storm.py` reports `Emitted 120 alerts`. Allow 2–5 min for ingestion before Step 1.

**[TIP]** The `aiops-knowledge` index, the embeddings client, and `runbooks.json` are all carried over from L6 — this lab **adds** a document to that index, it does not rebuild it. If L6's index was torn down, re-run L6 Step 1–2 first.

---

### Step 1 · Build the incident timeline

**[PARTICIPANT]** Assemble the resolved incident's timeline straight from the storm telemetry: a KQL query over `traces`, filtered to the `db-failover` incident's `alert_storm` signal, projected as time-ordered alerts. In **Application Insights → Logs**:
```kusto
let Alerts = traces
  | where timestamp > ago(60m)
      and tostring(customDimensions.signal_type) == "alert_storm"
      and tostring(customDimensions.incident_id) == "db-failover";
Alerts
| project timestamp,
          service  = tostring(customDimensions.alert_service),
          severity = tostring(customDimensions.alert_severity),
          alert    = tostring(customDimensions.alert_name)
| order by timestamp asc
| take 50
```

**[CHECKPOINT]** **1:** the result is an ordered list — the **`db` "DB failover initiated"** alert (severity 1) first, then the downstream `api`/`cache`/`queue` degradations. That ordering *is* the spine of the postmortem.

**[INSTRUCTOR]** *"This is why we emitted the storm spread over a time window back in L3 — the records carry real emission times, so `order by timestamp asc` reconstructs the actual cascade. The postmortem agent never sees raw telemetry; it sees this clean, ordered, factual timeline. Garbage timeline in, garbage postmortem out — so the KQL projection is part of the quality story."*

**[TIP]** In `postmortem.py` the same query runs in-workspace via `rca_agent._run_kql`, where the table is `AppTraces` and `customDimensions` is `Properties` — the portal **Logs** form above uses `traces` / `customDimensions`. One KQL code path, two table-name dialects (same note as L5 Appendix B).

---

### Step 2 · The postmortem agent

**[PARTICIPANT]** A `ChatAgent` (Foundry chat client from env) with a strict instruction and an explicit JSON template. It receives the timeline + a root-cause line and emits **only** structured JSON.
```python
import os, json, asyncio
from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient

def build_postmortem(timeline: list[dict], root_cause: str) -> dict:
    agent = ChatAgent(
        chat_client=AzureOpenAIChatClient(
            endpoint=os.environ["FOUNDRY_ENDPOINT"],
            deployment_name=os.environ["CHAT_DEPLOY"],
            api_key=os.environ["FOUNDRY_KEY"]),
        name="postmortem-writer",
        instructions=(
            "You are an SRE writing an incident postmortem. Given an incident TIMELINE "
            "(time-ordered alerts) and a ROOT-CAUSE line, produce a postmortem as STRICT "
            "JSON with exactly these fields: "
            '{"title": str, "summary": str, "root_cause": str, '
            '"timeline": [str], "impact": str, "action_items": [str]}. '
            "Be factual and concise. Every timeline entry and impact claim MUST be "
            "grounded in the provided timeline — cite the services and alerts that "
            "actually appear. Do NOT invent events, services, metrics, or owners that "
            "are not in the input. Respond ONLY with the JSON object, no prose."),
    )
    prompt = ("ROOT-CAUSE:\n" + root_cause + "\n\n"
              "TIMELINE (oldest first):\n" + json.dumps(timeline, default=str, indent=2))

    async def _run() -> str:
        result = await agent.run(prompt)
        return result.text

    return json.loads(asyncio.run(_run()))
```

**[CHECKPOINT]** **2:** `build_postmortem` is defined and the instruction pins **exactly six fields**, "cite the timeline," and "do NOT invent."

**[INSTRUCTOR]** Underline the two grounding clauses — they are the same reliability levers as L6's anti-hallucination line: *"'Every claim MUST be grounded in the timeline' and 'do NOT invent owners or metrics' — without those, the model writes a beautiful, plausible postmortem citing a Sev1 on a `payments` service that never appeared. A confident fabricated postmortem is worse than no postmortem, because in Step 4 we file it where the next RCA trusts it."*

---

### Step 3 · Generate the postmortem

**[PARTICIPANT]** Gather the timeline, derive the root-cause line from the L5 tools, generate, and print the structured JSON. (Generate only — no write-back yet.)
```powershell
python scripts/postmortem.py --incident db-failover --no-index
```
*(Equivalently, in Python: `pm = build_postmortem(gather_timeline("db-failover"), _root_cause_line("db-failover")); print(json.dumps(pm, indent=2))`.)*

**[CHECKPOINT]** **3:** the printed JSON has all six fields; `root_cause` **names the database failover**; `timeline[]` follows the Step 1 ordering (db first, then downstream); and `action_items[]` are **grounded in the timeline** (e.g., "verify replica `sql-order-02` promoted," "flush stale cache connections," "automate connection-flush on failover") — not generic SRE boilerplate.

**[INSTRUCTOR]** *"Read the action items aloud against the timeline. Every one should trace to something that actually happened — a db failover, a cache degradation. If you see an action item about a service that isn't in the timeline, that's the fabrication failure mode live in the room; it's exactly what the L12 groundedness evaluator (stretch goal 2) would flag."*

**[TASK]** Predict: will the agent's `timeline[]` field exactly match the Step 1 KQL ordering, or paraphrase it? Run it twice — does the JSON stay stable?

**[ANSWER]** the agent should preserve the **ordering** (db root first) but will **paraphrase** each entry into prose ("01:02 — primary db failover initiated (Sev1)"), and wording varies run to run — that's normal agentic nondeterminism. What must stay stable is the **db root cause** and the **set of services** mentioned (those are grounded facts); if the *services* drift between runs, that's a grounding-reliability signal you'd catch systematically with L12's evaluation.

---

### Step 4 · Write the postmortem back to the index

**[PARTICIPANT]** Embed the postmortem text and upload it as a **new document** into the L6 `aiops-knowledge` index — `id` like `PM-AUTO-001`, `category` `"postmortem"`, `source` tagged auto-generated for provenance. This reuses the L6 `SearchClient` + embeddings pattern.
```python
import os
from azure.core.credentials import AzureKeyCredential
from azure.ai.inference import EmbeddingsClient
from azure.search.documents import SearchClient

def write_to_index(postmortem: dict, doc_id: str = "PM-AUTO-001") -> dict:
    title = postmortem.get("title", "Auto-generated postmortem")
    content = "\n".join(p for p in [
        postmortem.get("summary", ""),
        "Root cause: " + postmortem.get("root_cause", ""),
        "Timeline: " + "; ".join(postmortem.get("timeline", [])),
        "Impact: " + postmortem.get("impact", ""),
        "Action items: " + "; ".join(postmortem.get("action_items", [])),
    ] if p)

    emb = EmbeddingsClient(endpoint=os.environ["EMBED_ENDPOINT"],
                           credential=AzureKeyCredential(os.environ["EMBED_KEY"]))
    vec = emb.embed(input=[title + "\n" + content],
                    model=os.environ["EMBED_DEPLOY"]).data[0].embedding

    doc = {"id": doc_id, "title": title, "content": content,
           "source": f"auto/{doc_id}",          # provenance: auto-generated
           "category": "postmortem", "contentVector": vec}

    SearchClient(os.environ["SEARCH_ENDPOINT"], "aiops-knowledge",
                 AzureKeyCredential(os.environ["SEARCH_KEY"])).upload_documents([doc])
    return doc
```
Then run the full pipeline (generate **and** index):
```powershell
python scripts/postmortem.py --incident db-failover --doc-id PM-AUTO-001
```

**[CHECKPOINT]** **4:** the run prints `Indexed postmortem 'PM-AUTO-001' ...`, and a portal search for **"db failover"** now returns `PM-AUTO-001` alongside the seed `PM-2025-11` — same shape as the L6 corpus docs (`id`/`title`/`content`/`source`/`category`/`contentVector`), so L6's `search_knowledge` reads it with no code change.

**[INSTRUCTOR]** *"Note the `source` field: `auto/PM-AUTO-001`. That one string is provenance — it lets every downstream consumer tell an auto-generated postmortem from a human-authored one (`wiki/PM-2025-11`). When we talk guardrails in a second, provenance tagging is the cheapest one and we already did it."*

---

### Step 5 · Close the loop

**[PARTICIPANT]** Re-run the L6 grounded retrieval and confirm the **new** auto-postmortem is now retrievable — the write you just did feeds the read L6 depends on.
```python
from rca_agent import _run_kql   # only to prove env is live; retrieval below is L6's tool
# Reuse L6's search_knowledge (Appendix B of L6 / repo) against the same index:
hits = search_knowledge("db failover cascade")
for h in hits:
    print(h["source"], "—", h["title"])
```
*(Or run the full L6 grounded agent on "Alert volume on 'api' is anomalous. Find the root cause and tell me how to fix it." and read which sources it cites.)*

**[CHECKPOINT]** **5:** `search_knowledge("db failover cascade")` returns **`auto/PM-AUTO-001`** among the top hits (next to `wiki/RB-014` and `wiki/PM-2025-11`). The loop is closed: L6b wrote a postmortem, L6's retrieval found it.

**[INSTRUCTOR]** *"This is the compounding effect. Today the KB had one human postmortem; now it has two, and the second cost an engineer zero minutes. Run this over a year of incidents and the agent's grounding gets richer every week — provided the postmortems are good. Which is the whole problem with a write-back loop, and our task."*

**[TASK]** A write-back loop can *pollute* the very knowledge base it learns from — a bad auto-postmortem becomes grounding for the next RCA, which produces a worse postmortem, and so on. What guardrail(s) stop the loop from degrading the KB?

**[ANSWER]** four complementary guardrails, none sufficient alone:
1. **Human review / approval before indexing** — generate as a *draft*, require a person to approve before `write_to_index` runs (the highest-value gate; ties to the human-in-the-loop approval pattern in L7/L10). Make the write opt-in, never automatic.
2. **A quality / groundedness eval gate** — score the postmortem against the timeline (is every claim grounded? no invented services?) and refuse to index below a threshold (ties directly to **L12**'s evaluation harness).
3. **Dedup against existing PMs** — before writing, search the index for a near-duplicate of this incident; update or skip rather than piling on `PM-AUTO-001..n` for the same recurring failure (ties to the MCP/ticketing dedup idea behind L8).
4. **Provenance tagging** — the `source="auto/..."` field (already set) lets retrieval and humans distinguish auto from human content, weight it, or filter it out — so a bad auto-PM never silently masquerades as vetted institutional knowledge.

---

### Expected end state
**[PARTICIPANT]** A KQL-built incident timeline; a postmortem agent that emits a strict six-field structured postmortem grounded in that timeline; the postmortem `PM-AUTO-001` embedded and written into the L6 `aiops-knowledge` index with auto-provenance; and a confirmed closed loop — L6's `search_knowledge` retrieves the postmortem L6b just wrote.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Empty timeline | Storm not ingested / wrong `incident_id` | Re-run Step 0's `storm.py --incident db-failover`; wait 2–5 min; confirm filter `incident_id == "db-failover"` |
| `KeyError: 'LAW_ID'` | Step 0 not run in this shell | Re-run Step 0 (sets `$env:LAW_ID`) |
| `json.loads` fails on agent output | Model wrapped JSON in prose / code fence | Reinforce "Respond ONLY with the JSON object"; lower temperature; strip ```` ```json ```` fences before parsing |
| Postmortem invents a service | Grounding clause too weak | Strengthen "do NOT invent … not in the input"; add the L12 groundedness check (stretch 2) |
| Upload fails: field unknown | Doc shape differs from L6 index schema | Match L6 fields exactly: `id/title/content/source/category/contentVector` |
| Vector dims mismatch on upload | Embedding model differs from index `DIM` | Use the **same** `EMBED_DEPLOY` L6 built the index with (1536 for `text-embedding-3-small`) |
| Auth errors | Search / Foundry / embed creds wrong | Verify `$env:SEARCH_*`, `$env:FOUNDRY_*`, `$env:EMBED_*` |
| Loop retrieves nothing new | Wrote to a different index/service | Confirm `SEARCH_ENDPOINT` + index name match L6's `aiops-knowledge` |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. **Require human approval before indexing.** Make `--no-index` the default; print the draft and only write on an explicit `--approve` flag (or an interactive y/n). This turns the loop from automatic into human-in-the-loop — the single most important guardrail.
2. **Add a groundedness check** with the **L12** evaluator: before writing, score each postmortem claim against the timeline and refuse to index below a threshold; print the failing claims.
3. **Auto-link the PM to the ticket** from **L8** — pull the incident's ticket id (the MCP ticket tool) and add a `ticket` field / cross-link so the postmortem and the ticket reference each other.
4. **Dedup vs existing PMs** — before writing, `search_knowledge(title)`; if a high-scoring postmortem for this incident already exists, **update** it (same `id`) instead of creating `PM-AUTO-002`, so recurring failures don't flood the KB.

**[ANSWER]** (task 1 — approval gate):
```python
pm = build_postmortem(gather_timeline(inc), _root_cause_line(inc))
print(json.dumps(pm, indent=2))
if input("Index this postmortem? [y/N] ").strip().lower() == "y":
    write_to_index(pm, doc_id)        # write only on explicit human approval
else:
    print("Discarded — not indexed.")
```

---

### Self-check
**[PARTICIPANT]** 1. Why build the postmortem from a telemetry timeline instead of free-text notes? 2. What makes this a *learning loop* rather than just "another agent"? 3. Why tag `source="auto/..."`? 4. What's the failure mode of an unguarded write-back loop, and which later labs mitigate it? 5. Why must the postmortem match the L6 index schema exactly?

**[ANSWER]** (1) The timeline is **grounded, factual, and ordered** — it anchors the postmortem to what actually happened, so the agent summarizes real events instead of inventing a plausible narrative (same grounding principle as L6's retrieval). (2) The output is written **back into the same knowledge base the system reads from** — L6 retrieves it on the next incident, so the KB compounds; capability grows from use, not just from code. (3) **Provenance** — it lets retrieval and humans distinguish auto-generated from human-vetted knowledge, so a weak auto-PM can be weighted, reviewed, or filtered rather than silently trusted. (4) A bad auto-postmortem becomes grounding for the next RCA → worse output → worse postmortem (KB pollution / model collapse in miniature); mitigated by human approval (L7/L10), a groundedness/quality gate (**L12**), and dedup + provenance. (5) L6's `search_knowledge` and the index expect fixed fields (`id/title/content/source/category/contentVector`) sized to one embedding dim — a mismatched doc either rejects on upload or becomes unretrievable.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"Step back and see the cycle you just closed. L6 taught the agent to **read** postmortems; L6b taught it to **write** them and file them where the reader looks. The knowledge base is no longer a static asset that decays between incidents — it compounds, every incident leaving the next on-call better-equipped. And you saw the catch: a write loop without guardrails poisons itself, which is exactly why L12 (evaluating generated quality) and a human approval gate aren't optional. **Keep your index and `postmortem.py` — `PM-AUTO-001` stays in the KB; it's part of the capstone deliverable.** Next, in L7, we stop asking one agent to do everything and split RCA across a **team** of specialists — triage, infra, database, network — coordinated by handoff and Magentic patterns."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — `postmortem.py` (complete, in `scripts/` (code) / `data/` (JSON))
The full file gathers the timeline via `rca_agent._run_kql`, defines `build_postmortem` (the postmortem agent), `write_to_index` (embed + upload to the L6 index), and a `main()` CLI. All `agent_framework` / `azure-search` / `azure-ai-inference` imports are kept **inside the functions** that use them, so the module imports even where those packages are absent.
```python
#!/usr/bin/env python
"""
postmortem.py - auto-generate a structured postmortem from a resolved incident and
index it back into the L6 knowledge base (closing the read/write knowledge loop).

Self-contained: it reads the alert storm Lab 3 emits (via storm.py) from the Log
Analytics workspace, builds a time-ordered TIMELINE for one incident_id, asks a
Foundry ChatAgent to turn that timeline + a root-cause line into a structured
postmortem (title, summary, root_cause, timeline[], impact, action_items[]), then
embeds and uploads it as a new document into the L6 "aiops-knowledge" Search index.
The next grounded RCA (L6) can then retrieve this auto-postmortem.

Environment (set by the lab Step 0 bootstrap; run `az login` first):
    LAW_ID            Log Analytics workspace customer id (GUID)
    FOUNDRY_ENDPOINT  Azure OpenAI / Foundry endpoint
    CHAT_DEPLOY       chat deployment name (must support function calling)
    FOUNDRY_KEY       api key for the chat deployment
    SEARCH_ENDPOINT   Azure AI Search endpoint (the L6 service)
    SEARCH_KEY        Azure AI Search admin key
    EMBED_ENDPOINT    embeddings endpoint (Foundry)
    EMBED_KEY         embeddings api key
    EMBED_DEPLOY      embeddings deployment name (e.g. text-embedding-3-small)

All agent-framework / azure-search / azure-ai-inference imports are kept INSIDE the
functions that use them, so this module imports (and py_compiles) even where those
packages are not installed. The telemetry timeline reuses rca_agent._run_kql.
"""
import json
import os

INDEX_NAME = "aiops-knowledge"


def gather_timeline(incident_id: str = "db-failover") -> list[dict]:
    """Build the time-ordered alert timeline for one incident from the storm telemetry.

    KQL over the App Insights `traces` (AppTraces in-workspace), filtered to this
    incident's alert_storm signal, projected as ordered (time, service, severity,
    alert_name) rows. Reuses rca_agent._run_kql so there is one KQL code path."""
    from rca_agent import _run_kql

    kql = f"""
    let Alerts = AppTraces
        | where TimeGenerated > ago(60m)
            and tostring(Properties.signal_type) == "alert_storm"
            and tostring(Properties.incident_id) == "{incident_id}";
    Alerts
    | project TimeGenerated,
              service  = tostring(Properties.alert_service),
              severity = tostring(Properties.alert_severity),
              alert    = tostring(Properties.alert_name)
    | order by TimeGenerated asc
    | take 50
    """
    return _run_kql(kql)


def _root_cause_line(incident_id: str) -> str:
    """A one-line root cause for the incident, derived from the L5 RCA tools.

    We don't re-run the full agent here (that costs tokens and is nondeterministic);
    the earliest db alert plus its recent errors is the grounded root-cause signal
    the postmortem agent is asked to expand on."""
    from rca_agent import get_recent_errors

    errors = get_recent_errors("db")
    first = errors[0]["alert"] if errors else "DB failover initiated"
    return f"Primary database failover ({first}) cascaded to downstream services."


def build_postmortem(timeline: list[dict], root_cause: str) -> dict:
    """Ask a Foundry ChatAgent to turn the timeline + root cause into a structured
    postmortem. Returns a dict with title, summary, root_cause, timeline,
    impact, action_items. Factual, grounded in the timeline, no invention."""
    import asyncio
    from agent_framework import ChatAgent
    from agent_framework.azure import AzureOpenAIChatClient

    agent = ChatAgent(
        chat_client=AzureOpenAIChatClient(
            endpoint=os.environ["FOUNDRY_ENDPOINT"],
            deployment_name=os.environ["CHAT_DEPLOY"],
            api_key=os.environ["FOUNDRY_KEY"]),
        name="postmortem-writer",
        instructions=(
            "You are an SRE writing an incident postmortem. Given an incident TIMELINE "
            "(time-ordered alerts) and a ROOT-CAUSE line, produce a postmortem as STRICT "
            "JSON with exactly these fields: "
            '{"title": str, "summary": str, "root_cause": str, '
            '"timeline": [str], "impact": str, "action_items": [str]}. '
            "Be factual and concise. Every timeline entry and impact claim MUST be "
            "grounded in the provided timeline — cite the services and alerts that "
            "actually appear. Do NOT invent events, services, metrics, or owners that "
            "are not in the input. Respond ONLY with the JSON object, no prose."),
    )

    prompt = (
        "ROOT-CAUSE:\n" + root_cause + "\n\n"
        "TIMELINE (oldest first):\n" + json.dumps(timeline, default=str, indent=2)
    )

    async def _run() -> str:
        result = await agent.run(prompt)
        return result.text

    raw = asyncio.run(_run())
    return json.loads(raw)


def write_to_index(postmortem: dict, doc_id: str = "PM-AUTO-001") -> dict:
    """Embed the postmortem text and upload it as a new document into the L6
    'aiops-knowledge' Search index, so future grounded RCAs can retrieve it.

    Reuses the L6 SearchClient + embeddings pattern. The new doc is tagged
    category 'postmortem' and source 'auto/<doc_id>' (provenance: auto-generated)."""
    from azure.core.credentials import AzureKeyCredential
    from azure.ai.inference import EmbeddingsClient
    from azure.search.documents import SearchClient

    title = postmortem.get("title", "Auto-generated postmortem")
    body_parts = [
        postmortem.get("summary", ""),
        "Root cause: " + postmortem.get("root_cause", ""),
        "Timeline: " + "; ".join(postmortem.get("timeline", [])),
        "Impact: " + postmortem.get("impact", ""),
        "Action items: " + "; ".join(postmortem.get("action_items", [])),
    ]
    content = "\n".join(p for p in body_parts if p)

    emb = EmbeddingsClient(
        endpoint=os.environ["EMBED_ENDPOINT"],
        credential=AzureKeyCredential(os.environ["EMBED_KEY"]))
    vec = emb.embed(input=[title + "\n" + content],
                    model=os.environ["EMBED_DEPLOY"]).data[0].embedding

    doc = {
        "id": doc_id,
        "title": title,
        "content": content,
        "source": f"auto/{doc_id}",       # provenance: auto-generated, not human-authored
        "category": "postmortem",
        "contentVector": vec,
    }

    sc = SearchClient(os.environ["SEARCH_ENDPOINT"], INDEX_NAME,
                      AzureKeyCredential(os.environ["SEARCH_KEY"]))
    sc.upload_documents([doc])
    return doc


def main():
    import argparse

    ap = argparse.ArgumentParser(description="Auto-generate and index an incident postmortem.")
    ap.add_argument("--incident", default="db-failover", help="incident_id to summarize")
    ap.add_argument("--doc-id", default="PM-AUTO-001", help="id for the new index document")
    ap.add_argument("--no-index", action="store_true",
                    help="generate and print only; do not write back to the search index")
    args = ap.parse_args()

    timeline = gather_timeline(args.incident)
    if not timeline:
        print(f"No timeline rows for incident '{args.incident}'. "
              "Run storm.py and allow 2-5 min for ingestion, then retry.")
        return

    root_cause = _root_cause_line(args.incident)
    postmortem = build_postmortem(timeline, root_cause)
    print(json.dumps(postmortem, indent=2))

    if not args.no_index:
        doc = write_to_index(postmortem, args.doc_id)
        print(f"\nIndexed postmortem '{doc['id']}' (category={doc['category']}, "
              f"source={doc['source']}) into '{INDEX_NAME}'.")


if __name__ == "__main__":
    main()
```

### Appendix B — Cleanup
```powershell
# No new persistent Azure resource is created in this lab (it reuses the L6 Search index).
# The auto-generated postmortem doc is part of the capstone KB — keep it by default.
# To remove just the auto-PM from the index (e.g., to reset a shared demo index):
python -c "import os; from azure.core.credentials import AzureKeyCredential; from azure.search.documents import SearchClient; SearchClient(os.environ['SEARCH_ENDPOINT'], 'aiops-knowledge', AzureKeyCredential(os.environ['SEARCH_KEY'])).delete_documents([{'id': 'PM-AUTO-001'}])"
# The shared Search service itself is torn down course-wide (L6 Appendix C).
```
