# Block B · Lab 4c — Metric Correlation & Blast Radius
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block B · Lab 4c — Metric Correlation & Blast Radius**. The bridge from clustering to RCA. Sibling labs in this block: Lab 3 — Event Correlation & Noise Reduction (rule-based), Lab 4 — Alert-Storm Clustering (ML), Lab 5 — Single-Agent RCA (Block C). Builds on Block A/B telemetry. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. App and tool code is Python; queries are KQL.

**Self-contained:** this lab needs only the Block A resource group from Lab 1 (Log Analytics + App Insights) and the `.env` connection string Lab 1 wrote. Step 0 re-derives all state and **regenerates the storm itself** by running `storm.py` (Lab 3, Appendix A). The new correlation tool lives in the complete, runnable `metric_correlation.py` (Appendix A) — imported by the Lab 5 RCA agent. No Data Collection Rule, custom table, or external "asset bundle" required.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L4c · Metric Correlation & Blast Radius
**Module 3 · Block B · 70 min · Core**

**[PRE-CLASS]** **setup**
- Participants need their Block A resource group (Log Analytics + App Insights) from Lab 1. This lab **re-derives all state itself** in Step 0 — it does not assume any L1/L3/L4 shell variables survived.
- Have `storm.py` (Lab 3, Appendix A) and `metric_correlation.py` (Appendix A here) in the working folder. Both are fully self-contained: `storm.py` reads the App Insights connection string from `.env` and emits the alert storm; `metric_correlation.py` reads it back from the workspace via `azure-monitor-query`.
- App Insights ingestion has the usual **2–5 min lag** — generate the storm early.
- This lab reuses the **same `db-failover` storm** as L3/L4. Dry-run `storm.py` once and confirm the per-service series have texture (spread over the window) so the correlation has something to correlate.
- You need the Python deps from Labs 1/5 — `azure-monitor-query`, `azure-identity`, `python-dotenv` — and `az login` for `DefaultAzureCredential`.

**[INSTRUCTOR]** **Timebox (70 min):** Brief 0:00–0:05 · Per-service series 0:05–0:20 · Pairwise correlation 0:20–0:40 · Lead/lag root candidate 0:40–0:55 · Wrap as a tool 0:55–1:08 · Wrap 1:08–1:10.

---

### Objectives
By the end, participants can: build a **per-service time series** of alert volume from the storm with `make-series`; compute **pairwise Pearson correlation** between services with the KQL native `series_pearson_correlation`; use that correlation to **scope the blast radius** to the co-varying set; distinguish **correlation** (who's involved) from **onset/lead-lag** (who's first, the root candidate); and **expose the technique as a callable tool** (`get_metric_correlation()`) the Lab 5 RCA agent imports. This is the bridge: L4 *clustered* the storm, L5 *reasons* over it — this lab *scopes* it.

**[INSTRUCTOR]** Frame the stakes from on-call reality: *"Clustering (L4) told you 'these 120 alerts are one storm.' That's still a wall. Before you hand it to an RCA agent, you want to know: which services actually moved **together**, and which one moved **first**? Correlation answers the first; onset answers the second. Together they hand the agent a tight candidate set instead of the whole map."*

---

### Scenario
**[PARTICIPANT]** The `db-failover` storm is back in App Insights — ~120 alerts across `db`, `api`, `cache`, `queue`, `probe`. L4 already grouped them into one cluster. Now you must **scope** it: build each service's alert-volume curve, find which curves rise and fall *in lockstep* (high Pearson correlation), and so define the **blast radius** — the set of services genuinely caught in this incident. Then find which of those started **first**: that's the root candidate you'll feed the L5 agent. Your output is not a chart — it's a **tool** the agent calls to narrow its search before it diagnoses.

---

### Architecture / flow

```mermaid
flowchart LR
    STORM["storm.py<br/>~120 correlated alerts"] -->|"connection string from .env"| AI["Application Insights<br/>(traces · customDimensions)"]
    AI --> MS["make-series<br/>alert volume / 10s per service"]
    MS --> PC["series_pearson_correlation<br/>pairwise, corr > 0.7"]
    PC --> BR["Blast radius<br/>(co-varying service set)"]
    MS --> LL["Onset / lead-lag<br/>earliest min(timestamp)"]
    LL --> ROOT["Root candidate"]
    BR --> TOOL["get_metric_correlation()<br/>(metric_correlation.py)"]
    ROOT --> TOOL
    TOOL -.->|"imported as a tool"| AGENT["L5 RCA agent<br/>reasons over the scoped set"]
```

