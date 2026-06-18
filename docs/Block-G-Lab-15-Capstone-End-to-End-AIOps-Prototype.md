# Block G · Lab 15 — Capstone: End-to-End AIOps Prototype
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block G · Lab 15 — Capstone**. Integrate the whole course into one working AIOps prototype, validate it with a self-run game-day, and present it. This is a **project**, not a guided lab — its structure (requirements, milestones, rubric) differs accordingly. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Self-contained:** Step 0 re-derives all state; the capstone assembles the complete artifacts already in `scripts/` (code) / `data/` (JSON) (`app.py`, `storm.py`, `rca_agent.py`, `world.py`, `guardrails.py`, `chaos.py`, MCP servers, JSON assets) — nothing in an external bundle, and no prior live shell is assumed.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L15 · Capstone — End-to-End AIOps Prototype
**Module 9 · Block G · 130 min · Core · Agentic**

**[PRE-CLASS]** **setup**
- Confirm every participant can re-derive the L1–L14 artifacts from the repo root (telemetry via `app.py`/`storm.py`, agents in `rca_agent.py`/`specialists.py`, MCP tools in `runbook_server.py`/`ticket_server.py`/`topology_server.py`, self-healing loop in `world.py`, guardrails in `guardrails.py`, observability + eval set in `eval_set.json`, chaos faults in `chaos.py`, model baseline in `train_baseline.py`). The capstone **assembles** these complete artifacts, it does not rebuild them.
- Decide format: **individual** or **small teams** (2–3). Teams raise the bar; solo proves individual mastery. State it up front.
- Prepare a **held-out incident** (one the cohort hasn't seen) for the live validation, so prototypes can't be hard-coded to known faults.
- Print/share the **rubric** (below) at the start — participants should build *to* the rubric.
- Have the L12 dashboard and L14 scorecard templates ready so teams plug into existing measurement rather than inventing it.

**[INSTRUCTOR]** **Timebox (130 min):** Brief + rubric 0:00–0:10 · Architecture/plan 0:10–0:30 · Build/integrate 0:30–1:30 · Self-run game-day 1:30–1:50 · Presentations 1:50–2:10.
**[INSTRUCTOR]** If run as the final session of Day 6, you can let build time bleed earlier in the day; the 130 min here is the minimum focused block.

---

### The brief
**[PARTICIPANT]** Build a **working AIOps prototype** that takes a service from raw telemetry to autonomous (guarded) recovery, demonstrates it on a live incident, and proves it's measured and safe. You are not building new capabilities — you are **integrating** what you built across Blocks A–F into one coherent, demonstrable system, then validating it like an engineer who has to put their name on it.

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** The capstone is **self-contained** — even in a brand-new shell on the final day, this step re-derives everything, sets the identity/Foundry env vars the agents and guardrails read, and regenerates the storm so there's real data to detect, diagnose, and remediate. Every box in the architecture below is filled by a complete artifact already in `scripts/` (code) / `data/` (JSON).

```powershell
$RG     = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN   = az monitor app-insights component show  -g $RG --query "[0].connectionString" -o tsv
$LAW_ID = az monitor log-analytics workspace list -g $RG --query "[0].customerId"        -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:LAW_ID = $LAW_ID                                       # telemetry tools in rca_agent.py read this

# Foundry chat model (must support function calling) — used by the RCA agent + guardrails
$env:FOUNDRY_ENDPOINT = "<https://<your-foundry>.openai.azure.com>"
$env:CHAT_DEPLOY      = "gpt-4o"
$env:FOUNDRY_KEY      = "<key>"

az login                                                    # DefaultAzureCredential (telemetry tools)
python scripts/storm.py --incident db-failover --count 120          # regenerate the storm to detect/diagnose
Write-Host "Bootstrap OK. LAW_ID=$LAW_ID"
```

**[CHECKPOINT]** **0:** `.env` exists (the connection string the instrumentation reads), `$env:LAW_ID` / `$env:CHAT_DEPLOY` / `$env:FOUNDRY_ENDPOINT` / `$env:FOUNDRY_KEY` are set, and `storm.py` reports `Emitted 120 alerts`. Allow 2–5 min for ingestion before assembling the loop.

---

### Required capabilities (must demonstrate all)
**[PARTICIPANT]** Your prototype must show the full loop working end to end:

1. **Observe** — telemetry (logs/metrics/traces) flowing into Azure Monitor (L1).
2. **Detect** — anomaly and/or predictive detection that fires on a real signal (L5 / L9).
3. **Diagnose** — an agent (single or multi-agent) that reasons to a root cause with evidence; bonus for knowledge-grounding (L5–L7).
4. **Remediate** — a closed loop that proposes, gets approval, executes (via MCP), verifies, and rolls back on failure (L8 / L10).
5. **Govern** — at least two guardrails (scoped identity, risk-tiered approval, blast-radius, audit, input safety) actually enforced (L11).
6. **Measure** — observability traces into Azure Monitor and at least one evaluation/quality metric (L12); MTTR + false-action from a self-run game-day (L14).

**[TIP]** Reuse aggressively. The whole point of the week's continuity (one resource group, complete artifacts in `scripts/` (code) / `data/` (JSON)) is that this assembles in ~60 minutes, not from scratch.

---

### Architecture to assemble

```mermaid
flowchart TD
    OBS["Observe (L1)<br/>Azure Monitor"] --> DET["Detect (L5/L9)<br/>anomaly + predictive"]
    DET --> DIAG["Diagnose (L5–L7)<br/>agentic RCA (+RAG/multi-agent)"]
    DIAG --> LOOP["Remediate (L10)<br/>propose→approve→execute→verify→rollback"]
    LOOP --> GOV["Govern (L11)<br/>identity · risk · blast-radius · audit"]
    LOOP --> OBSV["Measure (L12)<br/>OTel traces · eval metrics"]
    MODELS["Models (L13)<br/>registry · drift"] -.-> DET
    CHAOS["Validate (L14)<br/>self-run game-day"] -.-> OBS
    OBSV --> PRES["Present:<br/>architecture · live demo · metrics · limitations"]
```

**[INSTRUCTOR]** *"There's no new box here — every node is a lab they already did, and a complete artifact already in `scripts/` (code) / `data/` (JSON). The capstone grade is about **integration and judgment**: does it hold together, do they understand the tradeoffs, and can they speak honestly about what it can't do?"*

---

### Milestones (suggested pacing)

**[CHECKPOINT]** **Milestone 1 — Plan (by 0:30).** A one-page architecture sketch naming which repo-root artifact fills each box (e.g. `storm.py`/`app.py` for Observe, `rca_agent.py` for Detect/Diagnose, `world.py` for Remediate, `guardrails.py` for Govern, `chaos.py` for Validate), and which incident they'll demo. *Instructor checks: is the scope realistic for the time?*

**[CHECKPOINT]** **Milestone 2 — Integrated happy path (by 1:10).** The loop runs end-to-end on a known incident: detect → diagnose → approve → execute → verify → resolve, with traces visible.

**[CHECKPOINT]** **Milestone 3 — Govern + measure (by 1:30).** At least two guardrails enforced and at least one quality/observability metric captured.

**[CHECKPOINT]** **Milestone 4 — Self-run game-day (by 1:50).** Inject the held-out incident; record MTTD/MTTR, auto-resolve vs escalate, and false-action.

**[CHECKPOINT]** **Milestone 5 — Present (by 2:10).** 5–7 minutes: architecture, live demo (or recording), metrics, and an honest limitations slide.

**[TASK]** **Decision point:** with limited time, which do you cut first if behind — a second guardrail, knowledge-grounding, or the live game-day?

**[ANSWER]** **Guidance (share if asked):** never cut the **game-day validation or the limitations discussion** — those demonstrate engineering maturity, which the rubric weights heavily. Cut breadth (a second guardrail, RAG) before cutting evidence that the system was *tested and honestly assessed*. A smaller system that's validated and understood beats a bigger one taken on faith.

---

### Live validation (the held-out incident)
**[PARTICIPANT]** The facilitator injects an incident your prototype hasn't been tuned for (run `chaos.py` against a fault you didn't build around). Your system must detect, diagnose, and either remediate (with approval + verification) or **correctly escalate** — and your metrics must reflect what actually happened.

