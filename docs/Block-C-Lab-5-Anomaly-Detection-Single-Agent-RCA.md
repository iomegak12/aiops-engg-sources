# Block C · Lab 5 — Anomaly Detection & Single-Agent RCA
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block C · Lab 5 — Anomaly Detection & Single-Agent RCA**. First agentic lab. Sibling labs in this block: Lab 6 — Knowledge-Grounded RCA (RAG), Lab 7 — Multi-Agent RCA, Lab 8 — MCP Tool Integration. Builds on Block A/B telemetry. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Self-contained:** this lab needs only the Block A resource group (Log Analytics + App Insights) and a Foundry chat deployment. Step 0 re-derives all state and regenerates the anomaly itself by running `storm.py` (Lab 3). The agent tools live in the complete, runnable `rca_agent.py` (Appendix B / repo root) — reused by Labs 6–8 via import.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L5 · Anomaly Detection & Single-Agent RCA
**Module 4 · Block C · 85 min · Core · Agentic**

**[PRE-CLASS]** **setup**
- This is the **first agent lab** — provision a **chat model deployment** in Azure AI Foundry (e.g., `gpt-4o` / `gpt-4.1`) that **supports function calling**, and share endpoint + deployment name. Model provisioning is the #1 start-staller.
- Confirm `agent-framework` and `agent-framework-devui` are installed, plus the Lab 1/3/4 deps (`azure-monitor-opentelemetry`, `azure-monitor-query`, `azure-identity`, `python-dotenv`). Verify `devui --version` resolves and port 8080 is free.
- The data assets (`topology.json`, `changes.json`) and the agent (`rca_agent.py`) are in `scripts/` (code) / `data/` (JSON) and reproduced in Appendix A/B — nothing is hidden in an external bundle.
- **Dry-run the agent once.** Agents are nondeterministic — tool-call order and wording vary between runs, and each run costs tokens. Knowing your run's typical shape keeps the live demo calm.

**[INSTRUCTOR]** **Timebox (85 min):** Brief 0:00–0:06 · Detect anomaly 0:06–0:25 · Topology + tools 0:25–0:45 · Build & run agent 0:45–1:10 · DevUI inspect 1:10–1:20 · Wrap 1:20–1:25.

---

### Objectives
By the end, participants can: detect anomalies on a metric with a **pre-built** detector (`series_decompose_anomalies()`); represent a **service topology** the agent can query; build a **Foundry RCA agent** equipped with telemetry + topology **tools**; have it reason across the topology to a **probable root cause with evidence**; and **inspect the agent's reasoning and tool calls in DevUI**.

**[INSTRUCTOR]** Tie straight back to L1: *"In Lab 1 you stitched a request to its logs and exception by hand and called it root-cause analysis. Today you build an agent that does that reasoning itself — decides which questions to ask, asks them via tools, and concludes. You're automating the thing you did manually on Day 1."*

---

### Scenario
**[PARTICIPANT]** An anomaly detector flags a **surge of alert activity concentrated on the `api` tier** (the most downstream-affected service in the storm). But `api` is rarely the real culprit — it sits atop a dependency chain. Your RCA agent must investigate: walk `api`'s dependencies, check each for recent errors and changes, and name the single most likely **root-cause** service — with evidence, not a guess. (The storm's true root is `db`.)

---

### Architecture / flow

```mermaid
flowchart TD
    M["Alert storm in App Insights<br/>(traces · from Lab 3 storm.py)"] --> AD["Pre-built anomaly detection<br/>series_decompose_anomalies()"]
    AD --> AGENT["RCA Agent<br/>(Microsoft Agent Framework on Foundry)"]
    subgraph TOOLS["Agent tools (rca_agent.py)"]
        T1["detect_anomalies()"]
        T2["get_topology()"]
        T3["get_recent_errors()"]
        T4["get_recent_changes()"]
    end
    AGENT <-->|"function calling"| TOOLS
    AGENT --> RC["Probable root cause<br/>+ cited evidence"]
    AGENT --> DEVUI["DevUI<br/>reasoning + tool-call trace"]
```

