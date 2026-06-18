# Block A · Lab 2b — Seasonality-Aware Forecast Alerting
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block A · Lab 2b — Seasonality-Aware Forecast Alerting**. Inserted after Lab 2 — SRE Reliability Design (whose static-threshold / burn-rate alert this lab contrasts with), before Lab 3. Sibling labs in this block: Lab 1 — Observability Foundation, Lab 2 — SRE Reliability Design. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Self-contained:** this lab needs only the Block A resource group from Lab 1 (Log Analytics + App Insights) and the `.env` connection string Lab 1 wrote. The series generator (`seasonal_gen.py`, Appendix A) is **complete and runnable as-is** — no Data Collection Rule, custom table, or external "asset bundle" required. It emits a short synthetic seasonal metric straight into Application Insights using the same connection string the app uses. No new persistent Azure resources are created.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L2b · Seasonality-Aware Forecast Alerting
**Module 2 (advanced) · Block A · 70 min · Core**

**[PRE-CLASS]** **setup**
- Participants need their Block A resource group (Log Analytics + App Insights) from Lab 1. This lab **re-derives all state itself** in Step 0 — it does not assume any L1/L2 shell variables or `.env` survived.
- Have `seasonal_gen.py` (Appendix A) in the working folder. It is fully self-contained: it reads the App Insights connection string from `.env` and emits a *short synthetic seasonal series* into the `traces` table, so everyone gets nearly identical, reproducible data with no extra Azure provisioning.
- A real daily/weekly season can't be observed in 70 minutes, so the generator **compresses** the season to a short period (default **120 s**) sampled every ~10 s. Twelve minutes of data is **~6 full cycles** — enough for `series_decompose` to detect the seasonality reliably.
- App Insights ingestion has the usual **2–5 min lag** — start the generator at the very top of the slot (it runs for the full `--minutes`, emitting as it goes). Kick it off, then brief while it fills.
- Dry-run once and eyeball the rendered timechart so you know what a "good" wave looks like before the room sees it; note roughly where your injected dip and spike land (≈45% and ≈75% of the run).

**[INSTRUCTOR]** **Timebox (70 min):** Brief 0:00–0:05 · Generate + see the wave 0:05–0:15 · Static threshold fails 0:15–0:25 · Decompose the baseline 0:25–0:45 · Forecast for lead time 0:45–0:58 · Compare static vs seasonal & wrap 0:58–1:10.

---

### Objectives
By the end, participants can: emit a short synthetic **seasonal** metric into Application Insights; explain why L2's **static threshold / burn rate** both false-alarms at a seasonal peak and misses an off-peak anomaly; extract a **predicted seasonal baseline** with KQL `series_decompose`; flag points whose **residual** exceeds `k · series_stdev(residual)`; **forecast ahead** with `series_decompose_forecast` to alert *before* a deviation (lead time); and **quantify** how the seasonal alert beats the static one on the same series. This is the *seasonal/predictive* counterpart to L2's *static* reliability alerting.

**[INSTRUCTOR]** Frame the core tension up front: *"A flat threshold is a horizontal line drawn across a wave. Set it high enough to clear the seasonal peak and you sleep through a real off-peak failure; set it low enough to catch the dip and you page every single peak. The fix isn't a better number — it's a **baseline that moves with the cycle**. 'Abnormal' means abnormal *for this point in the season*, not abnormal in absolute terms."*

---

### Scenario
**[PARTICIPANT]** A device fleet reports a metric (`node-01`) that rises and falls on a regular cycle — busy periods peak, quiet periods trough. On-call inherited a single static threshold of **90**. It has both false-paged at every peak and slept through a real drop during a quiet window (the value fell, but stayed under 90, so nothing fired). Your job: replace the flat line with a **seasonal baseline** that knows the shape of the cycle, alert on **deviation from that baseline**, and then **forecast** the next few windows so the alert arrives with lead time instead of after the fact.

---

### Architecture / flow

