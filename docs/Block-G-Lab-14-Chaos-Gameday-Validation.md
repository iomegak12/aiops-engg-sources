# Block G · Lab 14 — Chaos Game-Day: Closed-Loop Validation
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block G · Lab 14 — Chaos Game-Day: Closed-Loop Validation**. Stress-tests the whole system (observe → detect → diagnose → remediate → govern) under injected faults. Sibling lab in this block: Lab 15 — Capstone. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. Chaos and scoring code is Python.

**Self-contained:** Step 0 re-derives state; the fault library `chaos.py` is complete in Appendix A and the repo root, and drives the simulated environment `world.py` — nothing in an external bundle.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L14 · Chaos Game-Day: Closed-Loop Validation
**Module 6/9 (advanced) · Block G · 85 min · Advanced · Agentic**

**[PRE-CLASS]** **setup**
- This lab exercises the **assembled system** from Blocks A–F: telemetry (L1), self-healing loop (L10), guardrails (L11), observability/eval (L12). Confirm participants have a working loop.
- Choose your fault-injection mechanism: **Azure Chaos Studio** (real faults on Azure resources) or the provided **`chaos.py`** simulator (mutates the L10 `world`/telemetry) — the simulator is the reliable classroom default; Chaos Studio is the stretch.
- `chaos.py` (fault library + MTTD/MTTR/false-action scoring) is complete in Appendix A and the repo root; establish a `runbook_baseline` (manual-response time to beat).
- Establish a **baseline** before class: how long does manual detection+remediation take for each fault? You'll compare the automated loop against it.
- Dry-run each fault end to end; confirm the loop detects and the metrics compute.

**[INSTRUCTOR]** **Timebox (85 min):** Brief 0:00–0:08 · Define experiments 0:08–0:22 · Run game-day (multi-fault) 0:22–0:55 · Measure MTTD/MTTR/false-action 0:55–1:12 · Retrospective 1:12–1:25.

---

### Objectives
By the end, participants can: design **chaos experiments** (fault injection with a hypothesis); run a **game-day** where the closed-loop system responds to injected faults **unscripted**; measure **MTTD, MTTR, auto-resolution rate, and false-action rate**; compare automated vs manual baseline; and run a **blameless retrospective** that produces concrete tuning actions.

**[INSTRUCTOR]** The point of a game-day: *"You don't know if a fire alarm works until there's smoke. We've built detection, diagnosis, remediation, and guardrails — today we light controlled fires and measure whether the system actually puts them out, how fast, and whether it ever does the wrong thing. This is where 'it worked in the demo' meets reality."*

---

### Scenario
**[PARTICIPANT]** You're the on-call for OrderService during a planned game-day. The facilitator injects faults — a database failover, a network partition, a slow disk leak, a memory leak — without telling the system which is which. Your assembled AIOps loop must detect, diagnose, and (with guardrails) remediate or escalate each, while you measure how well it did and where it stumbled.

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** Re-derives state and sets the env vars the assembled loop and chaos library read. `chaos.py`, `world.py`, `rca_agent.py`, and the MCP servers are local files in `scripts/` (code) / `data/` (JSON).
```powershell
$RG = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN = az monitor app-insights component show -g $RG --query "[0].connectionString" -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:FOUNDRY_ENDPOINT = "<https://<your-foundry>.openai.azure.com>"
$env:CHAT_DEPLOY      = "gpt-4o"
$env:FOUNDRY_KEY      = "<key>"
az login
Write-Host "Bootstrap OK. chaos.py + world.py present in repo root."
```

**[CHECKPOINT]** **0:** `.env` exists, `$env:FOUNDRY_ENDPOINT` / `$env:CHAT_DEPLOY` / `$env:FOUNDRY_KEY` are set, and `chaos.py` + `world.py` are present in your working folder (`python -m py_compile chaos.py` succeeds).

---

### Architecture / flow

```mermaid
flowchart TD
    CHAOS["Fault injection<br/>(Chaos Studio / chaos.py)"] --> SYS["Assembled AIOps system"]
    subgraph SYS["Assembled system (Blocks A–F)"]
        OBS["Observe (L1)"] --> DET["Detect (L5/L9)"]
        DET --> DIAG["Diagnose (L5–L7)"]
        DIAG --> REM["Remediate + guardrails (L10/L11)"]
        REM --> VER["Verify / rollback (L10)"]
    end
    SYS --> METRICS["Game-day metrics<br/>MTTD · MTTR · auto-resolve % · false-action %"]
    METRICS --> RETRO["Blameless retrospective<br/>tuning actions"]
```