**[INSTRUCTOR]** The key idea to land: *"The agent isn't running a fixed script. It calls a tool, **reads the result, and decides what to do next**. That adaptive loop — observe, decide, act — is what makes it an agent rather than a query."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** This lab is **self-contained** — even in a brand-new shell on a later day, this step re-derives everything and **regenerates the anomaly** so there's real data to investigate.

```powershell
$RG     = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN   = az monitor app-insights component show  -g $RG --query "[0].connectionString" -o tsv
$LAW_ID = az monitor log-analytics workspace list -g $RG --query "[0].customerId"        -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:LAW_ID = $LAW_ID                                       # rca_agent.py tools read this

# Foundry chat model (must support function calling)
$env:FOUNDRY_ENDPOINT = "<https://<your-foundry>.openai.azure.com>"
$env:CHAT_DEPLOY      = "gpt-4o"
$env:FOUNDRY_KEY      = "<key>"

az login                                                    # DefaultAzureCredential (telemetry tools)
python scripts/storm.py --incident db-failover --count 120          # regenerate the anomaly to investigate
Write-Host "Bootstrap OK. LAW_ID=$LAW_ID"
```

**[CHECKPOINT]** **0:** `.env` exists, `$env:LAW_ID` / `$env:CHAT_DEPLOY` are set, and `storm.py` reports `Emitted 120 alerts`. Allow 2–5 min for ingestion before Step 1.

**[TIP]** `storm.py` is the same self-contained generator from Lab 3 (Appendix A there). It emits the alert storm into App Insights `traces`; the tools in `rca_agent.py` read it back as `AppTraces`.

---

### Step 1 · Detect the anomaly (pre-built model)

**[PARTICIPANT]** Use the KQL native anomaly detector on the storm's per-service alert volume — no model to train or deploy. In **Application Insights → Logs**:
```kusto
let s = traces
  | where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "alert_storm"
  | make-series n = count() default=0 on timestamp from ago(20m) to now() step 10s
      by service = tostring(customDimensions.alert_service);
s
| extend (anomalies, score, baseline) = series_decompose_anomalies(n, 1.5)
| mv-expand timestamp to typeof(datetime), n to typeof(double),
            anomalies to typeof(double), score to typeof(double)
| where anomalies > 0
| summarize score = round(max(score), 2) by service
| order by score desc
```

**[CHECKPOINT]** **1:** the downstream services (`api`, `cache`, `queue`) show anomalous alert volume with non-zero scores — `api` typically tops the list.

**[INSTRUCTOR]** *"`series_decompose_anomalies` is a **pre-built model**: it decomposes the series into seasonal + trend + residual, and flags points whose residual exceeds the sensitivity threshold (1.5 here). No training, no deployment — Azure ships it in KQL. This is the 'detect' that precedes 'diagnose.'"*

**[TASK]** raise the sensitivity argument from `1.5` to `3.0`. More or fewer anomalies? What's the operational tradeoff?

**[ANSWER]** a **higher** threshold flags **fewer** points (only larger deviations). Tradeoff: high sensitivity (low threshold) catches subtle issues but risks false positives and alert fatigue; low sensitivity (high threshold) is quieter but can miss early/slow degradations. It's the same precision/recall dial as the clustering `min_cluster_size` in L4 — tuned to how much noise the team tolerates.

---

### Step 2 · The topology and tools

