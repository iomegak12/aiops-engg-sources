# Block A · Lab 2 — SRE Reliability Design
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block A · Lab 2 — SRE Reliability Design**. Prerequisite: Lab 1 — Observability Foundation (its telemetry feeds this lab). Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. App code is Python; queries are KQL.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L2 · SRE Reliability Design
**Module 2 · Block A · 70 min · Core**

**[PRE-CLASS]** **setup**
- Confirm every participant finished L1's provisioning (the `rg-aiops-lab` resource group with Log Analytics + App Insights). This lab reads L1's `requests` data but **re-derives all state itself** in Step 0 — it does not assume any L1 shell variables or `.env` survived. Have a fallback connection string + a pre-seeded workspace ready for anyone who tore theirs down.
- This lab regenerates its own fresh telemetry in Step 0, so you don't need to pre-run anything.
- Dry-run the alert rule once; note that **alert evaluation can lag a few minutes**, so trigger the burn test early in the slot.
- Decide your demo numbers up front: this guide uses a **99% availability SLO over a 1-hour rolling window**, giving a **1% error budget**. Keep the window short (1 h, not 30 days) so the budget visibly burns inside a 70-minute lab.

**[INSTRUCTOR]** **Timebox (70 min):** Brief 0:00–0:05 · Define SLI 0:05–0:20 · SLO + error budget 0:20–0:35 · Burn-rate alert 0:35–0:55 · Burn it live 0:55–1:05 · Dashboard & wrap 1:05–1:10.

---

### Objectives
By the end, participants can: define a measurable **SLI** from L1 telemetry in KQL; set an **SLO** and compute the **error budget**; build a **multi-window burn-rate alert**; and surface reliability on an SRE dashboard. No agents in this lab — Module 2 is foundational reliability engineering, and every later detection/remediation lab is judged against these targets.

**[INSTRUCTOR]** Open by separating the three terms cleanly, because participants routinely conflate them: *"An **SLI** is a number you measure. An **SLO** is the target you set for that number. An **SLA** is the promise — usually contractual, usually looser than the SLO — you make to customers. We engineer to the SLO so we never breach the SLA."*

---

### Scenario
**[PARTICIPANT]** OrderService now emits telemetry (L1). Leadership wants a commitment: *"How reliable is this service, and how do we know when we're about to break that promise?"* You'll define availability as an SLI, commit to **99% over a rolling hour**, track the **1% error budget**, and wire an alert that fires **before** the budget is exhausted — not after.

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** This lab is **self-contained** — even if you're returning a day later in a brand-new shell with nothing set, this step rebuilds everything from what's already in Azure, then generates fresh telemetry to query. It discovers your App Insights resource by listing the resource group, so it works regardless of the exact resource name/suffix.

```powershell
# 1. Re-derive state from Azure (no reliance on any previous shell/lab session)
$RG      = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN    = az monitor app-insights component show -g $RG --query "[0].connectionString" -o tsv
$APPI_ID = az monitor app-insights component show -g $RG --query "[0].id"               -o tsv
$APPID   = az monitor app-insights component show -g $RG --query "[0].appId"            -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
Write-Host "Bootstrap OK. APPI_ID=$APPI_ID"

# 2. Generate fresh telemetry (start app.py from Lab 1 in another terminal first: python scripts/app.py)
pwsh ps-scripts/load.ps1
```

**[CHECKPOINT]** **0:** `$APPI_ID` prints a value starting `/subscriptions/...`, `.env` exists, and `ps-scripts/load.ps1` reports "Sent 200 requests".

**[TIP]** If `az monitor app-insights component show -g $RG` returns nothing, the L1 resources don't exist in this RG — re-run L1 Step 1 to provision them.

---

### Concept primer (the math you'll use)

**[INSTRUCTOR]** Put this on screen for 90 seconds before any KQL — the rest of the lab is just implementing it.

- **SLI (availability)** = good requests ÷ valid requests. Here: `success == true` ÷ all requests.
- **SLO** = 99% over a rolling 1-hour window.
- **Error budget** = 100% − SLO = **1%** of requests are *allowed* to fail in the window. With ~200 req/window that's ~2 failures budgeted.
- **Burn rate** = how fast you're spending the budget, as a multiple of "sustainable." Burn rate **1×** spends the whole budget exactly over the window; **14.4×** would exhaust a 30-day budget in ~2 days. We alert on *fast* burn (page now) and *slow* burn (ticket).

```mermaid
flowchart LR
    R["requests (from L1)"] --> SLI["SLI = good / valid"]
    SLI --> SLO["SLO target 99%"]
    SLO --> EB["Error budget = 1%"]
    EB --> BR["Burn rate = budget spent / sustainable"]
    BR -->|"fast burn"| PAGE["Page (alert)"]
    BR -->|"slow burn"| TICKET["Ticket (alert)"]
    SLI --> DASH["SRE dashboard"]
```

---

### Step 1 · Define the SLI in KQL