**[INSTRUCTOR]** The key idea to land: *"Correlation and topology agree here by design — `api`, `cache`, `queue` all move with `db` because they all depend on it. But correlation is **measured from the data**, not read from a static map. That's why it generalizes to dependencies nobody drew on the diagram — the hidden coupling topology.json doesn't know about."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** This lab is **self-contained** — even in a brand-new shell on a later day, this step re-derives everything and **regenerates the storm** so there's real data to correlate. It discovers your App Insights resource by querying the resource group (works regardless of the exact resource name/suffix), rewrites the local `.env` that `storm.py` reads, and exports `$env:LAW_ID` for the tool.

```powershell
$RG     = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN   = az monitor app-insights component show  -g $RG --query "[0].connectionString" -o tsv
$LAW_ID = az monitor log-analytics workspace list -g $RG --query "[0].customerId"        -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:LAW_ID = $LAW_ID                                       # metric_correlation.py reads this

az login                                                    # DefaultAzureCredential (telemetry tool)
python scripts/storm.py --incident db-failover --count 120          # regenerate the storm to correlate
Write-Host "Bootstrap OK. LAW_ID=$LAW_ID"
```

**[CHECKPOINT]** **0:** `.env` contains `APPLICATIONINSIGHTS_CONNECTION_STRING=...`, `$env:LAW_ID` prints a GUID, and `storm.py` reports `Emitted 120 alerts`. Allow 2–5 min for ingestion before Step 1.

**[TIP]** If `component show` returns nothing, the Block A resources don't exist in this RG — re-run L1 Step 1 to provision them. `storm.py` is the same self-contained generator from Lab 3 (Appendix A there); the tool in `metric_correlation.py` reads the storm back as `AppTraces`.

---

### Step 1 · Build the per-service time series

**[PARTICIPANT]** Correlation needs *series*, not counts. Turn the storm into one alert-volume curve per service — count per 10-second bucket, gap-filled with zeros so every series shares the same time grid. In **Application Insights → Logs**:
```kusto
traces
| where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "alert_storm"
| make-series n = count() default=0 on timestamp from ago(20m) to now() step 10s
    by service = tostring(customDimensions.alert_service)
```

**[CHECKPOINT]** **1:** you get **one row per service** (`db`, `api`, `cache`, `queue`, `probe`), each with an `n` column that is an *array* of bucket counts and a matching `timestamp` array — same length for every service.

**[INSTRUCTOR]** *"`make-series` is the unlock. `summarize count() by bin()` gives you a table; `make-series` gives you an **aligned vector** per service — same start, same step, same length, zeros where there were no alerts. `series_pearson_correlation` needs exactly that: two equal-length, time-aligned vectors. The `default=0` is not cosmetic — without it, a service silent for one bucket would misalign every series after it."*

**[TIP]** Keep the `from ago(20m) to now() step 10s` identical everywhere in this lab. Pearson correlation compares the *shape* of two series element by element — change the grid for one and the comparison is meaningless.

---

### Step 2 · Pairwise correlation — what moves together

**[PARTICIPANT]** Now compute how tightly each pair of services co-varies. `series_pearson_correlation(SeriesA, SeriesB)` returns a single scalar in `[-1, 1]`: near **+1** means the two curves rise and fall together. Self-join the make-series result on a dummy key to produce every ordered pair, drop self-pairs, and keep the strongly-correlated ones:
```kusto
let series = traces
  | where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "alert_storm"
  | make-series n = count() default=0 on timestamp from ago(20m) to now() step 10s
      by service = tostring(customDimensions.alert_service)
  | extend k = 1;
series
| join kind=inner (series | project service_right = service, n_right = n, k) on k
| where service < service_right                                  // each unordered pair once
| extend corr = series_pearson_correlation(n, n_right)
| where corr > 0.7
| project service, service_right, corr = round(corr, 3)
| order by corr desc
```

**[CHECKPOINT]** **2:** a short list of strongly-correlated pairs — `api`/`db`, `cache`/`db`, `queue`/`db`, and the downstream services with each other — all with `corr` close to 1. `probe` may or may not clear the 0.7 bar depending on how many synthetic checks fired.

