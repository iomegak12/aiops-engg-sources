# Block B · Lab 3 — Event Correlation & Noise Reduction
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block B · Lab 3 — Event Correlation & Noise Reduction (rule-based)**. Sibling lab in this block: Lab 4 — Alert-Storm Clustering (ML). Builds on Block A telemetry. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. App and generator code is Python; queries are KQL.

**Self-contained:** this lab needs only the Block A resource group from Lab 1 (Log Analytics + App Insights) and the `.env` connection string Lab 1 wrote. The alert generator (`storm.py`, Appendix A) is **complete and runnable as-is** — no Data Collection Rule, custom table, or external "asset bundle" required. It emits alerts straight into Application Insights using the same connection string the app uses.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L3 · Event Correlation & Noise Reduction
**Module 3 · Block B · 70 min · Core**

**[PRE-CLASS]** **setup**
- Participants need their Block A resource group (Log Analytics + App Insights) from Lab 1. This lab **re-derives all state itself** in Step 0 — it does not assume any L1/L2 shell variables survived.
- Have `storm.py` (Appendix A) in the working folder. It is fully self-contained: it reads the App Insights connection string from `.env` and emits a *correlated alert storm* into the `traces` table, so everyone gets identical, reproducible data with no extra Azure provisioning.
- App Insights ingestion has the usual **2–5 min lag** — generate the storm early.
- Dry-run once and note the `incident_id` value so you can demo correlation without hunting live.
- Decide your "storm story": this guide uses a **database failover** that cascades into API, cache, and queue alerts — ~120 alerts from **one** root cause.

**[INSTRUCTOR]** **Timebox (70 min):** Brief 0:00–0:05 · See the storm 0:05–0:15 · Correlate 0:15–0:40 · Dedup/suppress rules 0:40–1:00 · Prioritize & wrap 1:00–1:10.

---

### Objectives
By the end, participants can: emit a high-volume alert stream into Application Insights; **correlate** related alerts into incidents using KQL (time + resource + dependency); apply **alert-processing rules** for deduplication and suppression; and emit a small set of **prioritized, actionable signals** from a noisy storm. This is the *rule-based* noise story; L4 does the *learned* (ML) version.

**[INSTRUCTOR]** Frame the stakes from on-call reality: *"At 3 a.m., one database failover doesn't send you one alert — it sends 120, from every service that depends on it. The skill isn't reading 120 alerts faster; it's collapsing them into the **one** thing that's actually wrong."*

---

### Scenario
**[PARTICIPANT]** OrderService's backing database fails over. Within ~a minute, alerts erupt from the API tier (timeouts), the cache (connection errors), the queue (backlog growth), and synthetic probes (availability) — ~120 alerts, **one** root cause. Your job: turn that wall of red into a single prioritized incident that names the real problem.

---

### Architecture / flow

```mermaid
flowchart LR
    STORM["storm.py<br/>~120 correlated alerts"] -->|"configure_azure_monitor()<br/>(connection string from .env)"| AI["Application Insights<br/>(traces table · customDimensions)"]
    AI --> CORR["KQL correlation<br/>time · resource · dependency"]
    CORR --> INC["Grouped incidents"]
    AI --> APR["Alert-processing rules<br/>dedup · suppress"]
    APR --> INC
    INC --> SIG["Prioritized signals<br/>(the few that matter)"]
```

**[INSTRUCTOR]** Stress the two complementary mechanisms: *"**Correlation** (KQL) tells you which alerts belong together. **Alert-processing rules** (Azure-native) cut the duplicates and mute the known-noise before a human ever sees them. You need both."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** This lab is **self-contained** — even in a brand-new shell on a later day, this step re-derives everything from what's already in Azure. It discovers your App Insights resource by listing the resource group (works regardless of the exact resource name/suffix) and rewrites the local `.env` that `storm.py` reads.