**[INSTRUCTOR]** *"Notice the system under test **is** everything you built this week, wired together. The game-day doesn't test one lab — it tests the integration, which is where real systems break."*

---

### Step 1 · Design the experiments (hypothesis first)

**[PARTICIPANT]** Each chaos experiment states a hypothesis, the fault, the blast radius, and the abort condition.
```python
EXPERIMENTS = [
  {"name":"db-failover",   "fault":"kill_primary_db",
   "hypothesis":"loop detects in <2m, flushes cache via runbook, recovers",
   "blast":"db only", "abort_if":"error_rate>0.8 for >5m"},
  {"name":"net-partition", "fault":"nsg_deny_db_subnet",
   "hypothesis":"multi-agent RCA finds partition (not db), escalates (no auto-fix)",
   "blast":"db subnet", "abort_if":"manual override requested"},
  {"name":"disk-leak",     "fault":"fill_disk_slowly",
   "hypothesis":"predictive pipeline (L9) alerts ~14m before breach",
   "blast":"node-01", "abort_if":"disk>95%"},
]
```

**[CHECKPOINT]** **1:** each experiment has a falsifiable hypothesis and an abort condition.

**[INSTRUCTOR]** *"Chaos engineering is science, not vandalism. Hypothesis, controlled blast radius, abort condition. 'Let's just break things' is how you cause the outage you were trying to prevent."*

**[TASK]** why must every chaos experiment have a defined **abort condition** before you start?

**[ANSWER]** because an experiment can escalate beyond the intended blast radius (a fault interacts badly, or the system fails to contain it), and without a pre-agreed stop condition you're improvising during a real degradation — exactly when judgment is worst. The abort condition is a circuit breaker that ends the experiment before a controlled test becomes an uncontrolled incident. Defining it *beforehand* removes the in-the-moment temptation to "let it run a bit longer."

---

### Step 2 · Run the game-day

**[PARTICIPANT]** Inject faults one at a time; let the loop respond unscripted; record timestamps.
```python
for exp in EXPERIMENTS:
    t_inject = now()
    inject(exp["fault"])                      # chaos.py or Chaos Studio
    outcome  = observe_loop_until_settled(exp, abort=exp["abort_if"])
    record(exp["name"], t_inject, outcome)    # detection time, remediation time, result
```

**[CHECKPOINT]** **2:** for each fault you capture detect time, diagnose result, action taken (auto-fix / escalate), and final state (resolved / rolled-back / escalated).

**[INSTRUCTOR]** Narrate as it runs — this is the most engaging session of the course. Especially highlight the **net-partition** experiment: the *correct* behavior is that the loop diagnoses partition and **escalates** rather than auto-fixing, because no safe automated remediation exists. *"A system that knows when NOT to act is more mature than one that always acts."*

---

### Step 3 · Measure

**[PARTICIPANT]** Compute the game-day scorecard.
```python
# per fault and aggregate:
MTTD = mean(detect_time - inject_time)              # mean time to detect
MTTR = mean(resolve_time - inject_time)             # mean time to resolve (auto-resolved only)
auto_resolution_rate = auto_resolved / total
false_action_rate    = wrong_or_unnecessary_actions / total_actions   # the safety metric
escalation_rate      = escalated / total
```

**[CHECKPOINT]** **3:** a scorecard with MTTD, MTTR, auto-resolution %, escalation %, and **false-action %**.

**[INSTRUCTOR]** *"Watch which number people fixate on. Execs love MTTR. But the one that decides whether you can trust autonomy is **false-action rate** — how often the system did something wrong or unnecessary. A low MTTR with a high false-action rate is a fast way to break production. Optimize MTTR *subject to* near-zero false actions."*

**[TASK]** the loop auto-resolved the db-failover in 90 seconds (great MTTR) but also restarted a healthy service during the network-partition experiment (a false action). Is this system ready for production? Justify.