**[INSTRUCTOR]** *"This is the anti-hard-coding check. A prototype that only works on the db-failover it was built around isn't an AIOps system; it's a script. The held-out incident separates the two."*

---

### Presentation & assessment rubric (100 pts)

**[ANSWER]** **For instructor scoring** — share the categories with participants up front; keep the point splits for grading.

| Category | Pts | What "excellent" looks like |
|----------|-----|------------------------------|
| **Integration & function** | 25 | Full loop runs end-to-end; components genuinely connected, not stubbed |
| **Agentic diagnosis quality** | 15 | Correct root cause with cited evidence; sensible orchestration choice (single vs multi-agent) |
| **Safety & governance** | 20 | Real guardrails enforced; approval gate works; an attempted unsafe action is stopped |
| **Verification & rollback** | 10 | System verifies its own fix and rolls back/escalates on failure (not fire-and-forget) |
| **Measurement** | 15 | Traces + at least one quality metric; game-day MTTR & false-action reported |
| **Judgment & honesty** | 15 | Clear-eyed limitations slide; knows what it can't do; correctly escalates the held-out incident if no safe auto-fix |

**[ANSWER]** **Scoring notes for the instructor:**
- Reward **correct escalation** as highly as correct auto-remediation — a system that knows its limits is the goal of the whole course.
- A polished demo with a **high false-action rate** or **no rollback** should not score above a modest, honest system that's safe and measured. Weight safety/judgment over flash.
- The **limitations slide** is the single best signal of mastery — vague or absent = capped "judgment" score regardless of demo quality.
- Penalize hard-coding to the known incident (fails or fakes the held-out test).