```mermaid
flowchart LR
    GEN["seasonal_gen.py<br/>base + amplitude*sin(2*pi*t/period) + noise<br/>(+ injected spike/dip)"] -->|"configure_azure_monitor()<br/>(connection string from .env)"| AI["Application Insights<br/>(traces table · customDimensions)"]
    AI --> MS["make-series val on timestamp"]
    MS --> STATIC["Static threshold (L2 style)<br/>val > 90"]
    MS --> DECOMP["series_decompose<br/>baseline · seasonal · trend · residual"]
    DECOMP --> RES["Residual > k * series_stdev"]
    MS --> FC["series_decompose_forecast<br/>predict next N points"]
    STATIC --> CMP["Compare: static vs seasonal alert counts"]
    RES --> CMP
    FC --> LEAD["Lead-time alert (predictive)"]
```

**[INSTRUCTOR]** Stress the split between the two query families: *"`series_decompose` looks **backward** — it explains the series you already have as baseline + seasonal + trend + residual, and the **residual** is where anomalies live. `series_decompose_forecast` looks **forward** — it extrapolates the same model to predict the next windows. Detection plus prediction: that's the whole arc, and the forecast half is what buys you lead time."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** This lab is **self-contained** — even in a brand-new shell on a later day, this step re-derives everything from what's already in Azure. It discovers your App Insights resource by listing the resource group (works regardless of the exact resource name/suffix), rewrites the local `.env` that `seasonal_gen.py` reads, captures the Log Analytics workspace GUID, and then kicks off the generator.

```powershell
# 1. Re-derive state from Azure (no reliance on any previous shell/lab session)
$RG      = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN    = az monitor app-insights component show -g $RG --query "[0].connectionString" -o tsv
$APPI_ID = az monitor app-insights component show -g $RG --query "[0].id"               -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8

# 2. Capture the Log Analytics workspace GUID (used if you query LAW directly / wire an alert later)
$env:LAW_ID = az monitor log-analytics workspace list -g $RG --query "[0].customerId" -o tsv

Write-Host "Bootstrap OK. APPI_ID=$APPI_ID  LAW_ID=$($env:LAW_ID)"

# 3. Generate the short synthetic seasonal series (runs for ~12 min, emitting every ~10 s)
python scripts/seasonal_gen.py --minutes 12
```

**[CHECKPOINT]** **0:** `.env` now contains `APPLICATIONINSIGHTS_CONNECTION_STRING=...`; `$APPI_ID` prints a value starting `/subscriptions/...`; `$env:LAW_ID` prints a GUID; and `seasonal_gen.py` finishes with `Emitted ~72 seasonal samples ...`. Allow **2–5 min** for ingestion before the Step 1 query returns rows.

**[TIP]** If `az monitor app-insights component show -g $RG` returns nothing, the Block A resources don't exist in this RG — re-run L1 Step 1 to provision them. You also need the Python deps from Lab 1 (`pip install -r requirements.txt`); `seasonal_gen.py` reuses `azure-monitor-opentelemetry` and `python-dotenv`.

**[INSTRUCTOR]** The generator blocks for the full 12 minutes (it `sleep`s between samples). Start it, confirm the first checkpoint line printed, then teach over it — by the time you reach Step 2 the series is both fully emitted and ingested.

---

### Step 1 · See the metric, and a static threshold over it

**[PARTICIPANT]** First, pull the series out of `traces` and render it as a wave. In **Application Insights → Logs**:
```kusto
traces
| where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "seasonal_metric"
| make-series val = avg(todouble(customDimensions.metric_value)) default = 0.0
    on timestamp step 30s
| render timechart
```

**[CHECKPOINT]** **1a:** you see a clean oscillating wave (roughly base 50, peaks ~75, troughs ~25), with **one sharp spike** that overshoots the peak and **one sharp dip** in a quiet stretch — your two injected anomalies.

