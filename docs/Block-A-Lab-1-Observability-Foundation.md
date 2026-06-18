# Block A · Lab 1 — Observability Foundation
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block A · Lab 1 — Observability Foundation**. Sibling lab in this block: Lab 2 — SRE Reliability Design. Part of the AIOps Engineering hands-on track (Blocks A–G).

---

### How this guide works

This is a **single unified guide** — there is no separate participant workbook. Every step exists exactly once, tagged by who it's for. You decide what to project, read aloud, or withhold.

| Tag | Meaning | Audience |
|-----|---------|----------|
| **[PARTICIPANT]** | The actual step — commands, queries, checkpoints, tasks | Share this |
| **[INSTRUCTOR]** | Pacing, narration, the "why" | Yours |
| **[ANSWER]** | Solution to the task immediately above it | Yours — reveal on demand |
| **[PRE-CLASS]** | Prep you do before the room arrives | Yours |

Other inline tags: **[CHECKPOINT]** · **[TASK]** (your turn) · **[TIP]** · **[STRETCH]** · **[WARNING]** · **[DETAILS]**

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. App code is Python; queries are KQL. Install PowerShell Core from <https://aka.ms/powershell> if you're not on Windows.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L1 · Observability Foundation
**Module 1 · Block A · 70 min · Core**

**[PRE-CLASS]** **setup (do before participants arrive)**
- Confirm each participant has **Contributor** on the sandbox resource group.
- Confirm each participant has **PowerShell Core (`pwsh`)**, **Python 3.10+**, and the **Azure CLI (`az`)** installed and `az login` working.
- Pre-add the CLI extension on your demo machine to avoid a first-run prompt on screen: `az extension add -n application-insights`.
- Have `app.py`, `requirements.txt`, and `ps-scripts/load.ps1` (appendices) in a folder you can `cd` into live.
- **Dry-run the whole lab once in the delivery subscription** and note your region's ingestion lag (usually 2–5 min) — it shapes your pacing.

**[INSTRUCTOR]** **Timebox (70 min):** Brief 0:00–0:05 · Provision 0:05–0:25 · Generate & query 0:25–0:50 · Workbook 0:50–1:05 · Validate & wrap 1:05–1:10.

---

### Objectives
By the end, participants can: provision the Azure observability plane (Log Analytics + workspace-based App Insights); instrument a Python service to emit logs, traces, and metrics with one config call; query and correlate all three in KQL; and build a starter Workbook.

**[INSTRUCTOR]** These four skills are the substrate for every later lab — no telemetry, no AIOps. Say so explicitly; it motivates the slow foundational work.

---

### Scenario
**[PARTICIPANT]** You've inherited **OrderService**, a small payments-adjacent API with zero observability. When it breaks, the first signal is an angry customer. Before it can be monitored intelligently, predicted, or self-healed later this week, it has to *emit signal*. Your job: give it eyes — logs, metrics, and traces into Azure Monitor — and prove you can read them.

**[INSTRUCTOR]** Keep the framing operational, not academic — these are practitioners who've felt this pain. Open with: *"Right now the only monitoring this service has is your phone ringing."*

---

### Architecture

```mermaid
flowchart LR
    APP["OrderService<br/>(Python FastAPI + azure-monitor-opentelemetry)"]
    AI["Application Insights<br/>(workspace-based)"]
    LAW["Log Analytics Workspace"]
    Q["KQL queries<br/>+ signal correlation"]
    WB["Azure Monitor Workbook"]
    APP -->|"OTLP: logs · traces · metrics"| AI
    AI -->|"data lands in"| LAW
    LAW --> Q
    LAW --> WB
```

**[INSTRUCTOR]** Point to the single arrow from app to App Insights: *"One `configure_azure_monitor()` call wires up all three signals — you don't hand-roll three exporters anymore."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** This lab is **self-contained**: it does not assume any variables, shells, or `.env` files from a previous day. Step 1 *creates* your resources; if you've already provisioned them on a prior day, skip to the **re-bootstrap** snippet at the end of this step to rebuild your local `.env` from what already exists in Azure.