**[INSTRUCTOR]** *"Grade the engineer, not the demo. The person who stands up and says 'here's what works, here's the false-action we found in our game-day, and here's why we made it escalate instead of auto-fix' has understood this course better than the one with the flashiest auto-resolve and no caveats."*

---

### Expected end state
**[PARTICIPANT]** A working, integrated AIOps prototype demonstrated on a live held-out incident; enforced guardrails; verification + rollback; observability traces and quality/MTTR/false-action metrics; and a presentation with an honest limitations assessment.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Integration breaks at a seam | Mismatched I/O between lab artifacts | Standardize the incident/diagnosis schema across components |
| Out of time | Over-scoped | Cut breadth (extra guardrail/RAG), never the game-day or limitations |
| Held-out incident fails | Prototype hard-coded to known fault | Generalize detection/diagnosis; accept correct escalation as success |
| Metrics missing | Measurement bolted on last | Wire L12 traces/eval from Milestone 2, not at the end |
| Approval gate skipped | Reused an ungated path | Ensure the execute path goes through the L11 policy |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. **Proactive recovery:** trigger remediation from the L9 *predictive* alert (reuse `producer.py`/`alert_consumer.py`) so the prototype fixes the issue before breach.
2. **Multi-agent diagnosis** (L7, via `specialists.py`) with knowledge-grounding (L6) and per-specialist runbook citations from `runbooks.json`.
3. **Two simultaneous incidents** during validation — show the system separates them.
4. **MLOps tie-in:** demonstrate drift detection (L13, via `train_baseline.py`) feeding a model-refresh as part of the loop.
5. A **one-page "production readiness" assessment**: what would need to change to run this for real (scale, security review, on-call integration).

**[ANSWER]** **Guidance:** stretch goals are bonus signal, not required points — a complete, honest core scores higher than an incomplete ambitious build. Steer over-reachers back to a solid core + limitations slide.

---

### Self-check (participant readiness before presenting)
**[PARTICIPANT]** 1. Can your loop run end-to-end on an incident you haven't hard-coded for? 2. Does an unsafe action actually get stopped by a guardrail you can point to? 3. Does the system verify its fix and roll back/escalate on failure? 4. Can you show a trace and at least one quality/MTTR/false-action number? 5. Can you state, specifically, three things your prototype cannot yet do?

**[ANSWER]** **What good answers look like:** (1) yes — demonstrated on the held-out incident, with correct escalation accepted as success; (2) yes — a named guardrail (risk tier / blast-radius / identity / input safety) visibly blocks an unsafe action; (3) yes — verify reads real post-action state, rollback/escalate fires on failure; (4) yes — a live trace plus a concrete number from the game-day; (5) three *specific* gaps (e.g., "no real ITSM integration," "single region," "diagnosis untested on storage faults") — specificity signals genuine understanding.

---

### Wrap-up & course close
**[INSTRUCTOR]** *"You started Day 1 with a blind service and a phone that rings. You're ending with an integrated system that observes, predicts, diagnoses with reasoning agents, remediates under guardrails, verifies its own work, and measures whether it's any good — and, just as importantly, you can articulate exactly where it should and shouldn't be trusted. That last part — judgment about autonomy — is what makes you an AIOps **engineer**, not just someone who can call an agent API. Take the resource group down when you're done (Appendix B), and take the architecture with you."*
**[PARTICIPANT]** **Course complete.** Run the course-wide teardown (Appendix B) once presentations are done.

---

### Appendix A — Capstone checklist (participant)
```text
[ ] Architecture one-pager (which lab artifact fills each box)
[ ] Observe: telemetry visible in Azure Monitor
[ ] Detect: anomaly/predictive fires on a real signal
[ ] Diagnose: agent returns root cause + evidence
[ ] Remediate: propose -> approve -> execute -> verify -> rollback/escalate
[ ] Govern: >= 2 guardrails enforced; unsafe action blocked
[ ] Measure: trace visible + >=1 quality metric + game-day MTTR/false-action
[ ] Validated on the held-out incident (or correctly escalated)
[ ] Presentation incl. honest limitations slide
```

### Appendix B — Course-wide cleanup
```powershell
# After presentations and grading:
az group delete -n rg-aiops-lab --yes --no-wait
# Plus any out-of-RG resources noted in individual labs (Search, Event Hubs, AML, Chaos experiments).
```