**[PARTICIPANT]** The agent needs callable tools. These are plain typed Python functions with docstrings — the framework exposes them as function-calling tools. They live complete in `rca_agent.py`; here's the substance:
```python
import json, os
from azure.identity import DefaultAzureCredential
from azure.monitor.query import LogsQueryClient

TOPO    = json.load(open("data/topology.json"))     # {"api": {"depends_on": ["db","cache"]}, ...}
CHANGES = json.load(open("data/changes.json"))      # simulated change feed
_logs   = LogsQueryClient(DefaultAzureCredential())
_WS     = os.environ["LAW_ID"]

def detect_anomalies(metric: str = "alert_volume") -> list[dict]:
    """Return services with anomalous recent alert volume (the Step 1 KQL), ranked by score."""
    # ... runs the series_decompose_anomalies query against AppTraces; see rca_agent.py

def get_topology(service: str) -> dict:
    """Return the upstream dependencies (depends_on) and tier of a service."""
    return TOPO.get(service, {})

def get_recent_errors(service: str) -> list[dict]:
    """Return recent alert/error messages for a service from the telemetry store."""
    # ... KQL: AppTraces | where alert_service == service | take 5; see rca_agent.py

def get_recent_changes(service: str) -> list[dict]:
    """Return recent deployments or config changes for a service (change feed)."""
    return [c for c in CHANGES if c["service"] == service]
```

**[CHECKPOINT]** **2:** each function returns sensible data when called directly — e.g., `get_topology("api")` lists `db` and `cache`; `get_recent_errors("db")` returns the `DB failover initiated` alert.

**[INSTRUCTOR]** *"Why tools instead of pasting all telemetry into the prompt? Three reasons: context limits (you can't fit a day of logs), **freshness** (tools fetch live data at reasoning time), and **auditability** (every tool call is logged — you can prove what the agent looked at). Tools are how agents stay grounded."*

---

### Step 3 · Build the RCA agent

**[PARTICIPANT]** Assemble the agent with its instructions and tools. `rca_agent.py` packages this as `build_rca_agent()`; the explicit form:
```python
import asyncio
from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient
from rca_agent import detect_anomalies, get_topology, get_recent_errors, get_recent_changes

agent = ChatAgent(
    chat_client=AzureOpenAIChatClient(
        endpoint=os.environ["FOUNDRY_ENDPOINT"],
        deployment_name=os.environ["CHAT_DEPLOY"],
        api_key=os.environ["FOUNDRY_KEY"]),
    name="rca-agent",
    instructions=(
        "You are an SRE root-cause analysis agent. Given an anomalous service, "
        "investigate by walking its dependency topology and checking each dependency's "
        "recent errors and changes. Identify the SINGLE most likely root-cause service. "
        "You MUST cite the tool evidence you used. If evidence is weak, say so. "
        "Stop once you have a probable root cause."),
    tools=[detect_anomalies, get_topology, get_recent_errors, get_recent_changes],
)
```

**[CHECKPOINT]** **3:** the agent object builds without error and lists four tools.

**[INSTRUCTOR]** Read the instructions aloud and highlight the guardrail clauses: *"'You MUST cite evidence' and 'if evidence is weak, say so' — those single lines are the difference between a useful RCA and a confident hallucination. Prompt design is reliability engineering here."*

---

### Step 4 · Run the investigation

**[PARTICIPANT]**
```python
async def main():
    result = await agent.run(
        "Alert volume on the 'api' service is anomalous. Find the root cause.")
    print(result.text)

asyncio.run(main())
```

**[CHECKPOINT]** **4:** the agent calls tools (typically `detect_anomalies` → `get_topology("api")` → `get_recent_errors("db")` / `get_recent_changes(...)`) and concludes the root cause is **`db`** (the failover from the storm), citing the db alert evidence.

**[TASK]** before running, predict which tools the agent will call and in what order. Then run it. Did your prediction match — and does the order change if you run it again?

**[ANSWER]** a reasonable prediction is detect → topology(api) → errors/changes on each dependency (db, cache) → conclude db. But the exact order and which dependency it checks first **can vary run to run** — that's the nature of agentic reasoning vs. a fixed script. What should stay stable is the **conclusion** (db) and the **evidence citation**. If the conclusion flips between runs, that's a reliability signal you'd address with the evaluation lab (L12).