**[PARTICIPANT]** Now overlay the inherited static threshold of **90** and ask it to flag anomalies the L2 way — anything above the line:
```kusto
traces
| where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "seasonal_metric"
| extend val = todouble(customDimensions.metric_value)
| where val > 90
| project timestamp, val
| order by timestamp asc
```

**[CHECKPOINT]** **1b:** this returns **at most the one spike** (often **zero rows**, if the spike happens to land under 90 after noise) — and crucially it returns **nothing** for the off-peak dip.

**[INSTRUCTOR]** This is the problem statement — let it sting before fixing it. *"The static rule is blind in both directions. It can't catch the dip because the dip is a *low* value and the rule only looks *up*; and even a symmetric `abs(val-50)>40` rule would page on every benign peak. A single horizontal line cannot express 'abnormal for where we are in the cycle.'"*

**[TASK]** where exactly would a static **90** threshold mislead on this series — give both failure directions.

**[ANSWER]** Two ways: (1) **False alarms at the seasonal peak** — if you'd lowered the line toward the ~75 peak to gain sensitivity, every normal peak trips it, so on-call drowns in expected-traffic pages. (2) **Misses the off-peak dip** — the injected dip is a genuine anomaly (the value collapses during a quiet window) but it stays *well below* 90, so a high line never fires. A flat threshold is forced to trade false alarms at the top for missed anomalies at the bottom; it can't win both.

---

### Step 2 · Extract the seasonal baseline with `series_decompose`

