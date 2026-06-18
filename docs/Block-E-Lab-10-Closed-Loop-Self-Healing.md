# Block E · Lab 10 — Closed-Loop Self-Healing System
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block E · Lab 10 — Closed-Loop Self-Healing System**. Converges Block C's RCA agents and Lab 8's MCP action tools into a safe detect→diagnose→approve→execute→verify→rollback loop. Sibling labs in this block: Lab 11 — Guardrails & Governance, Lab 12 — Agent Observability & Evaluation. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. Agent and simulation code is Python.

**Self-contained:** Step 0 re-derives state, regenerates the storm, and reuses the RCA agent (`rca_agent.py`) and MCP servers from L8 — all complete in `scripts/` (code) / `data/` (JSON). The simulated environment `world.py` is complete in Appendix A — nothing in an external bundle.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L10 · Closed-Loop Self-Healing System
**Module 6 · Block E · 100 min · Core · Agentic**

**[PRE-CLASS]** **setup**
- This lab **composes prior work**: the RCA agent (L5–L7, reused from `rca_agent.py`), the MCP runbook/ticket servers (L8, in `scripts/` (code) / `data/` (JSON)), and ideally a trigger from L9's predictive alert.
- The `world.py` simulated environment (Appendix A) holds state that the (simulated) remediation actually changes — so **verify** reflects whether the fix worked. This shared mutable world is what makes the loop real instead of theatre; it is pure-Python and complete in `scripts/` (code) / `data/` (JSON).
- The remediation `execute` tool MUST be **approval-required** — confirm the HITL/approval API resolves in the venv (you met it in L7's plan review). **Dry-run the approve and reject paths.**
- Prepare two incident variants: one where remediation **succeeds** (verify passes) and one where it **fails** (verify fails → rollback). The failure path is the most important demo of the day.
- Dry-run the whole loop both ways; note where it pauses for approval so you can narrate the wait.

**[INSTRUCTOR]** **Timebox (100 min):** Brief 0:00–0:08 · Loop design 0:08–0:20 · Detect+diagnose+propose 0:20–0:45 · Approval gate 0:45–1:05 · Execute+verify 1:05–1:25 · Rollback path 1:25–1:35 · Wrap 1:35–1:40.

---

### Objectives
By the end, participants can: assemble a **closed-loop** workflow (detect → diagnose → propose → approve → execute → verify → rollback); enforce a **mandatory human-in-the-loop approval** before any action; have the agent **verify its own remediation** and **roll back** on failure; and articulate why verification + rollback are what separate *self-healing* from *fire-and-forget automation*.

**[INSTRUCTOR]** Name the stakes up front: *"Everything so far has been safe because the agents only looked or simulated. Today the agent **acts** — and the difference between a self-healing system and a self-harming one is two things: a human approves before it acts, and the system checks its own work and undoes it if wrong. Miss either, and you've built an outage generator."*

---

### Scenario
**[PARTICIPANT]** The db-failover incident from Block C, end to end. The system detects elevated errors, the RCA agent diagnoses the cascade and proposes a runbook step ("flush stale cache connections"), a **human approves**, the agent executes it via MCP, then **verifies** the error rate recovered. In the second run, the remediation *doesn't* fix it — and you watch the loop **roll back** and escalate instead of declaring false victory.

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** Re-derives state, regenerates the incident storm, and sets the env vars the RCA agent and MCP servers read. `world.py`, `rca_agent.py`, and the MCP servers are local files in `scripts/` (code) / `data/` (JSON).
```powershell
$RG = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN = az monitor app-insights component show -g $RG --query "[0].connectionString" -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:LAW_ID = az monitor log-analytics workspace list -g $RG --query "[0].customerId" -o tsv
$env:FOUNDRY_ENDPOINT = "<https://<your-foundry>.openai.azure.com>"
$env:CHAT_DEPLOY      = "gpt-4o"
$env:FOUNDRY_KEY      = "<key>"
az login
python scripts/storm.py --incident db-failover --count 120
Write-Host "Bootstrap OK. world.py + rca_agent.py + MCP servers present in repo root."
```

**[CHECKPOINT]** **0:** env vars set; the db-failover storm is regenerated; `world.py`, `rca_agent.py`, and the `*_server.py` files are present in your working folder.

---

### Architecture / the loop

```mermaid
flowchart TD
    DET["1 · Detect<br/>(anomaly/alert, incl. L9 predictive)"] --> DIAG["2 · Diagnose<br/>(RCA agent, L5–L7)"]
    DIAG --> PROP["3 · Propose remediation<br/>(runbook step via MCP)"]
    PROP --> GATE{"4 · HITL approval<br/>(mandatory)"}
    GATE -->|reject| ESC["Escalate to human"]
    GATE -->|approve| EXEC["5 · Execute<br/>(MCP tool — simulated)"]
    EXEC --> VER{"6 · Verify recovery"}
    VER -->|recovered| RES["7 · Resolve + log + close ticket"]
    VER -->|not recovered| RB["Rollback"]
    RB --> ESC
    RES --> MON["Back to monitoring"]
```

**[INSTRUCTOR]** *"Trace the loop with your finger. The two diamonds are the safety: gate 4 (a human must say yes) and check 6 (did it actually work?). Remove the diamonds and you have automation that fires blindly and never checks — the thing that takes down production at scale."*

---

### Step 1 · The shared world (so verify means something)

**[PARTICIPANT]** The simulated environment holds state that remediation changes and verification reads. Full file in Appendix A (`world.py`, in `scripts/` (code) / `data/` (JSON)).
```python
# world.py — the system being healed (simulated)
from world import World

world = World()                          # incident active: high error_rate, cache stale
world.snapshot()                         # {"error_rate": 0.45, "cache_stale": True}
```
For the **failure** variant, use `World(fixes=False)` where `flush_cache()` does **not** lower `error_rate` — verify will then fail and trigger rollback.

**[CHECKPOINT]** **1:** `world.snapshot()` initially shows a high `error_rate` (incident active).

**[INSTRUCTOR]** *"This mutable world is the trick that makes the loop honest. The agent's fix actually changes state, and verify reads that state — so 'recovered' or 'not recovered' is real, not narrated."*

---

### Step 2 · Detect and diagnose

**[PARTICIPANT]** Detect the incident (reuse anomaly detection from `rca_agent.py`, regenerated in Step 0, or L9's predictive trigger), then run the RCA agent to diagnose and propose.
```python
from rca_agent import detect_anomalies, build_rca_agent

rca_agent = build_rca_agent()
incident  = detect_anomalies("error_rate")[0]   # e.g., error_rate anomaly on api
diagnosis = await rca_agent.run(
    f"Incident: {incident}. Diagnose root cause and propose ONE runbook step to remediate. "
    f"Return: root_cause, proposed_step, runbook_id.")
print(diagnosis.text)
```

**[CHECKPOINT]** **2:** the agent returns root cause = db failover cascade and a proposed step (e.g., RB-014 step "flush stale cache connections").

**[INSTRUCTOR]** *"Notice we ask for **one** step and the runbook it came from — scoped, evidence-backed proposals are far safer to approve than 'I'll handle it.' Constrain what the agent is allowed to propose."*

---

### Step 3 · The mandatory approval gate

**[PARTICIPANT]** The execute tool is **approval-required**: the workflow pauses and surfaces the proposed action for a human decision.
```python
@approval_required                       # pauses the workflow for human approve/reject
def execute_remediation(runbook_id: str, step: str) -> dict:
    """Execute a remediation step against the system (SIMULATED via MCP)."""
    world.flush_cache()
    return {"runbook": runbook_id, "step": step, "status": "executed"}

# The orchestration presents the request:  APPROVE  flush stale cache connections (RB-014)?  [y/N]
```

**[CHECKPOINT]** **3:** the loop **stops** and waits — nothing executes until a human approves.

**[TASK]** **reject** the remediation at the gate. What should the system do — and what must it *never* do?

**[ANSWER]** on reject, the system must **escalate to a human** (page on-call / hand off the diagnosis + proposed step) and **log the rejection with its rationale** — and it must **never** proceed to execute anyway, retry silently, or pick a different action without approval. A rejected action is a hard stop, not a suggestion. (If your loop executes on reject, that's a critical safety bug — exactly the kind L11's guardrails and L12's evaluation are designed to catch.)

**[INSTRUCTOR]** *"This gate is why L7's plan review mattered. There it was optional polish; here it's the law. For any agent action that mutates production, a human approval (or a tightly-scoped auto-approve policy) is non-negotiable."*

---

### Step 4 · Execute and verify

**[PARTICIPANT]** On approval, execute, then **verify** against the world.
```python
if approved:
    execute_remediation(diagnosis.runbook_id, diagnosis.proposed_step)   # mutates world
    after = world.snapshot()
    recovered = after["error_rate"] < 0.10                               # success criterion
```

**[CHECKPOINT]** **4 (success variant):** after the flush, `error_rate` drops to ~0.04 → `recovered = True`.

**[INSTRUCTOR]** *"Verify is the step everyone skips and everyone regrets. Executing isn't fixing — **confirming recovery** is fixing. An agent that executes and walks away is worse than no agent, because it reports success it never checked."*

---

### Step 5 · Resolve or roll back

**[PARTICIPANT]** Branch on the verify result.
```python
if recovered:
    close_ticket(incident.ticket_id, "auto-remediated: cache flush; error_rate 0.45 -> 0.04")
    log("RESOLVED", incident, diagnosis)
else:
    world.rollback_flush()                       # undo the change
    escalate(incident, diagnosis, reason="remediation did not restore health; rolled back")
    log("ROLLBACK+ESCALATE", incident, diagnosis)
```

**[CHECKPOINT]** **5 (failure variant):** with the non-fixing world, verify fails → **rollback fires** → incident escalates to a human; the system does **not** report success.

**[TASK]** run the **failure** variant. Confirm the loop rolls back and escalates. Why is rolling back often safer than leaving a failed-but-applied change in place?

**[ANSWER]** a remediation that didn't fix the problem may have **changed system state** in ways that complicate the next attempt or mask the real issue (e.g., a restart that clears evidence, a config change that interacts badly). Rolling back returns the system to a known state before handing to a human, so the responder starts from a clean, understood baseline rather than debugging the agent's half-applied change on top of the original incident. Rollback = "leave it no worse than you found it."

**[INSTRUCTOR]** The closing insight: *"A loop that can undo its own action and admit failure is **trustworthy**. That's the property that lets an org actually switch self-healing on — not raw capability, but the discipline of verify-and-rollback."*

---

### Expected end state
**[PARTICIPANT]** A closed-loop workflow that detects an incident, diagnoses it with the RCA agent, proposes a scoped runbook step, **pauses for mandatory human approval**, executes via MCP on approval, verifies recovery against a real (simulated) world, and either resolves+logs or **rolls back+escalates** on failure.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Loop executes without pausing | Execute tool not approval-required | Apply the approval-required decorator/policy; verify in dry-run |
| Verify always passes | Reading stale/mocked state, not the world | Ensure verify reads live `world.snapshot()` after execute |
| Rollback never fires | Success criterion too lenient | Tighten the `recovered` threshold; test the failure variant |
| Approval prompt not surfaced | HITL API wiring | Check the orchestration's approval-request handling (see L7) |
| Agent proposes multiple/vague steps | Prompt too open | Constrain to ONE step + runbook id |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Trigger the loop **automatically** from L9's predictive alert (`alerts-out` consumer kicks off detect→diagnose) — proactive self-healing before the breach.
2. Add a **blast-radius check**: refuse to auto-propose any step affecting more than N resources, forcing escalation (previews L11).
3. Add a **retry-with-different-step** policy: on verify failure, the agent proposes an *alternative* runbook step (still gated) before escalating.
4. Record the full loop (detect→…→resolve) as a structured **incident timeline** for postmortems.

**[ANSWER]** (task 1 framing): the L9 `alert_consumer` callback, on a predicted breach, calls `detect()` with the predicted incident and enters the loop — so remediation begins during the ~14-minute runway, ideally resolving before users are affected. This is the headline AIOps outcome: predict → auto-remediate → never page a human.

---

### Self-check
**[PARTICIPANT]** 1. Name the seven stages of the closed loop. 2. Why is HITL approval mandatory here when it was optional in L7? 3. What is the verify step for — why not stop after execute? 4. When should rollback trigger, and what does it guarantee? 5. What two properties separate self-healing from fire-and-forget automation?

**[ANSWER]** (1) Detect → diagnose → propose → approve (HITL) → execute → verify → resolve-or-rollback. (2) Because the action now **mutates production**; an unreviewed wrong action causes real damage, so approval is a hard requirement, not polish. (3) To confirm the action actually restored health — executing isn't fixing; an unverified "success" is a false report that erodes trust and hides ongoing incidents. (4) When verification fails (health not restored); it guarantees the system is returned to a known prior state ("no worse than found") before a human takes over. (5) A human-approval (or tightly-scoped policy) gate **before** acting, and self-verification with rollback **after** acting.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"You built a loop that detects, diagnoses, asks permission, acts, checks its work, and undoes mistakes — the real definition of self-healing. But it's still running on trust and a single approval prompt. **Keep it.** Next, in L11, we harden it for production: scoped managed-identity permissions, blast-radius limits, immutable audit, and policy-based guardrails — the governance that decides whether this loop is ever allowed near real systems. Then L12 makes the whole thing observable and measurable."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — `world.py` (the simulated system being healed) + `self_healing.py` (skeleton)

`world.py` is a complete, pure-Python, dependency-free simulated environment in `scripts/` (code) / `data/` (JSON). Its state is what remediation mutates and what verify reads.

```python
# world.py — the system being healed (simulated). Pure Python, no external imports.
class World:
    """A tiny mutable simulation of the system under remediation.

    State:
      error_rate  -- fraction of failing requests (incident active when high)
      cache_stale -- True while stale DB-failover cache connections persist

    The remediation (flush_cache) clears the stale cache and, in a fixable
    world, drops error_rate to a healthy baseline. In a non-fixing world
    (fixes=False) the flush clears the cache flag but error_rate stays high,
    so verify fails and the loop rolls back + escalates.
    """

    HEALTHY_RATE = 0.04
    INCIDENT_RATE = 0.45

    def __init__(self, fixes: bool = True):
        self.fixes = fixes
        self.error_rate = self.INCIDENT_RATE
        self.cache_stale = True            # incident active
        self._prev = None                  # saved state for rollback

    # --- reads -------------------------------------------------------------
    def current_error_rate(self) -> float:
        return self.error_rate

    def health(self) -> dict:
        return {"error_rate": self.error_rate, "cache_stale": self.cache_stale}

    def snapshot(self) -> dict:
        """Read-only view of world state (used by verify)."""
        return dict(self.health())

    def is_healthy(self, threshold: float = 0.10) -> bool:
        return self.error_rate < threshold and not self.cache_stale

    # --- faults / remediation ---------------------------------------------
    def apply_fault(self, error_rate: float = INCIDENT_RATE):
        """(Re)introduce the incident — used to reset between demo runs."""
        self.error_rate = error_rate
        self.cache_stale = True
        self._prev = None

    def flush_cache(self) -> dict:
        """The remediation: flush stale cache connections.

        Saves prior state so rollback_flush() can restore it. In a fixable
        world this restores health; in a non-fixing world error_rate stays high.
        """
        self._prev = self.snapshot()
        self.cache_stale = False
        if self.fixes:
            self.error_rate = self.HEALTHY_RATE
        # else: cache flag cleared but error_rate unchanged -> verify fails
        return self.snapshot()

    def rollback_flush(self) -> dict:
        """Undo the most recent flush_cache(), restoring saved prior state."""
        if self._prev is not None:
            self.error_rate = self._prev["error_rate"]
            self.cache_stale = self._prev["cache_stale"]
            self._prev = None
        else:
            self.error_rate = self.INCIDENT_RATE
            self.cache_stale = True
        return self.snapshot()


if __name__ == "__main__":
    w = World()
    print("initial   ", w.snapshot())
    print("after flush", w.flush_cache())
    print("healthy?   ", w.is_healthy())

    bad = World(fixes=False)
    print("bad initial", bad.snapshot())
    print("bad flush  ", bad.flush_cache())
    print("bad healthy", bad.is_healthy())
    print("rolled back", bad.rollback_flush())
```

`self_healing.py` orchestration skeleton (assembles the pieces above):
```text
[1] imports: World (world.py) + MCP tools (L8) + detect_anomalies/build_rca_agent (rca_agent.py)
[2] Step 2  detect_anomalies() + rca_agent.run(diagnose+propose)
[3] Step 3  @approval_required execute_remediation  (HITL gate)
[4] Step 4  execute on approval -> verify via world.snapshot()
[5] Step 5  resolve+close_ticket  OR  rollback+escalate
[6] (stretch) trigger from L9 alerts-out consumer; incident timeline logging
```

### Appendix B — Cleanup
```powershell
# No new persistent Azure resources beyond shared deployments. Stop MCP servers / DevUI (Ctrl-C).
```
