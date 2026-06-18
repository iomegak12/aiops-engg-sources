# Block D · Lab 9 — Predictive Analytics & Real-Time Telemetry Pipeline
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block D · Lab 9 — Predictive Analytics & Real-Time Telemetry Pipeline**. Standalone block: a streaming pipeline with predictive capacity-breach alerting. Builds on Block A telemetry concepts; feeds the proactive-remediation idea into Block E. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. Producer/consumer code is Python; the Stream Analytics query is SQL; provisioning is the Azure CLI.

**Self-contained:** Step 0 provisions Event Hubs (fixed names) and writes the connection string; `producer.py` and `alert_consumer.py` are complete in Appendix A and the repo root — nothing in an external bundle.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L9 · Predictive Analytics & Real-Time Telemetry Pipeline
**Module 5 · Block D · 85 min · Core**

**[PRE-CLASS]** **setup**
- Provision **Event Hubs** (Standard tier; Basic lacks some features) — a namespace with two hubs: `telemetry-in` (producer) and `alerts-out` (ASA results). Share connection strings. (Step 0 automates this with fixed names.)
- Provision a **Stream Analytics job** shell (input/output wired in-lab, or pre-wired if time is tight). ASA jobs take a few minutes to **start** — budget for it.
- Provide assets (Appendix A): `producer.py` (emits a slow disk-usage "leak"), `alert_consumer.py` (prints predictive alerts from `alerts-out`), and the ASA query.
- ASA's built-in `AnomalyDetection_ChangePoint` / `AnomalyDetection_SpikeAndDip` are genuine ML functions — no model to train. Confirm your query compiles in the ASA test pane before class.
- **Dry-run the full pipeline once** and note the end-to-end latency (producer → EH → ASA → consumer) so the "predicted breach" lands on cue.

**[INSTRUCTOR]** **Timebox (85 min):** Brief 0:00–0:06 · Event Hubs + producer 0:06–0:25 · ASA job + query 0:25–0:55 · Predictive alert 0:55–1:15 · Wrap 1:15–1:25.

---

### Objectives
By the end, participants can: stand up a real-time ingestion pipeline with **Event Hubs**; process the stream in **Azure Stream Analytics** with windowing and a **built-in anomaly/change-point** function; compute a **time-to-breach projection**; and raise a **predictive** capacity alert that fires *before* the threshold is crossed — the proactive counterpart to L2's reactive alert.

**[INSTRUCTOR]** Frame the whole point of "predictive": *"L2's alert fires when you've **already** breached the SLO — useful, but you're already on fire. Today we predict: disk is at 78% but rising, projected to hit 90% in 12 minutes. We alert **now**, while there's still time to act. That shift from reactive to proactive is what predictive analytics buys you."*

---

### Scenario
**[PARTICIPANT]** A node's disk is slowly filling — a classic slow leak. By the time a static 90% alert fires, you're minutes from a full disk and an outage. You'll stream the disk metric through Event Hubs into Stream Analytics, detect the rising trend, project when it will cross 90%, and emit a predictive alert with the estimated **minutes-to-breach** while there's still runway to remediate.

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** This lab is **self-contained** — even in a brand-new shell on a later day, this step re-derives everything: it provisions the Event Hubs namespace and both hubs with **fixed names** (idempotent — skipped if they already exist) and captures the connection string into `$env:EH_CONN` for the producer and consumer.

```powershell
$RG  = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$LOC = "centralindia"
$NS  = "eh-aiops"
az login   # if not already authenticated

# Provision the namespace + hubs if not already present (idempotent)
$exists = az eventhubs namespace show -g $RG -n $NS --query "name" -o tsv 2>$null
if (-not $exists) {
    az eventhubs namespace create -g $RG -n $NS -l $LOC --sku Standard
    az eventhubs eventhub create -g $RG --namespace-name $NS -n telemetry-in --partition-count 2
    az eventhubs eventhub create -g $RG --namespace-name $NS -n alerts-out   --partition-count 2
}

# Capture the namespace-level connection string for producer + consumer
$env:EH_CONN = az eventhubs namespace authorization-rule keys list -g $RG --namespace-name $NS `
    -n RootManageSharedAccessKey --query primaryConnectionString -o tsv