---

### Step 5 · Inspect the reasoning in DevUI

**[PARTICIPANT]** Serve the agent in DevUI and replay the run visually.
```python
from agent_framework.devui import serve
serve(entities=[agent], port=8080)        # open http://localhost:8080
```
*(Or launch the `devui` CLI pointed at the folder containing `rca_agent.py`.)*

In DevUI, open the latest run and walk the timeline: the user prompt, each tool call with its **inputs and outputs**, the model's intermediate reasoning, and the final answer.

**[CHECKPOINT]** **5:** you can see, step by step, every tool the agent called, what it passed, what came back, and how that led to the `db` conclusion.

**[INSTRUCTOR]** *"This glass-box view is non-negotiable for production agents. When an agent recommends restarting a database at 3 a.m., you must be able to answer 'why did it think that?' — DevUI is where you build that trust, and L12 wires the same traces into Azure Monitor for always-on observability."*

**[TASK]** add a **red herring** to `changes.json` — a recent deployment on `cache` that is *not* the cause. Re-run. Does the agent still correctly pick `db`, or does it latch onto the most recent change?

**[ANSWER]** a well-instructed agent should still pick `db` because the **error evidence** (db failover alert) outweighs a mere recent change on cache with no corresponding errors. If it latches onto the cache change, that exposes a real failure mode — "most recent change = cause" bias — which you fix by strengthening instructions to weigh error evidence over change recency, and which L12's evaluation would catch systematically. Either outcome is a great teaching moment.

---

### Expected end state
**[PARTICIPANT]** A pre-built anomaly detection query flagging the `api` alert surge; four working agent tools; a Foundry RCA agent that investigates and names `db` as root cause with cited evidence; and a DevUI trace showing the full reasoning + tool-call sequence.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Detection query empty | Storm not ingested yet, or none generated | Re-run Step 0's `storm.py`; wait 2–5 min |
| `KeyError: 'LAW_ID'` | Step 0 not run in this shell | Re-run Step 0 (sets `$env:LAW_ID`) |
| Tool auth error (telemetry) | `DefaultAzureCredential` has no login | Run `az login`; confirm subscription access |
| Agent never calls tools | Model doesn't support function calling, or docstrings missing | Use a function-calling-capable deployment; ensure each tool has a typed signature + docstring |
| 401 / auth error (Foundry) | Endpoint/key/deployment wrong | Verify `$env:FOUNDRY_ENDPOINT` / `$env:CHAT_DEPLOY` / `$env:FOUNDRY_KEY` |
| Agent concludes without evidence | Instructions too weak | Reinforce "MUST cite tool evidence"; lower temperature |
| DevUI shows no runs | Wrong entity/port, or run executed before serve | Run via DevUI, or serve then trigger a run; check port 8080 free |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Make the agent return **structured JSON** (`root_service`, `confidence`, `evidence[]`) instead of prose — the shape L6/L7 and the remediation labs consume.
2. Add a `get_metric_correlation()` tool that checks whether two services' anomalies are time-correlated, and see if the agent uses it.
3. Introduce a **second, independent** anomaly (`storm.py --incident cache-eviction`) and verify the agent reports two separate incidents rather than forcing one root cause.

**[ANSWER]** (task 1 — instruction snippet): append to `instructions`: *"Respond ONLY as JSON: {\"root_service\": str, \"confidence\": 0-1, \"evidence\": [str], \"blast_radius\": [str]}. No prose."* Then parse `result.text` with `json.loads`. Lower temperature for stable JSON.

---

### Self-check
**[PARTICIPANT]** 1. What makes this lab "agentic" versus the KQL correlation in L3? 2. Why give the agent tools instead of putting all telemetry in the prompt? 3. What does `series_decompose_anomalies` actually compute? 4. Why is the DevUI trace important for a production RCA agent? 5. If the agent's root cause is wrong, what's the downstream risk — and which later labs mitigate it?

