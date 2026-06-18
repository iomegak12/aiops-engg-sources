# Block B · Lab 4b — Incident Severity Scoring & Prioritization
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block B · Lab 4b — Incident Severity Scoring & Prioritization (topology-aware)**. Sibling labs in this block: Lab 3 — Event Correlation & Noise Reduction (rule-based), Lab 4 — Alert-Storm Clustering (ML). Consumes the correlated/deduped incidents from L3/L4 and **ranks** them; feeds the L5 RCA queue and the L11 risk gate. Builds on Block A/B telemetry. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. App and scoring code is Python; queries are KQL.

**Self-contained:** this lab needs only the Block A resource group (Log Analytics + App Insights) and the `.env` connection string Lab 1 wrote. Step 0 re-derives all state and regenerates **two** concurrent incidents itself by running `storm.py` (Lab 3) twice, so there is a real queue to rank. The scorer lives in the complete, runnable `severity.py` (Appendix A / repo root); the per-service weights live in `business_impact.json` (Appendix A). No Data Collection Rule, custom table, or external asset bundle required.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L4b · Incident Severity Scoring & Prioritization
**Module 3 · Block B · 70 min · Core**

**[PRE-CLASS]** **setup**
- Participants need their Block A resource group (Log Analytics + App Insights) from Lab 1. This lab **re-derives all state itself** in Step 0 — it does not assume any L1/L3/L4 shell variables survived.
- Have `storm.py` (Lab 3, Appendix A), `topology.json`, `severity.py` (Appendix A), and `business_impact.json` (Appendix A) in the working folder. `severity.py` reads the storm back from the workspace via `azure-monitor-query` + `DefaultAzureCredential` (same pattern as `rca_agent.py`) — confirm those deps are installed and `az login` works.
- App Insights ingestion has the usual **2–5 min lag** — generate **both** storms early so they're queryable when scoring starts.
- Dry-run `python scripts/severity.py` once and note the order so you can demo the ranking without hunting live.
- Decide your "queue story": this guide runs **two** concurrent incidents — a **db-failover** (big blast radius, high impact) and a smaller **cache-eviction** — so the room sees the scorer *choose* between them rather than just label one.

**[INSTRUCTOR]** **Timebox (70 min):** Brief 0:00–0:05 · Pull the incident queue 0:05–0:20 · Blast radius from topology 0:20–0:35 · Priority score 0:35–0:55 · Emit ranked queue & re-weight 0:55–1:05 · Wrap 1:05–1:10.

---

### Objectives
By the end, participants can: pull the **live queue** of concurrent incidents (one row per `incident_id`) from the correlated storm; compute a **blast radius** for each incident's root service from `topology.json` (count of transitively downstream-dependent services); attach a per-service **business-impact** weight; combine them into a single **priority score** = `severity_weight × blast_radius × business_impact`; and emit a **ranked on-call queue** that puts the highest-priority incident first. This replaces ranking by raw alert severity with a *topology- and business-aware* ranking — the input the L5 RCA agent works first and the L11 risk gate scores.

**[INSTRUCTOR]** Frame the stakes from on-call reality: *"L3 collapsed 120 alerts into one incident. But at 3 a.m. you rarely have one incident — you have five, all red, all 'Sev2.' The skill isn't reading them faster; it's knowing which one to work **first**. Raw severity can't tell you that — a Sev2 on the database that everything depends on beats a Sev1 on a probe nobody routes through."*

---

### Scenario
**[PARTICIPANT]** Two incidents are live at once: a **database failover** (root `db`, cascading into api/cache/queue) and a smaller **cache mass-eviction** (root `cache`). Both surface as walls of "Sev2" alerts. Raw severity says they're roughly equal. Your job: score each incident by *how much of the system it actually threatens* — blast radius × business impact × severity — and hand on-call a single ranked queue that says, unambiguously, work `db-failover` first.

---

### Architecture / flow