```powershell
$RG      = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN    = az monitor app-insights component show -g $RG --query "[0].connectionString" -o tsv
$APPI_ID = az monitor app-insights component show -g $RG --query "[0].id"               -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
Write-Host "Bootstrap OK. APPI_ID=$APPI_ID"
```

**[CHECKPOINT]** **0:** `.env` now contains `APPLICATIONINSIGHTS_CONNECTION_STRING=...`, and `$APPI_ID` prints a value starting `/subscriptions/...`.

**[TIP]** If `component show` returns nothing, the Block A resources don't exist in this RG — re-run L1 Step 1 to provision them. You also need the Python deps from Lab 1 (`pip install -r requirements.txt`); `storm.py` reuses `azure-monitor-opentelemetry` and `python-dotenv`.

---

### Step 1 · Generate the storm

**[PARTICIPANT]** Run the generator. It reads the connection string from `.env` and emits ~120 correlated alerts into Application Insights (spread over ~60 s so the time-correlation has texture):
```powershell
python scripts/storm.py --incident db-failover --count 120
```

**[CHECKPOINT]** **1:** the command prints `Emitted 120 alerts ...`. After ingestion lag, in **Application Insights → Logs** this returns rows:
```kusto
let Alerts = traces
  | where timestamp > ago(15m) and tostring(customDimensions.signal_type) == "alert_storm"
  | extend Service=tostring(customDimensions.alert_service);
Alerts
| summarize count() by Service
| order by count_ desc
```
You should see counts spread across `api`, `cache`, `queue`, `probe`, `db`.

**[TIP]** Every query in this lab starts with the same `let Alerts = traces | ... ;` preamble — it pulls the storm out of the `traces` table and lifts the alert fields out of `customDimensions` into clean columns (`Service`, `Severity`, `AlertName`, `Resource`, `Incident`, `TimeGenerated`). Each query block below is **complete and standalone** — copy the whole block.

---

### Step 2 · See the noise (baseline)

**[PARTICIPANT]** Look at the raw storm the way on-call would — unusable:
```kusto
let Alerts = traces
  | where timestamp > ago(15m) and tostring(customDimensions.signal_type) == "alert_storm"
  | extend Service=tostring(customDimensions.alert_service), Severity=tostring(customDimensions.alert_severity),
           AlertName=tostring(customDimensions.alert_name), Resource=tostring(customDimensions.alert_resource),
           Incident=tostring(customDimensions.incident_id), TimeGenerated=timestamp;
Alerts
| project TimeGenerated, Service, Severity, AlertName, Resource
| order by TimeGenerated asc
```

**[CHECKPOINT]** **2:** ~120 rows scroll past with no obvious structure.

**[INSTRUCTOR]** *"This is the problem statement. Don't fix it yet — feel it. Every one of these would be a notification on someone's phone."*

**[TASK]** in raw form, how would you even know these ~120 alerts are **one** incident and not 120?

**[ANSWER]** you mostly can't, by eye. The signals that betray a single root cause: they all start within a tight **time window** (seconds of each other), they cluster around services that share a **dependency** (everything downstream of `db`), and the earliest alert is on the **db** tier. Those three axes — time, topology/dependency, and onset order — are exactly what Step 3 encodes.

---

### Step 3 · Correlate into incidents (KQL)

**[PARTICIPANT]** Group alerts that fall in the same short time window. Bucket by 10-second windows and list the affected services per bucket:
```kusto
let Alerts = traces
  | where timestamp > ago(15m) and tostring(customDimensions.signal_type) == "alert_storm"
  | extend Service=tostring(customDimensions.alert_service), Severity=tostring(customDimensions.alert_severity),
           AlertName=tostring(customDimensions.alert_name), Resource=tostring(customDimensions.alert_resource),
           Incident=tostring(customDimensions.incident_id), TimeGenerated=timestamp;
Alerts
| extend bucket = bin(TimeGenerated, 10s)
| summarize
    alert_count = count(),
    services    = make_set(Service),
    first_seen  = min(TimeGenerated),
    worst_sev   = min(toint(Severity))            // sev1 < sev2; lower = worse
  by bucket
| order by first_seen asc
```