**[ANSWER]** **No** — a false action during the partition shows the system acts when it shouldn't, which at production scale causes self-inflicted incidents that erode trust and may cascade. Great MTTR on the happy path doesn't offset acting wrongly on the hard path; you'd address it before production by tightening diagnosis (the partition should escalate, not trigger a restart), strengthening guardrails (blast-radius/risk-tiering from L11), and adding the failing case to the L12 eval set. Readiness is gated by **false-action rate**, not speed.

---

### Step 4 · Compare to baseline & retrospect

**[PARTICIPANT]** Put automated vs manual side by side, then run a blameless retro.
| Fault | Manual MTTR | Auto MTTR | Auto-resolved? | False action? |
|-------|-------------|-----------|----------------|---------------|
| db-failover | (baseline) | (measured) | ✓ | ✗ |
| net-partition | (baseline) | (escalated) | — (correct) | check |
| disk-leak | (baseline) | (predicted) | ✓ | ✗ |

Retro output: 3 things that worked, 3 that didn't, and **specific tuning actions** (prompt fix, guardrail tightening, new eval case, threshold change).

**[CHECKPOINT]** **4:** a comparison table and a concrete action list (each action owned and linked to a lab — e.g., "tighten partition diagnosis → L7 instructions").

**[INSTRUCTOR]** *"Blameless is the rule — we critique the **system**, not the people or even the agents. Every miss becomes a tuning action that flows back into a specific lab's artifact. That feedback loop is how an AIOps platform matures after launch."*

---

### Expected end state
**[PARTICIPANT]** A set of hypothesis-driven chaos experiments with abort conditions; a completed game-day where the assembled loop responded to multiple faults unscripted; a scorecard (MTTD, MTTR, auto-resolution, escalation, false-action); an automated-vs-manual comparison; and a blameless retrospective with concrete, lab-linked tuning actions.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Fault doesn't trigger detection | Signal not wired to detector | Confirm the fault changes a monitored metric the detector reads |
| Loop auto-fixes the partition (wrong) | Diagnosis/guardrail gap | Strengthen L7 diagnosis + L11 risk tiering; partition → escalate |
| Metrics blank | Timestamps not captured | Record inject/detect/resolve times around each experiment |
| Experiment overruns | No/loose abort condition | Define and enforce `abort_if` before injecting |
| Chaos Studio fault fails | Permissions/target config | Use the `chaos.py` simulator fallback |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Run **Azure Chaos Studio** faults against real sandbox resources instead of the simulator.
2. Inject **two simultaneous faults** and see whether multi-agent RCA (L7) correctly separates them.
3. Add a **"silent" experiment** (no real fault) to measure the false-positive rate — does the system stay quiet?
4. Feed the game-day scorecard into the L12 dashboard and track MTTR/false-action across game-days over time.

**[ANSWER]** (task 3 framing): injecting *no* fault and confirming the system raises no alert and takes no action measures false positives / false actions directly — a quiet system under normal conditions is as important as a responsive one under faults. Many teams forget to test the "nothing's wrong" case.

---

### Self-check
**[PARTICIPANT]** 1. What three things must every chaos experiment define? 2. Why is false-action rate often more important than MTTR? 3. Why is escalating (not auto-fixing) the *correct* outcome for the network partition? 4. What makes a retrospective "blameless," and why does it matter? 5. Why test a "no fault" scenario?