**[INSTRUCTOR]** *"The `| extend k = 1` then `join on k` is the idiomatic KQL cross-join — there's no `CROSS JOIN` keyword, so you join on a constant. `service < service_right` keeps each unordered pair once instead of both directions plus the self-pairs. Everything downstream of the cross-join is one scalar per row: `series_pearson_correlation` collapses two vectors to a number you can threshold."*

**[TASK]** which pairs correlate, and what does a high `api` ↔ `db` correlation imply about the incident — does it mean `api` *caused* `db`, or something else?

**[ANSWER]** the strongly-correlated pairs are exactly the services downstream of `db` (`api`, `cache`, `queue`) with `db` and with each other — they all spike together because they share **one cause**, the `db` failover. A high `api` ↔ `db` correlation does **not** mean `api` caused `db` (correlation is symmetric and directionless). It means the two belong to the **same incident family**, so the correlated set *scopes the blast radius*: these are the services genuinely involved, and anything **not** correlated (an unrelated background alert) can be excluded from this incident. Correlation tells you *who's in*; it does not tell you *who's the root* — that's Step 3.

---

### Step 3 · Lead / lag — who started first (root candidate)

**[PARTICIPANT]** Correlation found the family; it can't rank a directionless score into a cause. Add the one thing it's missing — **time order**. Within the correlated set, the service whose alerts began **earliest** is the root candidate:
```kusto
traces
| where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "alert_storm"
| summarize onset = min(timestamp) by service = tostring(customDimensions.alert_service)
| order by onset asc
```

**[CHECKPOINT]** **3:** `db` has the earliest `onset` — it leads the storm. The downstream services (`api`, `cache`, `queue`) follow within seconds, in cascade order.

**[INSTRUCTOR]** The teaching beat: *"Two different questions, two different operators. **Correlation** (`series_pearson_correlation`) answers 'who's involved?' — and it's symmetric, so it can never name a root. **Onset** (`min(timestamp)`) answers 'who's first?' — and first-mover, in a dependency cascade, is your root hypothesis. The agent in L5 needs both: the correlated set bounds *where to look*, the leader names *what to look at first*. Hand it those two and it stops guessing."*

**[TASK]** could a service correlate strongly yet *not* be in the blast radius of this incident? When would onset disagree with correlation?

**[ANSWER]** yes — two unrelated incidents that happen to start at the same time produce correlated series by coincidence (spurious correlation), so correlation alone can over-scope. That's why you pair it with onset and topology: a true blast-radius member both co-varies **and** sits downstream of the leader. Onset disagrees with correlation when a downstream service is *slow* to alert (buffering/retry masks its onset) — it correlates strongly but appears to lead, falsely implicating it. The fix is to trust onset only *within* the correlated set and corroborate with the dependency map (L5's `get_topology`), which is exactly the cross-check the agent performs.

---

### Step 4 · Expose it as a tool the RCA agent calls

**[PARTICIPANT]** The payoff: package Steps 1–2 as a callable tool so the L5 agent can scope the blast radius itself, mid-reasoning. `metric_correlation.py` (Appendix A) wraps the correlation KQL behind a typed function with a docstring — the same `_run_kql` pattern as `rca_agent.py`, reading `os.environ["LAW_ID"]`. The substance:
```python
import os
from azure.identity import DefaultAzureCredential
from azure.monitor.query import LogsQueryClient

_logs = LogsQueryClient(DefaultAzureCredential())
_WS = os.environ.get("LAW_ID", "")

def _run_kql(kql: str) -> list[dict]:
    r = _logs.query_workspace(_WS, kql, timespan=None)
    t = r.tables[0]
    return [dict(zip(t.columns, row)) for row in t.rows]

def get_metric_correlation(service: str, threshold: float = 0.7) -> list[dict]:
    """Return services whose alert-volume series co-varies with `service`
    (Pearson >= threshold). That correlated set IS the blast radius."""
    # ... make-series per service, then series_pearson_correlation vs `service`; see Appendix A
```

Add it to the L5 agent's tools list — import alongside the existing `rca_agent` tools and pass all five to `build_rca_agent`:
```python
from rca_agent import (detect_anomalies, get_topology, get_recent_errors,
                       get_recent_changes, build_rca_agent)
from metric_correlation import get_metric_correlation

agent = build_rca_agent(tools=[
    detect_anomalies, get_topology, get_recent_errors,
    get_recent_changes, get_metric_correlation,
])
```