**[CHECKPOINT]** **3a:** ~120 raw alerts collapse to a handful of time buckets (~6 for a 60 s storm), each listing the set of affected services.

**[PARTICIPANT]** Now identify the **root**: the service whose alert fired **first** is the prime suspect.
```kusto
let Alerts = traces
  | where timestamp > ago(15m) and tostring(customDimensions.signal_type) == "alert_storm"
  | extend Service=tostring(customDimensions.alert_service), TimeGenerated=timestamp;
Alerts
| summarize first_seen = min(TimeGenerated) by Service
| order by first_seen asc
| take 1
```

**[CHECKPOINT]** **3b:** returns `db` as the earliest-firing service — the likely root cause.

**[INSTRUCTOR]** The teaching beat: *"Correlation didn't just *count* — it produced a hypothesis: one incident, root = db, blast radius = api/cache/queue. That's the difference between noise reduction and **insight**."*

**[TASK]** write a single query that returns, for the storm, the **compression ratio** = raw alert count ÷ number of 10-second correlated groups.

**[ANSWER]**
```kusto
let Alerts = traces
  | where timestamp > ago(15m) and tostring(customDimensions.signal_type) == "alert_storm"
  | extend TimeGenerated=timestamp;
Alerts
| summarize raw = count(), groups = dcount(bin(TimeGenerated, 10s))
| extend compression_ratio = round(1.0 * raw / groups, 1)
```
Expect something like 120 raw ÷ ~6 groups ≈ **20×** compression. That number is your headline metric.

---

### Step 4 · Deduplicate & suppress with alert-processing rules

**[PARTICIPANT]** Two Azure-native mechanisms reduce noise *before* a human is paged.

**4a — Deduplication via action-rule grouping.** Create an **alert processing rule** that suppresses notifications for repeated alerts on the same resource during an active incident window. **[WARNING]** `--scopes` needs the **resource ID string** (starts with `/subscriptions/…`), not the command that prints it — use `$APPI_ID` from Step 0:
```powershell
az monitor alert-processing-rule create `
  -g $RG -n "OrderService-Storm-Suppression" `
  --rule-type RemoveAllActionGroups `
  --scopes $APPI_ID `
  --filter-severity Equals Sev3 Sev4 `
  --description "Mute low-sev noise during correlated storms"
```

**4b — Time-bound suppression** during known maintenance/incident windows (schedule-based). In the portal: **Monitor → Alerts → Alert processing rules → Create → Suppress notifications**, scoped to the resource group, with a recurrence or one-time window.

**[CHECKPOINT]** **4:** the processing rule shows **Enabled** under Monitor → Alerts → Alert processing rules.

**[INSTRUCTOR]** Draw the clean line between the two layers: *"Correlation (Step 3) is **analysis** — it groups. Processing rules (Step 4) are **action control** — they decide what actually pages. AIOps platforms automate both; today you've done each by hand so you know what's under the hood."*

**[TIP]** Keep 4a's severity filter conservative in a live room — over-broad suppression that mutes a Sev1 is the classic self-inflicted outage. Call that risk out loud.

---

### Step 5 · Emit prioritized signals

**[PARTICIPANT]** Produce the final on-call view: one row per incident, root-cause-first, severity-ranked.
```kusto
let Alerts = traces
  | where timestamp > ago(15m) and tostring(customDimensions.signal_type) == "alert_storm"
  | extend Service=tostring(customDimensions.alert_service), Severity=tostring(customDimensions.alert_severity),
           AlertName=tostring(customDimensions.alert_name), Resource=tostring(customDimensions.alert_resource),
           Incident=tostring(customDimensions.incident_id), TimeGenerated=timestamp;