Write-Host "Bootstrap OK. Namespace=$NS  hubs=telemetry-in,alerts-out"
```

**[CHECKPOINT]** **0:** `az eventhubs eventhub list -g $RG --namespace-name $NS -o table` shows both `telemetry-in` and `alerts-out`, and `$env:EH_CONN` is a non-empty `Endpoint=sb://...` string.

---

### Architecture / flow

```mermaid
flowchart LR
    PROD["producer.py<br/>disk_pct rising ~slow leak"] -->|"send"| EHIN["Event Hubs<br/>telemetry-in"]
    EHIN --> ASA["Stream Analytics<br/>window + ChangePoint + projection"]
    ASA -->|"predicted breach events"| EHOUT["Event Hubs<br/>alerts-out"]
    EHOUT --> CONS["alert_consumer.py<br/>predictive alert"]
    ASA -. live viz .-> PBI["Power BI (optional)"]
```

**[INSTRUCTOR]** *"Event Hubs is the front door — millions of events/sec if you need it. Stream Analytics is the brain that does windowed math and built-in ML on the flow. The output is decisions, not raw data."*

---

### Step 1 · Run the producer

**[PARTICIPANT]** Step 0 already provisioned the hubs and set `$env:EH_CONN`. Run the producer (emits a rising `disk_pct` every 2s) against `telemetry-in`:
```powershell
# $env:EH_CONN was set by Step 0
python scripts/producer.py --hub telemetry-in --metric disk_pct --start 60 --rate 0.4
```

**[CHECKPOINT]** **1:** the namespace shows incoming messages on `telemetry-in` (Event Hubs → Metrics → Incoming Messages).

**[INSTRUCTOR]** *"The producer is simulating a real agent/host metric. The `--rate 0.4` means ~0.4% disk growth per tick — a slow leak you'd never catch by eyeballing a dashboard, but a stream processor catches easily."*

---

### Step 2 · Create the Stream Analytics job and input

**[PARTICIPANT]** Create the job, add `telemetry-in` as input and `alerts-out` as output (portal: **Stream Analytics job → Inputs/Outputs**, or CLI). Then open the **Query** editor.

**[CHECKPOINT]** **2:** the job's Input test (Inputs → Sample data) shows your `disk_pct` events with `device`, `value`, `ts`.

---

### Step 3 · The query — windowing + change-point + projection

**[PARTICIPANT]** Paste into the ASA query editor:
```sql
WITH per_min AS (
    SELECT
        device,
        System.Timestamp() AS win_end,
        AVG(value) AS avg_val
    FROM [telemetry-in] TIMESTAMP BY ts
    WHERE metric = 'disk_pct'
    GROUP BY device, TumblingWindow(second, 60)
),
trend AS (
    SELECT
        device, win_end, avg_val,
        LAG(avg_val) OVER (PARTITION BY device LIMIT DURATION(minute, 2)) AS prev_val,
        AnomalyDetection_ChangePoint(avg_val, 80, 120)
            OVER (PARTITION BY device LIMIT DURATION(minute, 20)) AS cp
    FROM per_min
)
SELECT
    device, win_end, avg_val,
    (avg_val - prev_val) AS delta_per_min,
    CASE WHEN (avg_val - prev_val) > 0
         THEN (90.0 - avg_val) / NULLIF(avg_val - prev_val, 0)
         ELSE NULL END AS mins_to_breach,
    CAST(GetRecordPropertyValue(cp, 'IsAnomaly') AS bigint) AS is_changepoint
INTO [alerts-out]
FROM trend
WHERE (avg_val - prev_val) > 0
  AND (90.0 - avg_val) / NULLIF(avg_val - prev_val, 0) <= 15   -- predicted to breach within 15 min
```

**[CHECKPOINT]** **3:** **Test query** (with sample data) returns rows once the leak is rising, populating `mins_to_breach`.