```powershell
# Working variables for this session
$RG   = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$LOC  = "centralindia"
$LAW  = "law-aiops"
$APPI = "appi-aiops"
az login   # if not already authenticated
```

**[TIP]** Everything the app needs is persisted to a local `.env` file (written in Step 1), which survives closing your shell. That file — not your shell variables — is what makes the app work the next day.

---

### Step 1 · Provision the observability plane

**[PARTICIPANT]**
```powershell
az group create -n $RG -l $LOC
az monitor log-analytics workspace create -g $RG -n $LAW -l $LOC
$WID = az monitor log-analytics workspace show -g $RG -n $LAW --query id -o tsv

az extension add -n application-insights
az monitor app-insights component create `
    --app $APPI -g $RG -l $LOC --workspace $WID --application-type web

# Persist the connection string to .env so the app picks it up (and it survives shell restarts)
$CONN = az monitor app-insights component show --app $APPI -g $RG --query connectionString -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$CONN
```

**[CHECKPOINT]** **1:** the last command prints a connection string beginning `InstrumentationKey=...;IngestionEndpoint=...`, and a `.env` file now exists in your working folder containing it.

**[INSTRUCTOR]** While this runs: *"App Insights here is 'workspace-based' — it stores into Log Analytics. That unification is why, later, one KQL surface can query app **and** infra telemetry together."* This matters in L3/L5 — plant the seed now.

**[TIP]** **Re-bootstrap (returning on a later day, resources already exist):** rebuild `.env` from Azure without re-provisioning. This discovers the App Insights resource in your RG by name pattern, so it works regardless of any suffix:
```powershell
$RG = "rg-aiops-lab"
$CONN = az monitor app-insights component show -g $RG --query "[0].connectionString" -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
Write-Host "Re-bootstrap OK — .env rebuilt."
```

**[TIP]** If `az monitor app-insights` errors with "not found", run `az extension add -n application-insights` and retry.

---

### Step 2 · Instrument and run OrderService

**[PARTICIPANT]**
```powershell
# .env already holds APPLICATIONINSIGHTS_CONNECTION_STRING (from Step 1); the app reads it via load_dotenv()
pip install -r requirements.txt
python scripts/app.py        # serves on http://localhost:5000
```
Open `app.py`; find `configure_azure_monitor()` — that one call wires up logs, traces, and metrics. Note that **FastAPI is imported *after* that call** — the auto-instrumentation must be active before the app is created, or no `requests` telemetry is emitted (see Troubleshooting).

**[CHECKPOINT]** **2:** in a second terminal, `Invoke-RestMethod http://localhost:5000/order` returns an object with `status = ok` and an `amount_usd`.

**[TASK]** fire **five** requests by hand and watch the console. How many fail, and does that match the failure rate coded into the app?
```powershell
1..5 | ForEach-Object { try { Invoke-RestMethod http://localhost:5000/order } catch { "FAILED: $($_.Exception.Message)" } }
```

**[ANSWER]** the app fails ~10% of requests (`if random.random() < 0.10` inside `charge_payment`). Over five calls you'll typically see 0–1 failures; the small-sample variance is itself a teachable point — 5 requests isn't enough to observe a 10% rate reliably, which is *why* Step 3 drives 200.

**[INSTRUCTOR]** Use that variance to foreshadow L2: *"This is exactly why SLOs are measured over windows, not single requests."*

---

### Step 3 · Generate telemetry

**[PARTICIPANT]** In a second terminal (leave `app.py` running):
```powershell
pwsh ps-scripts/load.ps1        # ~200 requests, ~10% induced failures
```

**[INSTRUCTOR]** **Start this immediately, then keep talking** — it hides the ingestion lag. Narrate what to expect: a request stream, a latency spread, exceptions from the 10% failures, and one custom metric. **[WARNING]** Never debug an empty query in the first 2 minutes; it's almost always just latency.