**[CHECKPOINT]** **4:** calling `get_metric_correlation("api")` directly returns the co-varying peers (`db`, `cache`, `queue`) with scores near 1; the rebuilt agent now lists **five** tools.

**[INSTRUCTOR]** *"This is the bridge made concrete. In L4 you clustered; in L5 the agent reasons. This tool sits between them: when the agent is handed an anomalous `api`, it can now call `get_metric_correlation('api')` and instantly learn the blast radius — `db`, `cache`, `queue` — instead of probing the entire topology blind. It **narrows the search space before diagnosing**. That's the whole point of L5's stretch goal #2, and you just built it as a first-class tool the agent imports."*

**[TIP]** The tool returns peers *correlated with* the input service — it answers "what's in this incident with `api`?" The agent still calls `get_topology` and `get_recent_errors` to rank that set and name the root; correlation scopes, the rest diagnoses. Keep tools single-purpose so the agent composes them.

---

### Expected end state
**[PARTICIPANT]** Per-service alert-volume series built with `make-series`; a pairwise `series_pearson_correlation` query that lists the co-varying pairs above 0.7 (the blast radius); an onset query that names `db` as the earliest-firing root candidate; and a runnable `metric_correlation.py` exposing `get_metric_correlation()`, imported into the L5 agent's tools list so the agent scopes the blast radius before diagnosing.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| `make-series` returns one row total | Forgot the `by service = ...` clause | Add `by service = tostring(customDimensions.alert_service)` — you need one series per service |
| Query returns nothing | Ingestion lag, or storm not generated | Wait 2–5 min after `storm.py`; re-run Step 0 |
| `series_pearson_correlation` errors on length mismatch | Series built on different grids | Use the identical `from ago(20m) to now() step 10s` and `default=0` for every series |
| All correlations ≈ 1 | Storm emitted too fast — every service spikes in one bucket | Re-run with a wider spread: `python scripts/storm.py --incident db-failover --count 120 --window 90` |
| Correlations are `NaN` / null | A service series is all-zeros (constant) | Pearson is undefined for a constant series; ensure each service actually emitted alerts |
| `KeyError: 'LAW_ID'` / empty tool result | `$env:LAW_ID` not set in this shell | Re-run Step 0 (it exports `$env:LAW_ID`) |
| Tool auth error | `DefaultAzureCredential` has no login | Run `az login`; confirm subscription access |
| Agent never calls the new tool | Missing typed signature/docstring, or not in the tools list | Confirm `get_metric_correlation` has its docstring and is passed to `build_rca_agent(tools=[...])` |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. **Cross-correlation with lag** to infer *causal direction*: shift one series by `k` buckets and find the lag that maximizes correlation. A consistent positive lag from `db` to `api` is data-driven evidence that `db` leads — turning symmetric correlation into a directed hypothesis. (KQL: build the series, then `series_fir` / array slicing to shift, or compute correlation over a few candidate offsets.)
2. **Correlate signals other than volume**: build series of `avg(latency)` or error-rate per service instead of alert count, and correlate those. Volume co-movement is the coarse signal; latency/error co-movement often exposes coupling that alert counts miss.
3. **Feed the scoped set into the L7 multi-agent specialists**: have `get_metric_correlation()` produce the blast radius, then dispatch one specialist agent per correlated service — correlation becomes the *work-allocation* step for the multi-agent RCA.

**[ANSWER]** (task 1 — the idea): correlation is symmetric, so it can't order cause and effect; **lag** breaks the symmetry. If `corr(db(t), api(t+k))` peaks at `k > 0`, `db`'s movement *precedes* `api`'s by `k`×10s — that lead is directional evidence `db` is upstream. It corroborates the onset result from Step 3 with the full curve shape, not just first-alert time, and is robust to a single noisy onset sample.

---

### Self-check
**[PARTICIPANT]** 1. Why does correlation need `make-series` rather than `summarize count() by bin()`? 2. What does a high `series_pearson_correlation` between two services tell you — and what does it *not* tell you? 3. How do you turn the directionless correlation into a root-cause hypothesis? 4. Why expose this as a tool instead of a one-off query? 5. Where does this lab sit between L4 (clustering) and L5 (RCA agent)?