**[INSTRUCTOR]** Walk the three ideas: *"One — windowing (`TumblingWindow`) turns a firehose into per-minute averages. Two — `AnomalyDetection_ChangePoint` is built-in ML that flags when the trend **shifts** (the leak starting). Three — the projection: rate of rise extrapolated to the 90% line gives **minutes-to-breach**. That last number is what makes the alert *predictive*."*

**[TASK]** the projection assumes a **linear** trend. When would that assumption badly mislead the predicted breach time?

**[ANSWER]** any non-linear growth — e.g., exponential leaks (log files doubling), step changes (a deployment that jumps usage), or sawtooth patterns (fills then a cron job clears it). Linear extrapolation under-predicts exponential growth (alerts too late) and is fooled by sawtooth (false alarms). Production systems use the change-point/anomaly functions plus longer-horizon forecasting (and seasonality) rather than a two-point slope — which is exactly why we *also* compute `is_changepoint`, and why L13's MLOps lab manages forecasting models properly.

---

### Step 4 · Start the job and consume predictive alerts

**[PARTICIPANT]** **Start** the ASA job (Overview → Start → Now). Then run the consumer on `alerts-out`:
```powershell
# $env:EH_CONN was set by Step 0
python scripts/alert_consumer.py --hub alerts-out
# prints e.g.:  ALERT: PREDICTED BREACH  device=node-01  now=78.4%  rising 0.8%/min  -> 90% in ~14.5 min
```

**[CHECKPOINT]** **4:** while disk is still **below** 90%, the consumer prints a predictive breach alert with an estimated minutes-to-breach.

**[INSTRUCTOR]** The payoff line: *"Look at the number — 78% now, alert firing, ~14 minutes of runway. In L2 the alert would've waited until 90%. **That ~14 minutes is the entire value of predictive AIOps** — it's the window in which an agent (next block) can fix the problem before anyone notices."*

---

### Step 5 · (Optional) Live dashboard

**[PARTICIPANT]** Add a **Power BI** output to the ASA job to visualize `avg_val` and `mins_to_breach` live, or output to blob for a Workbook. Watch the projected-breach line cross the threshold ahead of the actual metric.

**[CHECKPOINT]** **5:** a live chart shows the metric rising and the predicted-breach flag tripping before the 90% line.

---

### Expected end state
**[PARTICIPANT]** A running Event Hubs → Stream Analytics → Event Hubs pipeline; an ASA query using windowing, built-in change-point detection, and a time-to-breach projection; and a predictive alert that fires while the metric is still below threshold.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| No input sample in ASA | Producer not sending / wrong hub | Confirm `producer.py` running; check hub name + connection string |
| Query test returns nothing | Leak not yet rising / window not filled | Let the producer run 2–3 min so `LAG` and windows populate |
| `mins_to_breach` always null | `delta_per_min` ≤ 0 (flat/falling) | Ensure `--rate` is positive; check the WHERE clause |
| Job won't start | Input/output not authorized | Re-check Event Hubs auth rule on both hubs |
| No alerts consumed | ASA not started, or output hub wrong | Start the job; verify `alerts-out` output binding |
| Change-point never fires | Training window too long for lab | Lower the `LIMIT DURATION`; feed a sharper trend change |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Swap the linear projection for **`AnomalyDetection_SpikeAndDip`** to also catch sudden spikes, not just trends.
2. Add a **second metric** (memory) and a multi-metric predictive rule (alert if *either* projects to breach).
3. Route `alerts-out` to an **Azure Function or Logic App** that posts the predictive alert to Teams/email (production alert path).
4. Tighten/loosen the 15-minute horizon and discuss the runway-vs-false-alarm tradeoff.

**[ANSWER]** (task 2 sketch): duplicate the `per_min`/`trend`/projection CTEs for `metric = 'mem_pct'`, then `UNION` the two predicted-breach selects into `[alerts-out]`; the consumer already handles per-device/metric rows.

---