---

### Step 4 · Explore the three signals (KQL)

**[PARTICIPANT]** In the portal: **Application Insights → Logs**. Run each:

```kusto
// 4a — Request heartbeat
requests | summarize count() by bin(timestamp, 1m) | render timechart
```
```kusto
// 4b — Latency (your future SLI)
requests | summarize avg(duration), p95=percentile(duration, 95) by bin(timestamp, 5m)
```
```kusto
// 4c — Failures
exceptions | summarize count() by type, outerMessage
```
```kusto
// 4d — Custom metric emitted from code
customMetrics | where name == "orders_processed" | summarize sum(valueSum) by bin(timestamp, 1m)
```

**[CHECKPOINT]** **4:** all four return rows; 4a renders a chart; 4c shows your injected `RuntimeError`s.

**[TIP]** In the **Log Analytics workspace** blade these tables are `AppRequests`, `AppExceptions`, `AppMetrics` — same data, different surface.

**[INSTRUCTOR]** Land the mental model: *"Logs = what happened, metrics = how much/how fast, traces = where in the call path. AIOps needs all three."*

---

### Step 5 · Correlate a failure end-to-end

**[PARTICIPANT]**
```kusto
requests | where success == false | take 1 | project operation_Id, timestamp, name
```
Copy the `operation_Id`, then:
```kusto
union requests, dependencies, traces, exceptions
| where operation_Id == "<paste id>"
| order by timestamp asc
| project timestamp, itemType, message=coalesce(message, name), severityLevel
```

**[CHECKPOINT]** **5:** one ordered timeline mixing request, trace, and exception rows sharing a single `operation_Id`.

**[TASK]** in two sentences, describe what happened to this request. Keep your answer.

**[ANSWER]** (shape to expect): *"A request to `/order` started a `process_order` span, called the `charge_payment` dependency, emitted an error-level log line ('downstream timeout'), then raised a `RuntimeError`, so the request was recorded with `success == false`."* Accept any answer that traces request → dependency → log → exception in order via `operation_Id`.

**[INSTRUCTOR]** This is the payoff line: *"What you just did by hand — stitch a request to its logs and exception — is **manual root-cause analysis**. In L5 an agent does this reasoning for you; in L7 a team of agents does it across services. Today you do it manually so you understand exactly what we're automating."*

---

### Step 6 · Build the starter Workbook

**[PARTICIPANT]** Portal: **Monitor → Workbooks → New → Add → Add query**. Three tiles:

| Tile | Query | Visualization |
|------|-------|---------------|
| Request volume | 4a | Time chart |
| p95 latency | 4b | Area chart |
| Failures by type | 4c | Grid |

Save as `OrderService — Starter Health` in the resource group.

<details>
<summary><b>[DETAILS] — click-by-click steps</b> (expand if the one-liner above is too terse)</summary>

**What you're building:** one Workbook with three tiles; each tile = one KQL query + one chart type.

**A · Open a new workbook**
1. Open your **Application Insights** resource (`appi-aiops`) → left menu → **Workbooks**. (Starting here auto-scopes queries to this resource.)
2. Click **+ New** (top toolbar) — it opens in **edit mode**.
3. Remove any placeholder content: hover the sample block → **... (overflow menu)** → **Remove**, leaving a blank canvas. (If you see a blue **Edit** button, click it — every step needs edit mode.)