```mermaid
flowchart LR
    L3["Correlated incidents<br/>(from L3/L4 · one row per incident_id)"] --> Q["severity.py<br/>get_incidents() over AppTraces"]
    TOPO["topology.json<br/>depends_on edges"] --> BR["blast_radius(root)<br/>downstream dependents"]
    IMPACT["business_impact.json<br/>per-service weight"] --> SCORE
    Q --> SCORE["priority_score =<br/>sev_weight x blast_radius x impact"]
    BR --> SCORE
    SCORE --> RANK["Ranked on-call queue<br/>(score-desc)"]
    RANK --> L5["L5 RCA agent<br/>works #1 first"]
    RANK --> L11["L11 risk gate<br/>risk_tier / approval"]
```

**[INSTRUCTOR]** The key idea to land: *"Scoring is **policy**, not physics. We pick three factors — severity, blast radius, business impact — and a way to combine them. Change the weights and the queue re-orders. That's a feature: the score encodes what *your* org decides matters, transparently, instead of hiding it in a human's gut feel at 3 a.m."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** This lab is **self-contained** — even in a brand-new shell on a later day, this step re-derives everything and **regenerates two concurrent incidents** so there's a real queue to rank.

```powershell
$RG     = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN   = az monitor app-insights component show  -g $RG --query "[0].connectionString" -o tsv
$LAW_ID = az monitor log-analytics workspace list -g $RG --query "[0].customerId"        -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:LAW_ID = $LAW_ID                                       # severity.py reads this

az login                                                    # DefaultAzureCredential (scorer reads the workspace)
python scripts/storm.py --incident db-failover    --count 120       # incident A: big blast radius, high impact
python scripts/storm.py --incident cache-eviction --count 90        # incident B: smaller blast radius
Write-Host "Bootstrap OK. LAW_ID=$LAW_ID"
```

**[CHECKPOINT]** **0:** `.env` exists, `$env:LAW_ID` prints a GUID, and both `storm.py` runs report `Emitted N alerts`. Allow 2–5 min for ingestion before Step 1.

**[TIP]** `storm.py` is the same self-contained generator from Lab 3 (Appendix A there). Running it twice with different `--incident` names gives two distinct `incident_id` values in `traces` — that's your queue. `severity.py` reads them back as `AppTraces` via `azure-monitor-query`, exactly as `rca_agent.py` does. You need the Lab 5 deps for the scorer (`pip install -r requirements.txt` covers `azure-monitor-query`, `azure-identity`).

---

### Step 1 · Pull the current incident queue

**[PARTICIPANT]** Reduce both storms to **one row per incident** — the queue on-call is staring at. Root service = earliest-firing service; worst severity = lowest numeric sev; plus the set of affected services. In **Application Insights → Logs**:
```kusto
let Alerts = traces
  | where timestamp > ago(30m) and tostring(customDimensions.signal_type) == "alert_storm"
  | extend Service=tostring(customDimensions.alert_service), Severity=tostring(customDimensions.alert_severity),
           AlertName=tostring(customDimensions.alert_name), Resource=tostring(customDimensions.alert_resource),
           Incident=tostring(customDimensions.incident_id), TimeGenerated=timestamp;
Alerts
| summarize
    root_service = arg_min(TimeGenerated, Service),
    worst_sev    = min(toint(Severity)),                    // sev1 < sev2; lower = worse
    services     = make_set(Service),
    alerts       = count(),
    started      = min(TimeGenerated)
  by incident = Incident
| project incident, root_service, worst_sev, alerts, services, started
| order by started asc
```

**[CHECKPOINT]** **1:** **two** rows come back — `db-failover` (root `db`, worst_sev 1) and `cache-eviction` (root `cache`, worst_sev 2) — each with its affected-service set and alert count.

**[TIP]** This is the same `let Alerts = traces | ... ;` preamble convention from Lab 3 — it lifts the alert fields out of `customDimensions` into clean columns (`Service`, `Severity`, `Incident`, `TimeGenerated`). The `arg_min(TimeGenerated, Service)` is the L3 root-cause trick: the service whose alert fired **first** is the root. Each query block is complete and standalone — copy the whole block.

**[INSTRUCTOR]** *"Stop on this output. By raw severity you'd page on `db-failover` (it has a Sev1) and treat `cache-eviction` (Sev2) as lower. That happens to be right here — but only by luck of the severity label. We're about to compute a number that's right for the right reason, and that holds even when both incidents wear the same severity badge."*

---

### Step 2 · Compute the blast radius from topology