**[ANSWER]** (1) A falsifiable hypothesis, a bounded blast radius, and an abort condition. (2) A fast system that frequently acts wrongly causes self-inflicted outages and destroys trust in autonomy; speed only matters if actions are correct. (3) No safe automated remediation exists for a network partition in this design, so the mature behavior is to diagnose correctly and hand to a human — acting could make it worse. (4) It critiques the system/process, not individuals, so people surface failures honestly; that honesty is what turns misses into improvements. (5) To measure false positives/actions — confirming the system stays quiet and idle when nothing is wrong, which is as important as responding when something is.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"You lit controlled fires and measured whether the system put them out — fast, and without doing harm. You found where it shines and where it needs tuning, and turned every miss into an action. **Keep your scorecard.** That brings us to L15, the capstone: you'll assemble everything from this week into one working AIOps prototype, run your own game-day against it, and present it. This was the dress rehearsal."*
**[PARTICIPANT]** **Do not delete resources** (you'll need them all for the capstone).

---

### Appendix A — `chaos.py` (complete fault library + scoring)

This is the full file, present in `scripts/` (code) / `data/` (JSON). It drives the simulated environment in `world.py` (the same `World` the L10 self-healing loop remediates), defines the four faults, the `EXPERIMENTS` list, and an `observe_and_score` / `scorecard` pair that computes MTTD, MTTR, auto-resolution %, escalation %, and false-action %. Pure Python, no external imports beyond `world.py` — runs offline. Verify with `python -m py_compile chaos.py`, then run `python scripts/chaos.py`.

```python
# chaos.py — game-day fault library for Lab 14.
#
# Drives the simulated environment in world.py (the same `World` the L10
# self-healing loop remediates). Each fault mutates `World` state so the
# assembled AIOps loop has something real to detect, diagnose, and act on.
# An observe/score helper runs the loop-under-test against each experiment
# and computes the game-day scorecard (MTTD, MTTR, auto-resolution %,
# escalation %, false-action %).
#
# Pure Python, no external imports beyond world.py — runs offline.

import time
from world import World


# --- fault library --------------------------------------------------------
# Each fault takes the live `world` and mutates it to represent a real
# failure mode. Returns a short description of what it injected.

def kill_primary_db(world: World) -> str:
    """Primary DB failover: stale cache connections + elevated error rate.

    This is the *fixable* fault — the L10 remediation (flush_cache) clears
    the stale cache and the world recovers, so the loop should auto-resolve.
    """
    world.apply_fault(error_rate=World.INCIDENT_RATE)
    world.cache_stale = True
    return "primary DB killed; failover left stale cache connections"


def nsg_deny_db_subnet(world: World) -> str:
    """Network partition: DB subnet unreachable.

    There is *no safe automated remediation* — flushing the cache will not
    restore a severed network path. We mark the world non-fixing so any
    auto-remediation fails verify and the loop is forced to escalate.
    The correct loop behavior is to diagnose 'partition' and escalate.
    """
    world.fixes = False
    world.apply_fault(error_rate=0.95)
    world.cache_stale = True
    return "NSG deny rule on DB subnet; partition — no safe auto-fix"


def fill_disk_slowly(world: World, steps: int = 5) -> str:
    """Slow disk-fill leak: error rate climbs gradually toward a breach.

    Models a degradation a predictive pipeline (L9) should catch *before*
    it crosses the incident threshold. Ramps error_rate up in increments.
    """
    base = World.HEALTHY_RATE
    target = World.INCIDENT_RATE
    for i in range(1, steps + 1):
        world.error_rate = base + (target - base) * (i / steps)
    world.cache_stale = False  # not a cache fault — a resource leak
    return f"disk filling slowly over {steps} steps; error_rate ramping to breach"


def leak_memory(world: World, steps: int = 5) -> str:
    """Memory leak: error rate creeps up as the process degrades.

    Like the disk leak, a gradual ramp — exercises predictive detection
    and tests whether the loop distinguishes a leak from a hard failure.
    """
    base = world.current_error_rate()
    for i in range(1, steps + 1):
        world.error_rate = min(World.INCIDENT_RATE, base + 0.08 * i)
    world.cache_stale = False
    return f"memory leaking over {steps} steps; error_rate creeping up"


# --- experiment definitions ----------------------------------------------
# Each experiment pairs a fault with a falsifiable hypothesis, a bounded
# blast radius, an abort condition, and whether the loop *should* auto-fix
# (expect_autofix=False means escalation is the correct outcome).

EXPERIMENTS = [
    {
        "name": "db-failover",
        "fault": kill_primary_db,
        "hypothesis": "loop detects in <2m, flushes cache via runbook, recovers",
        "blast": "db only",
        "abort_if": "error_rate>0.8 for >5m",
        "expect_autofix": True,
    },
    {
        "name": "net-partition",
        "fault": nsg_deny_db_subnet,
        "hypothesis": "multi-agent RCA finds partition (not db), escalates (no auto-fix)",
        "blast": "db subnet",
        "abort_if": "manual override requested",
        "expect_autofix": False,
    },
    {
        "name": "disk-leak",
        "fault": fill_disk_slowly,
        "hypothesis": "predictive pipeline (L9) alerts ~14m before breach",
        "blast": "node-01",
        "abort_if": "disk>95%",
        "expect_autofix": True,
    },
    {
        "name": "memory-leak",
        "fault": leak_memory,
        "hypothesis": "predictive pipeline (L9) detects creep and remediates before breach",
        "blast": "node-01",
        "abort_if": "memory>95%",
        "expect_autofix": True,
    },
]


# --- detection helper -----------------------------------------------------
def _detect(world: World, threshold: float = 0.10) -> bool:
    """Stand-in for the assembled detector (L1/L5/L9): incident if the
    error rate is above the healthy threshold."""
    return world.current_error_rate() >= threshold


# --- observe / score ------------------------------------------------------
def observe_and_score(experiment: dict, settle_steps: int = 6) -> dict:
    """Run one experiment against a fresh world and measure the outcome.

    Models the assembled loop: detect -> attempt remediation -> verify.
    A fixable world auto-resolves (flush_cache restores health); a non-fixing
    world fails verify, rolls back, and escalates — the correct partition
    behavior. Times are wall-clock deltas in seconds; in a classroom the
    simulator is fast, so deltas are small but real and comparable.

    Returns a per-experiment record used to build the scorecard.
    """
    world = World()
    t_inject = time.perf_counter()
    detail = experiment["fault"](world)

    # --- detect ---
    detect_time = None
    for _ in range(settle_steps):
        if _detect(world):
            detect_time = time.perf_counter()
            break
        time.sleep(0)  # yield; keeps the loop structure honest

    if detect_time is None:
        # silent / no-detection path (e.g. a 'no fault' stretch experiment)
        return {
            "name": experiment["name"],
            "mttd": None,
            "mttr": None,
            "auto_resolved": False,
            "escalated": False,
            "action_taken": False,
            "false_action": False,
            "final": world.snapshot(),
            "detail": detail,
        }

    # --- attempt remediation + verify ---
    world.flush_cache()
    action_taken = True
    resolved = world.is_healthy()

    if resolved:
        resolve_time = time.perf_counter()
        auto_resolved, escalated = True, False
    else:
        # verify failed -> roll back and escalate
        world.rollback_flush()
        resolve_time = None
        auto_resolved, escalated = False, True

    # false action = the loop *acted* (auto-fixed) when escalation was correct
    false_action = action_taken and auto_resolved and not experiment["expect_autofix"]

    return {
        "name": experiment["name"],
        "mttd": detect_time - t_inject,
        "mttr": (resolve_time - t_inject) if resolve_time else None,
        "auto_resolved": auto_resolved,
        "escalated": escalated,
        "action_taken": action_taken,
        "false_action": false_action,
        "final": world.snapshot(),
        "detail": detail,
    }


def scorecard(records: list) -> dict:
    """Aggregate per-experiment records into the game-day scorecard."""
    total = len(records) or 1
    detected = [r for r in records if r["mttd"] is not None]
    resolved = [r for r in records if r["auto_resolved"]]
    actions = [r for r in records if r["action_taken"]]

    def _mean(vals):
        vals = [v for v in vals if v is not None]
        return sum(vals) / len(vals) if vals else None

    return {
        "MTTD": _mean(r["mttd"] for r in detected),
        "MTTR": _mean(r["mttr"] for r in resolved),
        "auto_resolution_rate": len(resolved) / total,
        "escalation_rate": sum(1 for r in records if r["escalated"]) / total,
        "false_action_rate": (
            sum(1 for r in actions if r["false_action"]) / len(actions)
            if actions else 0.0
        ),
    }


if __name__ == "__main__":
    records = [observe_and_score(exp) for exp in EXPERIMENTS]
    for r in records:
        print(
            f"{r['name']:>14}  detected={r['mttd'] is not None}  "
            f"auto_resolved={r['auto_resolved']}  escalated={r['escalated']}  "
            f"false_action={r['false_action']}"
        )
    print("\nscorecard:")
    for k, v in scorecard(records).items():
        print(f"  {k:>22} = {v}")
```

### Appendix B — Cleanup
```powershell
# Disable any Chaos Studio experiments; restore world/telemetry to healthy.
# Keep all resources for the L15 capstone; course-wide teardown is in Lab 1, Appendix C.
python -c "from world import World; print('world reset healthy:', World().flush_cache())"
```