**B · Tile 1 — Request volume (time chart)**
1. **+ Add → Add query**.
2. Set the dropdowns above the query box: **Data source** = `Logs`, **Resource type** = `Application Insights`, **Resource** = your `appi-aiops` (pre-filled if you started from inside the resource).
3. Paste query **4a** → click **Run Query**.
4. **Visualization** dropdown (under the query box) → **Time chart**. (The `| render` hint doesn't control the tile — this dropdown does.)
5. Click **Done Editing**.

**C · Tile 2 — p95 latency (area chart)**
1. **+ Add → Add query** (adds a tile below). Same data-source dropdowns.
2. Paste **4b** → **Run Query**.
3. **Visualization** → **Area chart** → **Done Editing**.

**D · Tile 3 — Failures by type (grid)**
1. **+ Add → Add query**. Same data-source dropdowns.
2. Paste **4c** → **Run Query**.
3. **Visualization** → **Grid** (plain table) → **Done Editing**.

**E · Save**
1. Click **Save** in the top toolbar.
2. **Title** `OrderService — Starter Health` · **Resource group** `rg-aiops-lab` · **Location** `centralindia` → **Apply**.
3. Confirm: Monitor → Workbooks → it appears under your resource group / **Recently modified**.

**Common snags**
- *Tile empty:* widen the **time range picker** (top of workbook) to cover when `ps-scripts/load.ps1` ran — try **Last hour**.
- *Tiles 1–2 empty but Tile 3 has rows:* the `requests`-table bug — use the fixed [Appendix A](#appendix-a--apppy) `app.py` and regenerate traffic.
- *Visualization dropdown missing:* it only shows while a tile is in edit mode. Collapsed tile → hover → **... (overflow menu)** → **Edit**.
- *Everything empty:* check each tile's **Resource** dropdown points at the right `appi-aiops`.

</details>

**[CHECKPOINT]** **6:** saved workbook renders all three tiles with live data.

**[INSTRUCTOR]** *"Deliberately minimal — in L2 we turn the latency tile into a real SLO with an error budget. Don't gold-plate it now."*

---

### Expected end state
**[PARTICIPANT]** A resource group with Log Analytics + workspace-based App Insights; OrderService emitting telemetry on demand; a `.env` holding your connection string; you can query and correlate all three signal types; a saved starter Workbook.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Queries empty for minutes | Ingestion latency | Wait 2–5 min; re-run `ps-scripts/load.ps1`; don't debug yet |
| `traces`/`dependencies` fill but `requests` stays empty | FastAPI imported **before** `configure_azure_monitor()`, so it isn't auto-instrumented | Import `FastAPI` *after* `configure_azure_monitor()` (see Appendix A); restart the app. Do **not** also call `FastAPIInstrumentor.instrument_app()` — double-instrumenting suppresses the request span |
| `traces` table empty but no errors | `logger` level above the messages (default `WARNING` drops `INFO`) | `logger.setLevel(logging.INFO)` |
| `configure_azure_monitor` no-op | `.env` missing or connection string unset | Re-run Step 1, or the re-bootstrap snippet; confirm `.env` contains `APPLICATIONINSIGHTS_CONNECTION_STRING=...` |
| `az ... app-insights` not found | Extension missing | `az extension add -n application-insights` |
| No `customMetrics` rows | Export cycle not flushed | Wait ~60 s, or stop the app to flush |
| `operation_Id` empty | Started from a non-request row | Start the correlation from a `requests` row |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. The app already exposes a `/refund` endpoint with a different latency profile — drive load against it (`pwsh ps-scripts/load.ps1 -Url http://localhost:5000/refund`) and compare p95 across the two operations.
2. Write KQL returning the **failure rate** (failed ÷ total) per 5-min bin — you'll reuse this exact shape in L2.
3. Pin the three tiles to an **Azure Dashboard** and share with a neighbour.

**[ANSWER]** (task 2):
```kusto
requests
| summarize total=count(), failed=countif(success == false) by bin(timestamp, 5m)
| extend failure_rate = round(100.0 * failed / total, 2)
| project timestamp, failure_rate
```

---

### Self-check
**[PARTICIPANT]** 1. What does `configure_azure_monitor()` set up, and where does data land? 2. Which table holds traces vs. exceptions vs. requests? 3. What field stitches a request, its logs, and its exception together? 4. Why does "workspace-based" App Insights matter for this course?

**[ANSWER]** (1) The Azure Monitor OpenTelemetry distro — logs, traces, and metrics exporters at once — sending to Application Insights, which stores into the linked Log Analytics workspace. (2) `traces`, `exceptions`, `requests` respectively (workspace: `AppTraces`, `AppExceptions`, `AppRequests`). (3) `operation_Id`. (4) Because app telemetry lands in Log Analytics alongside infra telemetry, enabling the cross-domain KQL correlation used from L3 onward.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"You've given a blind service sight. **Keep this resource group** — every lab this week feeds off this telemetry. Next, in L2, we stop just watching latency and start making promises about it: SLIs, SLOs, and error budgets."*
**[PARTICIPANT]** **Do not delete resources** between labs.

---

### Appendix A — `app.py`
```python
import logging
import random
import time

from azure.monitor.opentelemetry import configure_azure_monitor
from opentelemetry import trace, metrics
from dotenv import load_dotenv

load_dotenv()              # take environment variables from .env (survives shell closure)
configure_azure_monitor()  # reads APPLICATIONINSIGHTS_CONNECTION_STRING

# Import FastAPI AFTER configure_azure_monitor() so the ASGI app is auto-instrumented.
# The instrumentor must be active before the app is created, or no `requests` telemetry
# is emitted (logs/traces/metrics still work). Do NOT also call instrument_app() — that
# double-instruments and suppresses the request span.
from fastapi import FastAPI
import uvicorn

app = FastAPI(title="OrderService", version="2.0")

logger = logging.getLogger("orderservice")
logger.setLevel(logging.INFO)             # else INFO logs are dropped at the default WARNING level
tracer = trace.get_tracer(__name__)
meter = metrics.get_meter(__name__)
orders_processed = meter.create_counter("orders_processed", description="orders processed")
order_value = meter.create_histogram("order_value_usd", description="order value (USD)")


def charge_payment(amount: float):
    """Simulated downstream payment dependency — shows up as a child span / dependency."""
    with tracer.start_as_current_span("charge_payment"):
        time.sleep(random.uniform(0.05, 0.2))
        if random.random() < 0.10:
            logger.error("order processing failed: downstream timeout")
            raise RuntimeError("downstream timeout")  # ~10% induced failures (success == false)


@app.get("/order")
def order():
    with tracer.start_as_current_span("process_order"):
        amount = round(random.uniform(10, 500), 2)
        charge_payment(amount)
        orders_processed.add(1)
        order_value.record(amount)
        logger.info("order processed: $%.2f", amount)
        return {"status": "ok", "amount_usd": amount}


@app.get("/refund")
def refund():
    with tracer.start_as_current_span("process_refund"):
        time.sleep(random.uniform(0.2, 0.6))  # deliberately different latency profile
        logger.info("refund processed")
        return {"status": "refunded"}


@app.get("/healthz")
def healthz():
    return {"status": "healthy"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=5000)
```

### Appendix B — `ps-scripts/load.ps1`
```powershell
# ps-scripts/load.ps1 — generate test traffic against OrderService.
# PowerShell Core (pwsh); runs on Windows, macOS, and Linux.
#   Usage:  pwsh ps-scripts/load.ps1                 # ~200 requests, ~10% induced failures
#           pwsh ps-scripts/load.ps1 -Count 500
param(
    [int]$Count = 200,
    [string]$Url = "http://localhost:5000/order"
)

1..$Count | ForEach-Object {
    try { Invoke-RestMethod -Uri $Url -TimeoutSec 5 | Out-Null } catch { }
    Start-Sleep -Milliseconds 100
}

Write-Host "Sent $Count requests to $Url"
```

### Appendix C — `requirements.txt`
```text
fastapi
uvicorn[standard]
azure-monitor-opentelemetry
opentelemetry-instrumentation-fastapi
python-dotenv
```

### Appendix D — Cleanup (end of course)
```powershell
az group delete -n rg-aiops-lab --yes --no-wait
```