**[ANSWER]** (1) `series_pearson_correlation` needs two equal-length, time-aligned vectors; `make-series` with `default=0` produces exactly that, while `summarize` produces ragged tables with gaps. (2) It tells you the two services belong to the same incident family (they co-vary, so they're in the same blast radius); it does **not** tell you which caused which — correlation is symmetric and directionless, and can be spurious. (3) Add **onset/lead-lag**: within the correlated set, the earliest-firing service (or the one whose lagged correlation leads) is the root candidate. (4) A tool is callable by the agent at reasoning time, reusable across L5–L7, and auditable — the agent scopes the blast radius itself rather than you pre-computing it. (5) L4 clusters the raw alerts into one storm; this lab **scopes** that storm to the co-varying set and names a root candidate; L5's agent then **reasons** over that tight candidate set instead of the whole topology.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"Trace the arc: clustering (L4) grouped 120 alerts into one storm. Correlation and blast-radius scoping (here) told you exactly which services moved together and which moved first — and you packaged it as a tool the agent can call. Next, in L5, the RCA agent reasons over that **tight candidate set** instead of the whole map: it calls `get_metric_correlation('api')`, learns the blast radius is `db`/`cache`/`queue`, walks just those, and names `db` — faster, cheaper, and with less room to wander. **Keep `metric_correlation.py`** — you'll import it into the agent in the very next lab."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — `metric_correlation.py` (complete, in `scripts/` (code) / `data/` (JSON))
```python
#!/usr/bin/env python
"""
metric_correlation.py - blast-radius scoping via metric co-variation (Lab 4c).

Self-contained: it reads the alert storm Lab 3 emits (via storm.py) back from the
Log Analytics workspace and computes pairwise Pearson correlation over each
service's per-10s alert-volume series. Services that move together belong to one
incident family; the correlated set IS the blast radius.

Exposed as a tool for the Lab 5 RCA agent (realizes L5 stretch goal #2):
    from metric_correlation import get_metric_correlation
    agent = build_rca_agent(tools=[detect_anomalies, get_topology,
                                   get_recent_errors, get_recent_changes,
                                   get_metric_correlation])

Environment (set by each lab's Step 0 bootstrap; run `az login` first):
    LAW_ID   Log Analytics workspace customer id (GUID)
"""
import os

from azure.identity import DefaultAzureCredential
from azure.monitor.query import LogsQueryClient

_logs = LogsQueryClient(DefaultAzureCredential())
_WS = os.environ.get("LAW_ID", "")


def _run_kql(kql: str) -> list[dict]:
    r = _logs.query_workspace(_WS, kql, timespan=None)
    t = r.tables[0]
    return [dict(zip(t.columns, row)) for row in t.rows]


def get_metric_correlation(service: str, threshold: float = 0.7) -> list[dict]:
    """Return services whose alert-volume series co-varies with `service`.

    Builds a per-service alert-volume time series (count per 10s) from the storm,
    then computes series_pearson_correlation between `service` and every other
    service. Returns the peers with correlation >= threshold, ranked descending --
    that correlated set is the blast radius the RCA agent should reason over.
    """
    kql = f"""
    let series = AppTraces
        | where TimeGenerated > ago(20m) and tostring(Properties.signal_type) == "alert_storm"
        | make-series n = count() default=0 on TimeGenerated from ago(20m) to now() step 10s
            by service = tostring(Properties.alert_service);
    let target = toscalar(series | where service == "{service}" | project n);
    series
    | where service != "{service}"
    | extend corr = series_pearson_correlation(target, n)
    | where corr >= {threshold}
    | project peer = service, corr = round(corr, 3)
    | order by corr desc
    """
    return _run_kql(kql)


if __name__ == "__main__":
    for row in get_metric_correlation("api"):
        print(row)
```
> Note: in the workspace the App Insights `traces` table is `AppTraces` and `customDimensions` is `Properties` — that's why the tool KQL (which runs via `azure-monitor-query` against the workspace) uses those names, while the portal **Logs** queries in Steps 1–3 use `traces` / `customDimensions`. The portal queries self-join to surface *every* pair; the tool fixes one `service` and correlates the rest against it, since that's what the agent asks ("what's in the blast radius with `api`?").

### Appendix B — Cleanup (end of course)
```powershell
# No new persistent Azure resources — this lab only reads the storm back.
Remove-Item .env -ErrorAction SilentlyContinue
# resource-group teardown handled course-wide (see Lab 1, Appendix D).
```