Alerts
| summarize
    alerts       = count(),
    services     = make_set(Service),
    root_service = arg_min(TimeGenerated, Service),
    worst_sev    = min(toint(Severity)),
    started      = min(TimeGenerated)
  by incident = Incident
| project incident, root_service, worst_sev, alerts, services, started
| order by worst_sev asc, started asc
```

**[CHECKPOINT]** **5:** ~120 alerts reduce to **one** prioritized incident row: `db-failover`, root `db`, sev1, ~120 underlying alerts, blast radius listed.

**[INSTRUCTOR]** *"From 120 phone buzzes to one actionable line. That's the entire job of signal processing — and it's the input the RCA agent in Block C consumes. Garbage in (120 alerts) would overwhelm even an agent; this clean signal is what makes agentic RCA tractable."*

---

### Expected end state
**[PARTICIPANT]** A reproducible alert storm in Application Insights; KQL that correlates it into incidents and names the root service; an enabled alert-processing rule for dedup/suppression; a prioritized single-incident signal view; and a measured compression ratio.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Query returns nothing | Ingestion lag, or `.env` not loaded | Wait 2–5 min after `storm.py`; confirm `.env` holds the connection string (re-run Step 0) |
| `storm.py` errors on import | Lab 1 deps not installed in this venv | `pip install -r requirements.txt` |
| All alerts in one time bucket | Storm emitted too fast | Re-run with a wider window: `python scripts/storm.py --incident db-failover --count 120 --window 90` |
| Root service isn't `db` | Queried before the root ingested | Re-run query after full ingestion; the root alert is emitted first by design |
| Processing rule mutes everything | Filter too broad | Narrow `--filter-severity`; never include Sev0/Sev1 |
| `LinkedInvalidPropertyId … 'az' at scopes[0]` | Pasted the `az … show` command (or a `<placeholder>`) into `--scopes` | Use `$APPI_ID` from Step 0; it must start with `/subscriptions/…` |
| Compression ratio ≈ 1 | All alerts in one bucket | Widen the storm `--window`, or shrink the `bin()` size |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Add a **dependency map** dimension: tag each service with its upstream (`api→db`, `cache→db`, `queue→db`) and correlate by shared upstream rather than time alone — closer to topology-aware correlation (previews L5/L7).
2. Compute **mean time to detect** the root: time between the first `db` alert and the first downstream alert.
3. Build a Workbook tile that shows **raw alerts vs. emitted signals** side by side so leadership sees the noise reduction.

**[ANSWER]** (task 2):
```kusto
let Alerts = traces
  | where timestamp > ago(15m) and tostring(customDimensions.signal_type) == "alert_storm"
  | extend Service=tostring(customDimensions.alert_service), TimeGenerated=timestamp;
Alerts
| summarize root_t = minif(TimeGenerated, Service == "db"),
            first_downstream = minif(TimeGenerated, Service != "db")