**[PARTICIPANT]** Blast radius answers: *if this root service is down, how many other services does it take with it?* `topology.json` stores **upstream** edges — `"api": {"depends_on": ["db","cache"]}` means api is **downstream** of db and cache. So the blast radius of a root is the count of services whose dependency chain **transitively includes the root**.

`severity.py` computes this in plain Python (no KQL needed — topology is static). The core:
```python
def blast_radius(root: str) -> int:
    """Count services transitively DOWNSTREAM-dependent on `root`."""
    def reaches(service, target, seen):
        if service in seen:
            return False
        seen.add(service)
        for dep in TOPO.get(service, {}).get("depends_on", []):
            if dep == target or reaches(dep, target, seen):
                return True
        return False
    return sum(1 for svc in TOPO if svc != root and reaches(svc, root, set()))
```

Verify the radii directly:
```powershell
python -c "from severity import blast_radius; print({s: blast_radius(s) for s in ['db','cache','queue','api']})"
```

**[CHECKPOINT]** **2:** prints `{'db': 3, 'cache': 1, 'queue': 0, 'api': 0}`. `db` takes **3** services down (api, cache, queue all transitively depend on it); `cache` takes **1** (api); leaf-consumer `queue` and top-of-stack `api` take **0**.

**[TASK]** why does `api` have a blast radius of 0 even though it's the most *visible* service in a storm (it throws the most downstream alerts)?

**[ANSWER]** because **nothing depends on `api`** — it's the top of the dependency stack (`depends_on` points the other way). Blast radius measures *dependents*, not *alert volume*. `api` is loud because it sits downstream of everything and surfaces their failures, but if `api` itself were the root, no other service would fall over. This is exactly why ranking by alert volume (which `api` would win) is misleading, and ranking by blast radius is not.

**[INSTRUCTOR]** *"This is the topology insight from L3's stretch goal, now made quantitative. Correlation told us *which* alerts belong together; blast radius tells us *how much it matters* that they do. Same `topology.json` the L5 RCA agent walks — we're just counting it instead of reasoning over it."*

---

### Step 3 · Compute the priority score

**[PARTICIPANT]** Now combine three factors into one number:

```
priority_score = severity_weight  ×  blast_radius  ×  business_impact
```

- **severity_weight** — `Sev1 = 1.0`, `Sev2 = 0.6`, `Sev3 = 0.3` (worse severity, larger weight).
- **blast_radius** — from Step 2 (we use `blast_radius + 1` so a real, single-service incident never scores zero).
- **business_impact** — a per-service weight from `business_impact.json`: `{"db":1.0,"api":0.9,"cache":0.5,"queue":0.4,"probe":0.2}`. The database is worth more down than a probe.

`severity.py` loads `topology.json` + `business_impact.json`, pulls each incident's root + worst severity from the workspace (the Step 1 query, as `AppTraces`/`Properties.*`), and returns the ranked list. Run it:
```powershell
python scripts/severity.py
```

**[CHECKPOINT]** **3:** the scorer prints a ranked queue and **`db-failover` outranks `cache-eviction`**. The arithmetic:

| incident | root | sev (weight) | blast (+1) | impact | priority_score |
|----------|------|--------------|------------|--------|----------------|
| `db-failover`    | `db`    | Sev1 → 1.0 | 3 → 4 | 1.0 | **4.0** |
| `cache-eviction` | `cache` | Sev2 → 0.6 | 1 → 2 | 0.5 | **0.6** |

`db-failover` wins by a wide margin — bigger blast radius **and** higher business impact, even before the severity edge.

**[INSTRUCTOR]** *"Note the score separated them by ~7×, not the narrow gap raw severity would suggest. And here's the teaching beat: even if you **forced both incidents to Sev2** (so severity_weight ties at 0.6), db still wins 2.4 to 0.6 on blast radius × impact alone. The topology and business weights — not the severity label — are doing the real work. That's the whole point of the lab."*

---

### Step 4 · Emit the ranked on-call queue

**[PARTICIPANT]** The deliverable is one line per incident, score-descending — the prioritized work order on-call follows top-down. `severity.py`'s `main()` already prints it:
```powershell
python scripts/severity.py
```
Expected shape:
```text
Ranked on-call queue (2 incidents, score-desc):
  #1  score=4.0    incident=db-failover     root=db    sev=1 blast=3 impact=1.0
  #2  score=0.6    incident=cache-eviction  root=cache sev=2 blast=1 impact=0.5
```