**[PARTICIPANT]** In **Application Insights → Logs**, measure availability per 5-minute bin:
```kusto
requests
| summarize total = count(), good = countif(success == true) by bin(timestamp, 5m)
| extend sli_availability = round(100.0 * good / total, 3)
| project timestamp, total, good, sli_availability
| order by timestamp desc
```

**[CHECKPOINT]** **1:** you see an `sli_availability` column hovering near ~90% (because L1's app fails ~10% — intentionally *below* our 99% SLO, so the budget will burn).

**[INSTRUCTOR]** Call out the deliberate tension: *"Our service runs at ~90% but we're committing to 99%. That gap is the whole point — you're about to watch an error budget get obliterated, which is exactly when SRE alerting should scream."*

**[TASK]** modify the query to compute the SLI over the **entire last hour** as a single number, not per-bin.

**[ANSWER]**
```kusto
requests
| where timestamp > ago(1h)
| summarize total = count(), good = countif(success == true)
| extend sli_availability = round(100.0 * good / total, 3)
```

---

### Step 2 · Compute the error budget consumed

**[PARTICIPANT]** Translate the SLI into budget language — how much of the allowed 1% have we spent this hour?
```kusto
let slo = 99.0;
requests
| where timestamp > ago(1h)
| summarize total = count(), bad = countif(success == false)
| extend allowed_bad   = total * (100.0 - slo) / 100.0      // the 1% budget, in requests
| extend budget_used_pct = round(100.0 * bad / allowed_bad, 1)
| project total, bad, allowed_bad = round(allowed_bad, 1), budget_used_pct
```

**[CHECKPOINT]** **2:** `budget_used_pct` is **well over 100%** (≈900–1000%), i.e., the hour's budget is already blown roughly tenfold.

**[INSTRUCTOR]** *"Over 100% means we've spent more than the entire window's budget. In a real org this freezes feature releases — the error-budget policy says 'stop shipping, start fixing.'"* Mention this is the cultural teeth of SRE, not just a metric.

---

### Step 3 · Build the burn-rate alert

**[PARTICIPANT]** Create a **scheduled query alert** that fires when the short-window burn rate is too high. Save this query, then wrap it in an alert rule.

Alert query (fires a row when burn rate over the last 5 min exceeds 14.4×):
```kusto
let slo = 99.0;
let budget = (100.0 - slo) / 100.0;     // 0.01
requests
| where timestamp > ago(5m)
| summarize total = count(), bad = countif(success == false)
| extend error_rate = todouble(bad) / total
| extend burn_rate  = error_rate / budget
| where burn_rate > 14.4
| project total, bad, error_rate = round(error_rate, 3), burn_rate = round(burn_rate, 1)
```

Create the rule via CLI. **[WARNING]** `--scopes` needs the **resource ID string** (it starts with `/subscriptions/…`), *not* the command that prints it. Step 0 already captured it into `$APPI_ID` — reference that variable; don't paste the `az … show` command (or a `<placeholder>`) into `--scopes`.

```powershell
# $APPI_ID came from Step 0. Confirm it before using it:
$APPI_ID                                                           # must start with /subscriptions/...

$kql = @'
let slo = 99.0;
let budget = (100.0 - slo) / 100.0;
requests
| where timestamp > ago(5m)
| summarize total = count(), bad = countif(success == false)
| extend error_rate = todouble(bad) / total
| extend burn_rate  = error_rate / budget
| where burn_rate > 14.4
| project total, bad, error_rate = round(error_rate, 3), burn_rate = round(burn_rate, 1)
'@

az monitor scheduled-query create `
  -g $RG -n "OrderService-FastBurn" `
  --scopes $APPI_ID `
  --condition "count 'rows' > 0" `
  --condition-query rows=$kql `
  --evaluation-frequency 5m --window-size 5m `
  --severity 1 `
  --description "Fast burn: >14.4x error budget burn over 5 min"
```
**[TIP]** In PowerShell the line-continuation is a backtick `` ` ``, **not** `\`; and the closing `'@` of the here-string must sit at column 0 (no leading spaces) or it's a parse error.

**[CHECKPOINT]** **3:** the rule appears under **Monitor → Alerts → Alert rules**, enabled, severity 1.

**[INSTRUCTOR]** Explain the two-window philosophy without over-engineering it for the timebox: *"Production SRE uses **multi-window, multi-burn-rate** alerts — a fast window (page) and a slow window (ticket) — to catch both sudden outages and slow leaks while suppressing flapping. We're building the fast one; the slow one is your stretch goal."*

**[TIP]** If `--condition-query` syntax fights you on screen, build the rule in the portal (**Alerts → Create → Scheduled query rule**) — same result, less quoting pain. Pre-decide which path you'll demo.

---

### Step 4 · Burn the budget live

**[PARTICIPANT]** Drive a burst of failures and watch the alert fire (leave `app.py` running):
```powershell
# hammer the service so the 5-min error rate spikes past 14.4x burn
1..150 | ForEach-Object { try { Invoke-RestMethod http://localhost:5000/order | Out-Null } catch {} }
```

**[CHECKPOINT]** **4:** within a couple of evaluation cycles the **OrderService-FastBurn** alert moves to *Fired* in Monitor → Alerts.

**[INSTRUCTOR]** **[WARNING]** Alert evaluation lags — start this burst *early* and move on to Step 5 while it cooks. Come back to the fired alert as the visible payoff.

**[TASK]** before it fires, predict — at ~90% success (10% error rate) over 5 minutes, what burn rate does that imply against a 1% budget? Should the rule fire?

**[ANSWER]** error_rate ≈ 0.10; burn_rate = 0.10 / 0.01 = **10×**. That's below the 14.4× threshold, so a steady 10% would *not* trip the fast-burn rule — which is why Step 4 tells you to *hammer* the service (concentrating failures pushes the 5-min error rate higher). Great teaching moment: thresholds encode how much pain you tolerate before paging.

**[INSTRUCTOR]** This is the lab's sharpest insight — surface it: *"A 'bad' steady state can sit under your page threshold by design; you page on **acceleration**, not on **badness**. Tune 14.4× to your service's reality."*

---

### Step 5 · SRE dashboard

**[PARTICIPANT]** Extend the L1 Workbook (or add a new one) with three reliability tiles:

| Tile | Source | Visualization |
|------|--------|---------------|
| SLI availability over time | Step 1 query | Time chart, with a threshold line at 99 |
| Error budget consumed (1h) | Step 2 query | Stat / single value |
| Burn rate (5m) | Step 3 query (drop the `where burn_rate >` filter) | Time chart |

**[CHECKPOINT]** **5:** a saved dashboard shows availability dipping below the 99 line, budget >100%, and burn-rate spikes aligned to your Step 4 burst.

---

### Expected end state
**[PARTICIPANT]** An availability SLI in KQL; a computed 1% error budget showing massive over-spend; an enabled fast-burn alert that fired during the live burst; and an SRE dashboard tying all three together — all built on L1's telemetry.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| SLI query empty | No fresh telemetry | Re-run Step 0's `ps-scripts/load.ps1`; wait for ingestion |
| `budget_used_pct` is null | `allowed_bad` = 0 (too few requests) | Generate more load so `total` is non-trivial |
| Alert never fires | Evaluation lag, or burn under threshold | Wait 2 cycles; concentrate failures (Step 4); verify threshold |
| CLI alert create fails on quoting | Shell escaping of the KQL | Build the rule in the portal instead |
| `LinkedInvalidPropertyId … 'az' at scopes[0]` | Pasted the `az … show` command (or a `<placeholder>`) into `--scopes` instead of the resource ID it prints | Use `$APPI_ID` from Step 0; it must start with `/subscriptions/…` |
| Command mangled / wrong args | Used bash `\` line-continuation in PowerShell | PowerShell continuation is a backtick `` ` ``; use the Step 3 block as written |
| Divide-by-zero in burn_rate | `total` = 0 in the 5-min window | Ensure the app is receiving traffic during evaluation |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Add the **slow-burn** companion alert: 1-hour window, burn rate > 1×, **severity 3** (ticket, not page). You now have a two-window alerting strategy.
2. Convert availability to a **latency SLI** instead: % of requests under 500 ms (`countif(duration < 500)`), with a 95% SLO.
3. Add an **error-budget-remaining** stat (`100 − budget_used_pct`, floored at 0) and color it red when exhausted.

**[ANSWER]** (task 2 SLI):
```kusto
requests
| where timestamp > ago(1h)
| summarize total = count(), fast = countif(duration < 500)
| extend latency_sli = round(100.0 * fast / total, 3)
```

---

### Self-check
**[PARTICIPANT]** 1. State the difference between SLI, SLO, and SLA in one sentence each. 2. With a 99% SLO and 1,000 requests, how many failures does the error budget allow? 3. Why page on burn rate rather than on raw error count? 4. What does a burn rate of 1× mean?

**[ANSWER]** (1) SLI = the measured number (good/valid); SLO = the internal target for it; SLA = the external, often contractual promise. (2) 1% of 1,000 = **10** failures. (3) Burn rate normalizes by budget and window, so it pages on the *rate of consumption* (acceleration) and adapts to traffic volume, avoiding both false pages at low traffic and missed leaks at high traffic. (4) Spending the error budget exactly fast enough to exhaust it precisely at the end of the window — the sustainable boundary.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"You've turned raw latency into a promise with teeth — an SLI, an SLO, a budget that visibly burned, and an alert that paged on acceleration. **Keep everything.** Block B is about the flip side: when alerts like this multiply into hundreds during a real incident. Next, in **L2b**, we make the alert itself smarter — a **seasonal forecast** that knows the shape of normal, instead of a fixed line — and then Block B (**L3**) tackles alert noise and correlation, turning an alert storm into a handful of actionable signals."*
**[PARTICIPANT]** **Do not delete resources.**