### Self-check
**[PARTICIPANT]** 1. What does Event Hubs do vs. Stream Analytics in this pipeline? 2. What makes this alert "predictive" rather than "reactive"? 3. What does `AnomalyDetection_ChangePoint` detect? 4. Why is the linear projection a simplification, and what mitigates it? 5. How does this lab set up Block E's self-healing?

**[ANSWER]** (1) Event Hubs is high-throughput ingestion (the streaming front door); Stream Analytics does the windowed computation and built-in ML on the flowing data. (2) It projects the metric forward and fires while still **below** the threshold, giving lead time, instead of firing after the breach. (3) A shift in the statistical trend of a series — e.g., the moment a slow leak begins — over a training window. (4) Real growth is often non-linear (exponential/step/seasonal), so a two-point slope can mislead; the change-point flag plus proper forecasting (L13) and longer horizons mitigate it. (5) It produces lead time and a predictive signal an agent can act on **before** an outage — exactly the proactive trigger the self-healing loop consumes.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"You moved from 'alert me when it breaks' to 'alert me before it breaks,' with real-time streaming ML. That ~14-minute runway is precious — but a runway is only useful if someone (or something) acts on it. **Keep the pipeline.** Block E is where the agents from Block C step in: L10 builds a closed loop that detects, diagnoses, gets human approval, remediates, and **verifies its own fix** — turning that lead time into an automatic recovery."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — Assets

`producer.py` (complete — reads `EH_CONN` from the environment, set by Step 0)
```python
from azure.eventhub import EventHubProducerClient, EventData
import json, time, random, argparse, os

EH_CONN = os.environ["EH_CONN"]

p = argparse.ArgumentParser()
p.add_argument("--hub", default="telemetry-in")
p.add_argument("--metric", default="disk_pct")
p.add_argument("--start", type=float, default=60)
p.add_argument("--rate", type=float, default=0.4)
a = p.parse_args()

prod = EventHubProducerClient.from_connection_string(EH_CONN, eventhub_name=a.hub)
val = a.start
print(f"Producing {a.metric} to {a.hub} (start={a.start}, rate={a.rate}/tick). Ctrl-C to stop.")
try:
    while True:
        val += random.uniform(a.rate * 0.5, a.rate * 1.5)          # noisy upward leak
        b = prod.create_batch()
        b.add(EventData(json.dumps({"device": "node-01", "metric": a.metric,
                                    "value": round(val, 2), "ts": time.time()})))
        prod.send_batch(b)
        print(f"sent {a.metric}={round(val, 2)}")
        time.sleep(2)
except KeyboardInterrupt:
    pass
finally:
    prod.close()
```

`alert_consumer.py` (complete — reads `EH_CONN` from the environment, set by Step 0)
```python
from azure.eventhub import EventHubConsumerClient
import json, argparse, os

EH_CONN = os.environ["EH_CONN"]

p = argparse.ArgumentParser()
p.add_argument("--hub", default="alerts-out")
a = p.parse_args()


def on_event(ctx, ev):
    if ev is None:
        return
    d = json.loads(ev.body_as_str())
    if d.get("mins_to_breach") is not None:
        print(f"ALERT: PREDICTED BREACH device={d['device']} now={d['avg_val']}% "
              f"rising {d['delta_per_min']}%/min -> 90% in ~{round(d['mins_to_breach'], 1)} min")
    ctx.update_checkpoint(ev)


c = EventHubConsumerClient.from_connection_string(
    EH_CONN, consumer_group="$Default", eventhub_name=a.hub)
print(f"Consuming predictive alerts from {a.hub}. Ctrl-C to stop.")
try:
    with c:
        c.receive(on_event=on_event, starting_position="-1")
except KeyboardInterrupt:
    pass
```

### Appendix B — Cleanup
```powershell
# Stop the ASA job (it bills while running) and delete Event Hubs at course end:
az stream-analytics job stop -g rg-aiops-lab -n <asa-job>
az eventhubs namespace delete -g rg-aiops-lab -n eh-aiops
```