**[CHECKPOINT]** **4:** the queue lists `db-failover` at **#1** and `cache-eviction` at **#2**, each line carrying the score and its factors so the ranking is auditable, not opaque.

**[TASK]** raise `cache`'s weight in `business_impact.json` from `0.5` to a large value (try `5.0`) and re-run `python scripts/severity.py`. Does the order flip? What does that tell you about the score?

**[ANSWER]** at `cache = 5.0`, cache-eviction scores `0.6 × 2 × 5.0 = 6.0`, which **beats** db-failover's `4.0` — the order **flips**. The lesson: the priority score is a **policy choice**, not an objective truth. The three factors trade off against one another, and whoever sets `business_impact.json` (and the severity/blast weights) is encoding what the org has decided matters. That's a feature — the policy is *explicit, versioned, and reviewable* in a JSON file — but it means the weights deserve the same governance as code. Set `cache` back to `0.5` before moving on.

**[INSTRUCTOR]** *"Land the governance point: because the policy is a checked-in file, you can diff it, PR it, and explain a paging decision after the fact — 'we worked db first because the score said 4.0 vs 0.6, here's the weights file.' Try doing that with someone's 3 a.m. intuition. Forward pointer: in **L11** this exact score feeds `guardrails.risk_tier()` and the approval + blast-radius gate — a high-priority, wide-blast incident is precisely what should *require a human* before any auto-remediation fires."*

**[INSTRUCTOR]** **Connecting back to L3/L4:** *"This lab consumes L3/L4's output directly — their one-row-per-incident, root-named signals are our queue. L3 reduced noise; L4 clustered storms the rules hadn't seen; we **rank** what's left. The pipeline is: many alerts → correlated incidents (L3/L4) → **prioritized queue (here)** → RCA on the top item (L5) → governed remediation (L10/L11)."*

---

### Expected end state
**[PARTICIPANT]** Two concurrent incidents reproduced in App Insights; a KQL query that reduces them to a one-row-per-incident queue; a `blast_radius()` that counts downstream dependents from `topology.json`; a `business_impact.json` weight map; and `severity.py` emitting a ranked on-call queue where `db-failover` (score 4.0) outranks `cache-eviction` (score 0.6), with every scoring factor shown.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| `python scripts/severity.py` prints an empty queue | Storms not ingested yet, or only one generated | Re-run Step 0's two `storm.py` commands; wait 2–5 min |
| `KeyError: 'LAW_ID'` | Step 0 not run in this shell | Re-run Step 0 (sets `$env:LAW_ID`) |
| Tool auth error reading the workspace | `DefaultAzureCredential` has no login | Run `az login`; confirm subscription access |
| Only one incident in the queue | Second `storm.py` skipped, or both used the same `--incident` | Re-run with **distinct** `--incident` names (`db-failover`, `cache-eviction`) |
| `blast_radius` all zeros | `topology.json` missing/edited so no `depends_on` edges resolve | Restore `topology.json` (Lab 5 Appendix A) — db must have downstream dependents |
| `cache-eviction` outranks `db-failover` unexpectedly | `business_impact.json` weights were edited (e.g. the Step 4 task) | Reset `cache` to `0.5`; re-run |
| Score is 0 for a real incident | Root service absent from `business_impact.json` | The scorer floors unknown roots at `0.1`; add the service to the weight map |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. **Feed the score into governance.** Import `guardrails.risk_tier()` (L11) and gate the queue: any incident whose `priority_score` exceeds a threshold gets `require-human` regardless of action — wire `severity.py`'s output into `guardrails.approval_decision()`.
2. **SLA-aware aging.** Bump the score of stale incidents: multiply by `(1 + age_minutes / SLA_minutes)` so an old-but-mid-priority incident eventually overtakes a fresh high-priority one and can't starve forever.
3. **Weight by active users.** Replace the static `business_impact.json` weight with a live signal — e.g. current request rate or active-user count per service from App Insights — so impact reflects *actual* traffic at incident time, not a fixed guess.