**[ANSWER]** (1) The agent **decides** which tools to call based on intermediate results (adaptive observe→decide→act loop); L3's KQL is a fixed query with no decision-making. (2) Context limits, data freshness at reasoning time, lower cost, and auditability of exactly what the agent examined. (3) It decomposes a time series into seasonal + trend + residual components and flags points whose residual exceeds the sensitivity threshold. (4) An agent that triggers actions must be auditable — you need to prove *why* it reached a conclusion; the trace builds trust and enables debugging of nondeterministic behavior. (5) A wrong root cause leads to wrong/automated remediation; mitigated by human-in-the-loop approval (L7/L10), guardrails (L11), and systematic evaluation (L12).

---

### Wrap-up & transition
**[INSTRUCTOR]** *"You built an agent that reasons to a root cause — the thing you did by hand on Day 1, now automated and auditable. But it reasoned only from live telemetry; it doesn't know your runbooks or past postmortems. **Keep this agent.** Next, in L6, we ground it in institutional knowledge with RAG, so it diagnoses like an engineer who's read every incident report — and cites the runbook it used."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — Data assets (in `scripts/` (code) / `data/` (JSON))

`topology.json`
```json
{
  "api":   {"depends_on": ["db", "cache"], "tier": "frontend"},
  "cache": {"depends_on": ["db"],          "tier": "data"},
  "queue": {"depends_on": ["db"],          "tier": "data"},
  "db":    {"depends_on": [],              "tier": "data"}
}
```

`changes.json`
```json
[
  {"service": "db",    "change": "failover to replica sql-order-02", "at": "T-3m", "risk": "high"},
  {"service": "queue", "change": "scaled consumers 2->4",            "at": "T-2h", "risk": "low"}
]
```

### Appendix B — `rca_agent.py` (complete, in `scripts/` (code) / `data/` (JSON))
The full file defines the four telemetry tools (backed by KQL over `AppTraces`) plus `build_rca_agent()`. Labs 6–8 import from it. Key bodies:
```python
def detect_anomalies(metric: str = "alert_volume") -> list[dict]:
    """Services with anomalous recent alert volume (series_decompose_anomalies over the storm)."""
    kql = '''
    let s = AppTraces
        | where TimeGenerated > ago(20m) and tostring(Properties.signal_type) == "alert_storm"
        | make-series n = count() default=0 on TimeGenerated from ago(20m) to now() step 10s
            by service = tostring(Properties.alert_service);
    s
    | extend (anomalies, score, baseline) = series_decompose_anomalies(n, 1.5)
    | mv-expand TimeGenerated to typeof(datetime), n to typeof(double),
                anomalies to typeof(double), score to typeof(double)
    | where anomalies > 0
    | summarize score = round(max(score), 2) by service
    | order by score desc
    '''
    return _run_kql(kql)

def get_recent_errors(service: str) -> list[dict]:
    """Recent alert/error messages for a service."""
    kql = f'''
    AppTraces
    | where TimeGenerated > ago(20m) and tostring(Properties.signal_type) == "alert_storm"
        and tostring(Properties.alert_service) == "{service}"
    | project TimeGenerated, alert = Message, severity = tostring(Properties.alert_severity)
    | order by TimeGenerated asc | take 5
    '''
    return _run_kql(kql)
```
> Note: in the workspace the App Insights `traces` table is `AppTraces` and `customDimensions` is `Properties` — that's why the tool KQL (which runs via `azure-monitor-query` against the workspace) uses those names, while the portal **Logs** queries above use `traces` / `customDimensions`.

### Appendix C — Cleanup
```powershell
# No new persistent Azure resources beyond the model deployment (shared).
# Stop DevUI with Ctrl-C; resource-group teardown handled course-wide (Lab 1, Appendix D).
```