**[PARTICIPANT]** Decompose the series into its components. `series_decompose` returns four series of equal length: **baseline** (seasonal + trend, i.e. the predicted "normal" shape), **seasonal**, **trend**, and **residual** (what's left after subtracting the baseline — this is where anomalies live). Flag any point whose residual exceeds `k · series_stdev(residual)`:
```kusto
let k = 2.5;                              // sensitivity: residual must exceed k standard deviations
let period = 4;                           // 120 s period / 30 s step = 4 points per season
traces
| where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "seasonal_metric"
| make-series val = avg(todouble(customDimensions.metric_value)) default = 0.0
    on timestamp step 30s
| extend (baseline, seasonal, trend, residual) =
    series_decompose(val, period, 'linefit')
| extend res_sd   = series_stdev(residual)
| extend is_anom  = series_greater(series_abs(residual), series_multiply(k, res_sd))
| mv-expand timestamp to typeof(datetime), val to typeof(double),
            baseline to typeof(double), residual to typeof(double),
            is_anom to typeof(bool)
| where is_anom == true
| project timestamp, val = round(val, 2), baseline = round(baseline, 2),
          residual = round(residual, 2)
| order by timestamp asc
```

**[CHECKPOINT]** **2:** this returns the **two injected points** — the spike *and* the off-peak dip — each with its `baseline` (what the cycle predicted) far from `val` (what actually happened). The benign peaks do **not** appear, because at a peak the high value matches a high baseline, so the residual is small.

**[INSTRUCTOR]** The payoff line: *"Look at the dip row. `val` might be ~30, which a static 90 rule shrugs off — but the baseline at that instant predicted ~28 going up toward 50, and instead it cratered. The **residual**, not the raw value, is what's abnormal. We just caught a low-value anomaly that a high threshold structurally cannot see."*

**[TASK]** why decompose into a **residual** at all — why not just alert when `val` is far from a fixed mean like 50?

**[ANSWER]** Because distance from a fixed mean is just another flat threshold in disguise — it pages on every peak and trough, since those are *legitimately* far from the mean. The residual subtracts the *expected* seasonal shape first, so a normal peak has a near-zero residual (it landed where the cycle said it would) while an off-pattern point has a large residual. You're measuring "surprise given the cycle," not "distance from average."

**[TIP]** `series_decompose_anomalies(val, k, period, 'linefit')` is a related one-shot function that wraps exactly this decompose-then-flag-residual logic and returns `(anomalies, score, baseline)` directly. We do it by hand here so the residual/`series_stdev` mechanics are visible; reach for `series_decompose_anomalies` once you trust the math.

---

### Step 3 · Forecast ahead for lead time with `series_decompose_forecast`

**[PARTICIPANT]** Detection (Step 2) tells you something already broke. **Prediction** tells you it's *about* to. `series_decompose_forecast(series, points)` fits the same baseline+seasonal+trend model to the observed series and **extends** it by `points` future steps. Hold out the last few points so you can see the forecast "predict" them, then compare predicted vs actual:
```kusto
let horizon = 4;                          // predict the next 4 windows (= one full 120 s season ahead)
traces
| where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "seasonal_metric"
| make-series val = avg(todouble(customDimensions.metric_value)) default = 0.0
    on timestamp step 30s
| extend forecast = series_decompose_forecast(val, horizon)
| render timechart
```

**[PARTICIPANT]** To *act* on the forecast (not just chart it), compare each predicted point against the seasonal baseline's tolerance band and flag predicted breaches **before they happen**:
```kusto
let horizon = 4;
let period  = 4;
let k       = 2.5;
traces
| where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "seasonal_metric"
| make-series val = avg(todouble(customDimensions.metric_value)) default = 0.0
    on timestamp step 30s
| extend forecast = series_decompose_forecast(val, horizon)
| extend (baseline, seasonal, trend, residual) = series_decompose(val, period, 'linefit')
| extend band = series_multiply(k, series_stdev(residual))
| extend predicted_breach =
    series_greater(series_abs(series_subtract(forecast, baseline)), band)
| mv-expand timestamp to typeof(datetime), forecast to typeof(double),
            predicted_breach to typeof(bool)
| where predicted_breach == true
| project timestamp, predicted = round(forecast, 2)
| order by timestamp asc
```

**[CHECKPOINT]** **3:** the timechart shows the `forecast` line continuing the wave smoothly past the last real sample (it predicts the next peak/trough in the right place). The second query returns predicted-breach rows **stamped with future timestamps** — the alert you'd fire *ahead* of the event.

**[INSTRUCTOR]** This is the predictive payoff — name it: *"Step 2 pages you when the dip has already happened. Step 3 says 'given the cycle, the next quiet window is trending to breach' and pages you *before* it lands. That gap between forecast time and event time is **lead time** — minutes here, but in production it's the difference between a proactive fix and a postmortem."*

**[TASK]** the forecast continues the wave even where we have *no* data yet — what assumption makes that valid, and when does it break?

**[ANSWER]** It assumes the **seasonality and trend are stable** — that the near future resembles the recently observed cycles. That holds for genuinely periodic signals (diurnal traffic, batch schedules) and is exactly why a short, clean period works here. It **breaks** on regime changes: a deploy that shifts the baseline, a new traffic pattern, or a one-off event the model has never seen. Forecasting buys lead time *within* a known regime; it can't predict a novel regime — which is why Step 2's residual detection still runs alongside it.

---

### Step 4 · Compare: static threshold vs seasonal residual

**[PARTICIPANT]** Settle it with numbers on the **same series**. Count what each approach would have paged on:
```kusto
let k = 2.5;
let period = 4;
let static_threshold = 90.0;
let S = traces
  | where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "seasonal_metric"
  | make-series val = avg(todouble(customDimensions.metric_value)) default = 0.0
      on timestamp step 30s;
let StaticHits = S
  | mv-expand val to typeof(double)
  | summarize static_alerts = countif(val > static_threshold);
let SeasonalHits = S
  | extend (baseline, seasonal, trend, residual) = series_decompose(val, period, 'linefit')
  | extend is_anom = series_greater(series_abs(residual), series_multiply(k, series_stdev(residual)))
  | mv-expand is_anom to typeof(bool)
  | summarize seasonal_alerts = countif(is_anom == true);
StaticHits | extend dummy = 1
| join kind=inner (SeasonalHits | extend dummy = 1) on dummy
| project static_alerts, seasonal_alerts
```

**[CHECKPOINT]** **4:** `static_alerts` is **0–1** (it caught, at best, the one spike and missed the dip entirely), while `seasonal_alerts` is **2** — it caught *both* injected anomalies *and* skipped every benign peak. Same data, opposite outcome.

**[INSTRUCTOR]** Tie it back and point forward: *"L2 gave you the static / burn-rate alert — perfect for an SLO with a fixed target, blind to a cycle. Here the baseline *moves*, so 'abnormal' is relative to the season, and forecasting adds lead time. **[INSTRUCTOR]** note: these are complementary, not rivals — you'd run L2's burn-rate page on availability AND a seasonal-residual alert on cyclical load. We'll close the loop in **L9**, where this same decompose/forecast logic runs on a **streaming** feed for continuous real-time prediction instead of a one-shot query."*

**[TASK]** the seasonal query found exactly the two injected points and zero benign peaks — what single parameter most directly trades those two error types, and which way?

**[ANSWER]** `k`, the residual-sigma multiplier. **Lower** `k` (e.g. 1.5) increases sensitivity — you'll catch subtler deviations but risk flagging noisy normal points (more false positives). **Higher** `k` (e.g. 3.5) is conservative — fewer false alarms but you may miss a mild real anomaly (more false negatives). It's the seasonal analogue of L2's `14.4×` burn-rate threshold: a knob that encodes how much surprise you tolerate before paging.

---

### Expected end state
**[PARTICIPANT]** A short synthetic seasonal series in Application Insights; a rendered wave with two visible injected anomalies; a static-threshold query that demonstrably misses the off-peak dip; a `series_decompose` residual query that catches **both** anomalies while ignoring benign peaks; a `series_decompose_forecast` query that predicts the next windows and flags breaches with future timestamps; and a side-by-side count proving the seasonal approach wins on the same data.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Step 1 query empty | Ingestion lag, or `.env` not loaded | Wait 2–5 min after `seasonal_gen.py`; confirm `.env` holds the connection string (re-run Step 0) |
| `seasonal_gen.py` errors on import | Lab 1 deps not installed in this venv | `pip install -r requirements.txt` |
| `series_decompose` finds no seasonality | Too little data, or `period` wrong | Let the generator run the full `--minutes` (need ~3+ cycles); ensure `period` = generator period ÷ make-series step (120 s ÷ 30 s = 4) |
| Wave looks flat / no oscillation | `make-series` step too coarse vs period | Keep `step 30s` with the default 120 s period; a step ≥ the period averages the wave away |
| Anomaly query returns the peaks too | `k` too low, or wrong `period` | Raise `k` toward 2.5–3; verify `period` matches the points-per-cycle |
| Anomaly query returns nothing | `k` too high, or anomalies not yet ingested | Lower `k` to ~2; wait for full ingestion; confirm Step 1 shows the spike/dip |
| `series_decompose_forecast` line is flat | Series had no detectable season to extend | Same root cause as "no seasonality": more cycles, correct `period`, finer step |
| Generator exits instantly | `--minutes 0` or missing connection string | Use `--minutes 12`; re-run Step 0 so `.env` exists |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. **Tune sensitivity:** sweep `k` over `{1.5, 2.0, 2.5, 3.0}` and record how many alerts (true injected vs benign peaks) each setting produces. Pick the `k` that catches both injected anomalies with zero benign pages — that's your operating point.
2. **Multi-metric:** modify `seasonal_gen.py` to emit a second `device` (`node-02`) on a *different* period, then run the decompose query `by device` (partition the series) so each device gets its own seasonal baseline.
3. **Wire a real alert:** turn the Step 2 residual query into an **Azure Monitor scheduled-query alert** so the seasonal detection runs continuously, not just on demand.

**[ANSWER]** (task 3 — scheduled-query alert). The query must return **rows only when anomalous** so `count > 0` is a meaningful condition. **[WARNING]** `--scopes` needs the **resource ID string** (starts with `/subscriptions/…`), not the command that prints it — use `$APPI_ID` from Step 0:
```powershell
# $APPI_ID came from Step 0. Confirm it before using it:
$APPI_ID                                                           # must start with /subscriptions/...

$kql = @'
let k = 2.5;
let period = 4;
traces
| where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "seasonal_metric"
| make-series val = avg(todouble(customDimensions.metric_value)) default = 0.0
    on timestamp step 30s
| extend (baseline, seasonal, trend, residual) = series_decompose(val, period, 'linefit')
| extend is_anom = series_greater(series_abs(residual), series_multiply(k, series_stdev(residual)))
| mv-expand timestamp to typeof(datetime), val to typeof(double), is_anom to typeof(bool)
| where is_anom == true
| project timestamp, val = round(val, 2)
'@

az monitor scheduled-query create `
  -g $RG -n "node-01-Seasonal-Anomaly" `
  --scopes $APPI_ID `
  --condition "count 'rows' > 0" `
  --condition-query rows=$kql `
  --evaluation-frequency 5m --window-size 20m `
  --severity 2 `
  --description "Seasonal residual anomaly: value abnormal for this point in the cycle"
```
**[TIP]** In PowerShell the line-continuation is a backtick `` ` ``, **not** `\`; and the closing `'@` of the here-string must sit at column 0 (no leading spaces) or it's a parse error. Set the `--window-size` at least a couple of seasons wide so `series_decompose` has enough cycles each evaluation.

---

### Self-check
**[PARTICIPANT]** 1. In one sentence, why does a static threshold fail on a seasonal signal in *both* directions? 2. What four series does `series_decompose` return, and which one carries the anomalies? 3. What does `series_decompose_forecast` add that `series_decompose` does not? 4. Which parameter trades false positives against false negatives in the residual test, and which way does lowering it move you?

**[ANSWER]** (1) A flat line can't both clear the seasonal peak (or it false-alarms on every peak) and sit below the off-peak troughs (or it misses a low-value dip) — one number can't track a moving cycle. (2) `baseline`, `seasonal`, `trend`, and `residual`; the **residual** (actual minus predicted baseline) carries the anomalies. (3) Forecasting — it extends the fitted model into *future* points, giving **lead time** to alert before a deviation lands, whereas `series_decompose` only explains data you already have. (4) `k`, the residual-standard-deviation multiplier; **lowering** it raises sensitivity (more true catches but more false positives).

---

### Wrap-up & transition
**[INSTRUCTOR]** *"L2 gave you an alert with teeth against a fixed target. Here you taught the alert the **shape of normal**: a baseline that moves with the season catches 'abnormal for this point in the cycle' — the off-peak dip a static line slept through — and forecasting let you page **before** the deviation, not after. **Keep your series and your queries.** This decompose/forecast logic doesn't stay a one-shot KQL query: in **L9** it becomes a **streaming** prediction over a live feed, turning today's after-the-fact decomposition into continuous real-time forecasting. First, though, the next stop is Block B (**L3**): from detecting a single signal to taming a whole storm of them."*
**[PARTICIPANT]** **Do not delete resources.** No new persistent Azure resources were created in this lab (see Appendix B).

---

### Appendix A — `seasonal_gen.py` (complete, runnable)
```python
#!/usr/bin/env python
"""
seasonal_gen.py - emit a short synthetic *seasonal* metric into Application Insights.

Self-contained: needs only APPLICATIONINSIGHTS_CONNECTION_STRING (in .env, written
by Lab 1 Step 1). No Data Collection Rule, custom table, or extra Azure setup.

A real daily/weekly season can't be watched inside a 70-minute lab, so this emits a
*compressed* synthetic season: a sine wave with a SHORT period (default 120 s) plus
noise, sampled every ~10 s for a few minutes. A couple of off-pattern spikes/dips are
injected so the lab's residual/anomaly queries have something abnormal to catch.

    value = base + amplitude * sin(2*pi*t/period) + noise   (+ injected spikes/dips)

Each sample is emitted as one OpenTelemetry log record via the same
azure-monitor-opentelemetry distro the app uses. Records land in the Application
Insights `traces` table, with the metric fields under customDimensions. OTel stamps
each record with its real emission time, so make-series / series_decompose see a
genuine, evenly-spaced time series.

Usage:
    python scripts/seasonal_gen.py --minutes 12
    python scripts/seasonal_gen.py --minutes 15 --period 120
"""
import argparse
import logging
import math
import random
import time

from dotenv import load_dotenv
from azure.monitor.opentelemetry import configure_azure_monitor
from opentelemetry import _logs

load_dotenv()              # reads APPLICATIONINSIGHTS_CONNECTION_STRING from .env
configure_azure_monitor()

logger = logging.getLogger("seasonal_metric")
logger.setLevel(logging.INFO)

# series shape (deliberately keeps the benign peak BELOW a naive static threshold of 90,
# so the injected anomalies are what actually matters, not the seasonal high)
BASE       = 50.0          # mid-line of the wave
AMPLITUDE  = 25.0          # peak ~75, trough ~25 before noise -> benign peak < 90
NOISE_SD   = 2.5           # gaussian jitter
STEP_SECS  = 10.0          # one sample every ~10 s


def emit_sample(val, device="node-01"):
    """Emit one seasonal metric sample as a structured log record -> App Insights `traces`."""
    logger.info("seasonal sample", extra={
        "signal_type":  "seasonal_metric",
        "device":       device,
        "metric_value": round(val, 2),
    })


def build_series(minutes, period):
    total_secs = minutes * 60.0
    n = max(int(total_secs / STEP_SECS), 1)

    # Inject two off-pattern events at fixed fractions of the run so they're reproducible:
    #   - a DIP in the OFF-PEAK region (still < 90, so a static 90 threshold misses it)
    #   - a SPIKE that briefly exceeds the seasonal peak (abnormal for that point in cycle)
    dip_idx   = int(n * 0.45)
    spike_idx = int(n * 0.75)

    for i in range(n):
        t = i * STEP_SECS
        val = BASE + AMPLITUDE * math.sin(2.0 * math.pi * t / period) + random.gauss(0.0, NOISE_SD)
        if i == dip_idx:
            val -= 22.0        # sudden off-peak dip: abnormal for the cycle, but value stays well under 90
        elif i == spike_idx:
            val += 28.0        # sudden spike above the seasonal envelope
        emit_sample(val)
        time.sleep(STEP_SECS)


def main():
    ap = argparse.ArgumentParser(description="Emit a short synthetic seasonal metric series.")
    ap.add_argument("--minutes", type=int, default=12,
                    help="how many minutes of data to emit (default 12)")
    ap.add_argument("--period", type=float, default=120.0,
                    help="seasonal period in seconds (default 120 -> several cycles in 12 min)")
    args = ap.parse_args()

    build_series(args.minutes, args.period)
    _logs.get_logger_provider().force_flush(timeout_millis=15000)   # ensure export
    print(f"Emitted ~{int(args.minutes * 60 / STEP_SECS)} seasonal samples over "
          f"{args.minutes} min (period {int(args.period)} s). "
          "Allow 2-5 min for ingestion, then query the `traces` table.")


if __name__ == "__main__":
    main()
```

### Appendix B — Cleanup (end of course)
```powershell
# This lab creates NO new persistent Azure resources — it only emits telemetry into the
# existing Block A Application Insights. Nothing to delete here.
# If you completed STRETCH task 3 (the scheduled-query alert), remove just that rule:
az monitor scheduled-query delete -g rg-aiops-lab -n "node-01-Seasonal-Anomaly" --yes
# The local .env is reusable by later labs; delete it only if you are wiping the working folder.
# Resource group cleanup is handled by the course-wide teardown (see Lab 1, Appendix D).
```