| extend detect_gap_s = datetime_diff('second', first_downstream, root_t)
```

---

### Self-check
**[PARTICIPANT]** 1. Name the three axes that reveal alerts belong to one incident. 2. What's the difference between event correlation and an alert-processing rule? 3. Why is over-broad suppression dangerous? 4. Why does Block C's RCA agent need this lab's output rather than the raw storm?

**[ANSWER]** (1) Time proximity, shared dependency/topology, and onset order (who fired first). (2) Correlation is *analysis* that groups related alerts; an alert-processing rule is *action control* that decides which alerts actually notify (dedup/suppress/route). (3) It can mute a genuine high-severity alert, turning a noise-reduction tool into a missed-incident cause. (4) Feeding 120 raw alerts to an agent wastes context and money and buries the signal; a clean, correlated, root-named incident is a tractable input the agent can reason over.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"You collapsed a 120-alert storm into one signal with rules and KQL — fast, transparent, and free. But rules only catch storms you've **seen before**. **Keep your storm data.** Next, in L4, we replace hand-written rules with **machine learning** — embeddings and clustering that group storms the system has never seen, with a feedback loop that gets smarter each time."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — `storm.py` (complete, runnable)
```python
#!/usr/bin/env python
"""
storm.py - emit a correlated alert storm into Application Insights.

Self-contained: needs only APPLICATIONINSIGHTS_CONNECTION_STRING (in .env, written
by Lab 1 Step 1). No Data Collection Rule, custom table, or extra Azure setup.

Each synthetic alert is emitted as one OpenTelemetry log record via the same
azure-monitor-opentelemetry distro the app uses. The records land in the
Application Insights `traces` table, with the alert fields under customDimensions.
Emission is spread over a short real-time window so the time-bucket correlation in
the lab queries has texture (OTel stamps each record with its real emission time).

Usage:
    python scripts/storm.py --incident db-failover    --count 120
    python scripts/storm.py --incident cache-eviction --count 150 --window 60
"""
import argparse
import logging
import random
import time

from dotenv import load_dotenv
from azure.monitor.opentelemetry import configure_azure_monitor
from opentelemetry import _logs

load_dotenv()              # reads APPLICATIONINSIGHTS_CONNECTION_STRING from .env
configure_azure_monitor()

logger = logging.getLogger("alert_storm")
logger.setLevel(logging.INFO)

# severity per service tier (Sev1 = worst)
SEVERITY = {"db": "1", "api": "2", "cache": "2", "queue": "3", "probe": "2"}

# each named storm starts from one root service: (service, root alert text, resource)
ROOTS = {
    "db-failover":    ("db",    "DB failover initiated", "sql-order-01"),
    "cache-eviction": ("cache", "Cache mass eviction",   "redis-order-01"),
}


def emit_alert(service, alert_name, resource, incident):
    """Emit one alert as a structured log record -> App Insights `traces`."""
    logger.info(alert_name, extra={
        "signal_type":    "alert_storm",
        "alert_service":  service,
        "alert_severity": SEVERITY[service],
        "alert_name":     alert_name,
        "alert_resource": resource,
        "incident_id":    incident,
    })


def build_storm(incident, count, window):
    root_svc, root_name, root_res = ROOTS.get(incident, ROOTS["db-failover"])
    emit_alert(root_svc, root_name, root_res, incident)            # root fires first
    downstream = [s for s in SEVERITY if s != root_svc]
    weights = [5, 3, 2, 2][: len(downstream)]
    gap = window / max(count - 1, 1)                               # spread over `window` seconds
    for _ in range(count - 1):                                     # cascade downstream
        svc = random.choices(downstream, weights=weights)[0]
        emit_alert(svc, f"{svc} degraded (downstream of {root_svc})",
                   f"{svc}-order-01", incident)
        time.sleep(gap)


def main():
    ap = argparse.ArgumentParser(description="Emit a correlated alert storm.")
    ap.add_argument("--incident", default="db-failover",
                    help="storm name / ground-truth incident id")
    ap.add_argument("--count", type=int, default=120, help="number of alerts")
    ap.add_argument("--window", type=float, default=60.0,
                    help="seconds to spread the cascade over")
    args = ap.parse_args()

    build_storm(args.incident, args.count, args.window)
    _logs.get_logger_provider().force_flush(timeout_millis=15000)  # ensure export
    print(f"Emitted {args.count} alerts for incident '{args.incident}'. "
          "Allow 2-5 min for ingestion, then query the `traces` table.")


if __name__ == "__main__":
    main()
```

### Appendix B — Cleanup (end of course)
```powershell
az monitor alert-processing-rule delete -g rg-aiops-lab -n "OrderService-Storm-Suppression" --yes
# resource group cleanup handled by the course-wide teardown (see Lab 1, Appendix D)
```