**[ANSWER]** (task 1 — gate snippet):
```python
from guardrails import approval_decision
from severity import rank_incidents

THRESHOLD = 1.0
for inc in rank_incidents():
    gate = "require-human" if inc["priority_score"] >= THRESHOLD else approval_decision("flush_cache", inc["blast_radius"])
    print(inc["incident"], inc["priority_score"], "->", gate)
```
`db-failover` (4.0 ≥ 1.0) forces `require-human`; a low-score incident on a single target can fall through to `approval_decision`'s auto-approve path. This is the seam L11 builds on.

---

### Self-check
**[PARTICIPANT]** 1. What are the three factors in the priority score, and why each? 2. What does "blast radius" count, and why is it different from alert volume? 3. Why can `api` have a blast radius of 0 while throwing the most alerts? 4. In what sense is the priority score a "policy choice"? 5. How does this lab's output feed L5 and L11?

**[ANSWER]** (1) `severity_weight` (how bad the worst alert is), `blast_radius` (how much of the system depends on the root), and `business_impact` (how much that root is worth) — together they capture *bad × wide × valuable*, which raw severity alone misses. (2) It counts services **transitively downstream-dependent** on the root (from `topology.json`'s `depends_on` edges); alert volume counts *symptoms*, which pile up on downstream services that aren't the root. (3) `api` is top of the dependency stack — nothing depends on it, so its blast radius is 0; it's loud only because it surfaces every upstream failure. (4) The factors and their weights (`business_impact.json`, the sev weights) are chosen, versioned, and reviewable; change them and the queue re-orders — there's no objective ranking, only the org's encoded priorities. (5) L5's RCA agent works the **#1-ranked** incident first instead of an arbitrary one; L11's risk gate scores the same number to decide what `require-human` before remediation.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"You took the noise-reduced incidents from L3/L4 and turned a flat 'everything's Sev2' wall into a ranked work order — topology- and business-aware, transparent, and reproducible from a checked-in policy file. **Keep `severity.py` and `business_impact.json`.** Next, in **L4c**, you'll scope each incident to the services that move together (its blast radius), and then in L5 the RCA agent stops guessing which incident to investigate and works the **highest-priority**, tightly-scoped one first — and later, in L11, this same score becomes the dial on the governance gate that decides what a human must approve before anything auto-remediates."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — `severity.py` and `business_impact.json` (complete, in `scripts/` (code) / `data/` (JSON))

`business_impact.json`
```json
{
  "db":    1.0,
  "api":   0.9,
  "cache": 0.5,
  "queue": 0.4,
  "probe": 0.2
}
```

`severity.py`
```python
#!/usr/bin/env python
"""
severity.py - auto severity scoring & prioritization for concurrent incidents (Lab 4b spine).

Self-contained: it reads the alert storms Lab 3/4 emit (via storm.py) back from the
Log Analytics workspace, plus two local JSON assets (topology.json, business_impact.json).
It ranks the live incident queue by a PRIORITY SCORE so the L5 RCA agent works the
highest-priority incident first, and feeds the L11 risk gate (guardrails.risk_tier).

    PRIORITY SCORE = severity_weight  x  blast_radius  x  business_impact

where
    severity_weight  Sev1=1.0, Sev2=0.6, Sev3=0.3 (worse severity -> larger weight)
    blast_radius     count of services transitively DOWNSTREAM-dependent on the root
                     (from topology.json's depends_on edges)
    business_impact  per-service weight from business_impact.json

Labs 11+ reuse this with:  from severity import rank_incidents, blast_radius

Environment (set by each lab's Step 0 bootstrap; run `az login` first):
    LAW_ID            Log Analytics workspace customer id (GUID)
"""
import json
import os

from azure.identity import DefaultAzureCredential
from azure.monitor.query import LogsQueryClient

TOPO = json.load(open("data/topology.json"))                  # {"api": {"depends_on": ["db","cache"]}, ...}
IMPACT = json.load(open("data/business_impact.json"))         # {"db": 1.0, "api": 0.9, ...}
_logs = LogsQueryClient(DefaultAzureCredential())
_WS = os.environ.get("LAW_ID", "")

# Sev1 is worst. The storm stamps numeric severities ("1","2","3") in customDimensions.
SEV_WEIGHT = {1: 1.0, 2: 0.6, 3: 0.3}


def _run_kql(kql: str) -> list[dict]:
    r = _logs.query_workspace(_WS, kql, timespan=None)
    t = r.tables[0]
    return [dict(zip(t.columns, row)) for row in t.rows]


def blast_radius(root: str) -> int:
    """Count services transitively DOWNSTREAM-dependent on `root`.

    topology.json stores upstream edges (a "depends_on" b means a is downstream of b).
    So the blast radius of a root is every service whose dependency chain transitively
    includes the root. We resolve the transitive closure of depends_on, then count the
    services (other than the root) that reach the root through it.
    """
    def reaches(service: str, target: str, seen: set) -> bool:
        if service in seen:
            return False
        seen.add(service)
        for dep in TOPO.get(service, {}).get("depends_on", []):
            if dep == target or reaches(dep, target, seen):
                return True
        return False

    return sum(1 for svc in TOPO if svc != root and reaches(svc, root, set()))


def sev_weight(worst_sev: int) -> float:
    """Map a numeric worst severity (1/2/3) to its scoring weight; unknown -> Sev3 floor."""
    return SEV_WEIGHT.get(int(worst_sev), SEV_WEIGHT[3])


def get_incidents() -> list[dict]:
    """Return one row per live incident_id from the workspace: root service
    (earliest-firing), worst severity, and the set of affected services.

    Reads the storm Lab 3/4 emitted; in the workspace the App Insights `traces`
    table is `AppTraces` and `customDimensions` is `Properties`.
    """
    kql = """
    let Alerts = AppTraces
        | where TimeGenerated > ago(30m) and tostring(Properties.signal_type) == "alert_storm"
        | extend Service  = tostring(Properties.alert_service),
                 Severity  = toint(Properties.alert_severity),
                 Incident  = tostring(Properties.incident_id),
                 TimeGenerated = TimeGenerated;
    Alerts
    | summarize
        root_service = arg_min(TimeGenerated, Service),
        worst_sev    = min(Severity),
        services     = make_set(Service),
        alerts       = count(),
        started      = min(TimeGenerated)
      by incident = Incident
    | order by started asc
    """
    return _run_kql(kql)


def rank_incidents() -> list[dict]:
    """Pull the live incident queue and rank it by PRIORITY SCORE, score-descending."""
    ranked = []
    for inc in get_incidents():
        root = inc["root_service"]
        radius = blast_radius(root)
        impact = IMPACT.get(root, 0.1)               # unknown service -> small floor weight
        weight = sev_weight(inc["worst_sev"])
        # blast_radius can be 0 for a leaf root; +1 so a real incident never scores 0.
        score = round(weight * (radius + 1) * impact, 3)
        ranked.append({
            "incident":       inc["incident"],
            "root_service":   root,
            "worst_sev":      int(inc["worst_sev"]),
            "blast_radius":   radius,
            "business_impact": impact,
            "sev_weight":     weight,
            "priority_score": score,
            "alerts":         inc.get("alerts"),
        })
    ranked.sort(key=lambda x: x["priority_score"], reverse=True)
    return ranked


def main():
    queue = rank_incidents()
    print(f"Ranked on-call queue ({len(queue)} incidents, score-desc):")
    for rank, inc in enumerate(queue, start=1):
        print(
            f"  #{rank}  score={inc['priority_score']:<6} "
            f"incident={inc['incident']:<16} root={inc['root_service']:<6} "
            f"sev={inc['worst_sev']} blast={inc['blast_radius']} "
            f"impact={inc['business_impact']}"
        )


if __name__ == "__main__":
    main()
```
> Note: in the workspace the App Insights `traces` table is `AppTraces` and `customDimensions` is `Properties` — that's why the scorer KQL (which runs via `azure-monitor-query` against the workspace) uses those names, while the portal **Logs** query in Step 1 uses `traces` / `customDimensions`. Same convention as `rca_agent.py`.

### Appendix B — Cleanup
```powershell
# No new persistent Azure resources are created by this lab — severity.py only reads the workspace.
# Optional: reset the policy file if the Step 4 task left it edited.
@'
{
  "db":    1.0,
  "api":   0.9,
  "cache": 0.5,
  "queue": 0.4,
  "probe": 0.2
}
'@ | Out-File -FilePath business_impact.json -Encoding utf8
# Resource-group teardown handled course-wide (Lab 1, Appendix D).
```
