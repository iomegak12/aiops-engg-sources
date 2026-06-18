# Block C · Lab 7 — Multi-Agent RCA Orchestration
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block C · Lab 7 — Multi-Agent RCA Orchestration**. Scales the Lab 5/6 single agent into a specialist team. Sibling labs in this block: Lab 5 — Single-Agent RCA, Lab 6 — Knowledge-Grounded RCA, Lab 8 — MCP Tool Integration. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. Agent code is Python.

**Self-contained:** Step 0 re-derives state and regenerates the storm. The base telemetry tools are imported from `rca_agent.py`; the specialist simulation tools and the multi-domain incident (`incident_complex.json`) are reproduced complete in Appendix A/B — nothing comes from an external bundle or a prior live session.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L7 · Multi-Agent RCA Orchestration
**Module 4 (advanced) · Block C · 100 min · Advanced · Agentic**

**[PRE-CLASS]** **setup**
- Reuse the Foundry **chat deployment** from L5/L6 and the **knowledge index** from L6 (the database specialist reuses `search_knowledge`).
- Confirm `agent-framework` includes the workflow/orchestration packages; verify imports for handoff and Magentic resolve in the lab venv (`from agent_framework import ...`). These are stable in the 1.0 line but **dry-run the imports** — orchestration APIs are the most likely to drift.
- The specialist tools and `incident_complex.json` are in Appendix A/B — complete and runnable as simulations.
- This lab is **token-heavier** (multiple agents per incident). Pre-check budget/quota; consider a smaller/faster model for the specialists and a stronger one for the manager.
- Dry-run both orchestrations; note that Magentic runs longer and costs more than handoff.

**[INSTRUCTOR]** **Timebox (100 min):** Brief 0:00–0:08 · Specialist agents 0:08–0:30 · Handoff orchestration 0:30–0:55 · Magentic orchestration 0:55–1:20 · Compare + HITL 1:20–1:35 · Wrap 1:35–1:40.

---

### Objectives
By the end, participants can: build **specialist agents** (triage, infra, database, network) each with focused tools; coordinate them with the **handoff** pattern (explicit control transfer) and the **Magentic** pattern (a manager that dynamically plans across the team); compare deterministic vs. dynamic orchestration; and insert a **human-in-the-loop** plan-review gate.

**[INSTRUCTOR]** Motivate the jump from one agent to many: *"A single RCA agent is a generalist — fine for a clean db failover. But a real Sev-1 spans network, storage, database, and app at once. You don't want one model juggling all four domains in its head; you want four specialists who hand off to each other — exactly how a real incident bridge works."*

---

### Scenario
**[PARTICIPANT]** An incident that *looks* like a database problem (timeouts everywhere) is actually a **network partition** isolating the DB subnet. A single agent that only checks DB errors would wrongly blame the database. A **team** — triage routes it, the database specialist finds healthy DB but unreachable, hands off to the network specialist who finds the partition — gets it right. You'll build that team twice: once with explicit handoff, once with a Magentic manager. The incident facts live in `incident_complex.json`.

---

### Architecture / flow

```mermaid
flowchart TD
    INC["Complex incident<br/>(looks like DB, is network)"] --> TRIAGE["Triage agent<br/>classify + route"]
    TRIAGE -->|handoff| DB["Database specialist<br/>+ search_knowledge"]
    TRIAGE -->|handoff| INFRA["Infra specialist"]
    DB -->|"DB healthy but unreachable → handoff"| NET["Network specialist"]
    INFRA -->|handoff| NET
    NET --> RC["Root cause:<br/>network partition"]

    subgraph MAG["Alternative: Magentic orchestration"]
        MGR["Magentic manager<br/>plans · selects · adapts"]
        MGR <--> DB
        MGR <--> INFRA
        MGR <--> NET
        MGR --> PLAN["Plan review (optional HITL)"]
    end
```

**[INSTRUCTOR]** *"Two coordination styles. **Handoff**: control passes explicitly, each agent owns the task in turn — deterministic, traceable. **Magentic**: a manager holds a task ledger, picks who acts next based on evolving context, and replans if progress stalls — flexible, powerful, but less predictable. Same specialists, different brains coordinating them."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** Re-derives state, regenerates the storm, and sets the Foundry env vars.
```powershell
$RG     = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN   = az monitor app-insights component show  -g $RG --query "[0].connectionString" -o tsv
$LAW_ID = az monitor log-analytics workspace list -g $RG --query "[0].customerId"        -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:LAW_ID = $LAW_ID
$env:FOUNDRY_ENDPOINT = "<https://<your-foundry>.openai.azure.com>"
$env:CHAT_DEPLOY      = "gpt-4o"
$env:FOUNDRY_KEY      = "<key>"
az login
python scripts/storm.py --incident db-failover --count 120
Write-Host "Bootstrap OK. LAW_ID=$LAW_ID"
```

**[CHECKPOINT]** **0:** env vars set, `.env` written, storm emitted. Confirm `incident_complex.json` is present (Appendix B).

---

### Step 1 · Build the specialist agents

**[PARTICIPANT]** Each specialist is a focused agent with a narrow toolset and a sharp persona. The base telemetry tools come from `rca_agent.py`; the specialist simulation tools (`check_db_health`, `check_connectivity`, `get_nsg_rules`, `get_resource_metrics`) are in Appendix A.
```python
import os
from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient
from rca_agent import detect_anomalies, get_topology, get_recent_errors, get_recent_changes
from specialists import check_db_health, check_connectivity, get_nsg_rules, get_resource_metrics
# search_knowledge from Lab 6 (import from your rca_agent_rag module)

def make(name, instructions, tools):
    return ChatAgent(chat_client=AzureOpenAIChatClient(
        endpoint=os.environ["FOUNDRY_ENDPOINT"], deployment_name=os.environ["CHAT_DEPLOY"],
        api_key=os.environ["FOUNDRY_KEY"]),
        name=name, instructions=instructions, tools=tools)

triage = make("triage",
    "Classify the incident and decide which specialist should investigate first. "
    "Do not diagnose yourself; route.", [detect_anomalies, get_topology])

database = make("database",
    "You are a database specialist. Check DB health, connections, and reachability. "
    "If the DB is healthy but unreachable from dependents, suspect NETWORK and say so.",
    [get_recent_errors, get_recent_changes, search_knowledge, check_db_health])

network = make("network",
    "You are a network specialist. Check connectivity, routes, NSG rules, and subnet "
    "reachability between services.", [check_connectivity, get_nsg_rules])

infra = make("infra",
    "You are an infrastructure specialist. Check compute, memory, disk, and node health.",
    [get_resource_metrics, get_recent_changes])
```

**[CHECKPOINT]** **1:** all four agents build; each lists only its own tools.

**[INSTRUCTOR]** *"Note the database specialist's instruction: 'if healthy but unreachable, suspect network and say so.' That single clause is what enables a correct handoff later — specialists must know the **edge** of their domain."*

---

### Step 2 · Handoff orchestration

**[PARTICIPANT]** Wire the specialists into a handoff workflow with triage as the entry point.
```python
from agent_framework import HandoffBuilder        # API name may vary; see dry-run note

handoff_flow = (HandoffBuilder(participants=[triage, database, infra, network])
                .set_coordinator(triage)
                .add_handoff(triage,   [database, infra, network])
                .add_handoff(database, [network])
                .add_handoff(infra,    [network])
                .build())

result = await handoff_flow.run("Investigate: api/cache/queue all timing out against the database.")
print(result.text)
```

**[CHECKPOINT]** **2:** trace shows triage → database (finds DB healthy but unreachable) → **handoff to network** → network finds the partition → root cause = **network partition**, not DB.

**[INSTRUCTOR]** The payoff: *"Watch the handoff fire. The database specialist didn't force a wrong answer — it recognized the edge of its competence and passed the ball. That humility, encoded in instructions, is why the team beats the soloist."*

**[TASK]** run the **single** L5 agent (`from rca_agent import build_rca_agent`) on this same incident. What does it conclude, and why is it wrong?

**[ANSWER]** the L5 agent, whose tools center on DB errors/topology, typically blames the **database** (it sees timeouts pointing at db and stops). It lacks the network tools and the handoff path, so it can't discover the partition. This is the core lesson: a generalist with the wrong tools confidently reaches the wrong root cause — specialization + handoff is what corrects it.

---

### Step 3 · Magentic orchestration

**[PARTICIPANT]** Now coordinate the **same** specialists with a Magentic manager that plans dynamically.
```python
from agent_framework import MagenticBuilder        # API name may vary; see dry-run note

manager_client = AzureOpenAIChatClient(endpoint=os.environ["FOUNDRY_ENDPOINT"],
                                       deployment_name=os.environ["CHAT_DEPLOY"],
                                       api_key=os.environ["FOUNDRY_KEY"])
magentic = (MagenticBuilder(participants=[database, infra, network])
            .with_manager(manager_client)
            .build())

result = await magentic.run("Investigate: api/cache/queue all timing out against the database. "
                            "Determine the true root cause across all domains.")
print(result.text)
```

**[CHECKPOINT]** **3:** the manager builds a plan, selects specialists in an order it decides, assesses progress, and converges on the network partition — possibly checking infra and DB in parallel first.

**[INSTRUCTOR]** *"The manager wasn't told 'database then network.' It planned, dispatched, read the results, and **adapted** — that's Magentic. Use it when the path to the answer isn't known in advance. The cost: more model calls and less predictability, which is why handoff is often better for well-understood flows."*

---

### Step 4 · Human-in-the-loop plan review

**[PARTICIPANT]** Insert an approval gate so a human can review/modify the manager's plan before the team executes.
```python
magentic_hitl = (MagenticBuilder(participants=[database, infra, network])
                 .with_manager(manager_client)
                 .with_plan_review(enabled=True)        # pauses for human approve/modify
                 .build())
# run surfaces a plan-review request; respond to approve or edit before execution continues
```

**[CHECKPOINT]** **4:** the run pauses and presents the manager's plan; you approve (or edit) it, and only then do the specialists execute.

**[INSTRUCTOR]** *"For RCA, plan review is optional polish. But hold this thought — in L10's **remediation**, a gate exactly like this becomes mandatory: a human approves before an agent touches production. You're meeting the safety primitive now, in a low-stakes setting."*

---

### Step 5 · Compare the two orchestrations

**[PARTICIPANT]** Run both on the complex incident and compare on three axes.

| Axis | Handoff | Magentic |
|------|---------|----------|
| Control | Explicit, agent-to-agent | Manager plans & dispatches |
| Predictability | High (traceable path) | Lower (dynamic) |
| Best for | Known flows, clear escalation | Open-ended, unknown path |
| Cost/latency | Lower | Higher |

**[CHECKPOINT]** **5:** both reach "network partition," but via visibly different coordination — participants can articulate when they'd pick each.

**[TASK]** for a routine, well-understood "disk full on one node" incident, which orchestration would you choose, and why?

**[ANSWER]** **handoff** (or even a single specialist) — the path is known (infra specialist checks disk, done), so the dynamic planning of Magentic adds cost and unpredictability for no benefit. Rule of thumb: handoff for known escalation paths, Magentic for genuinely open-ended incidents where you don't know which domain owns the problem. Matching orchestration to incident complexity is the real engineering judgment here.

---

### Expected end state
**[PARTICIPANT]** Four specialist agents; a handoff workflow that correctly escalates DB→network to find a partition; a Magentic version that reaches the same answer via dynamic planning; an optional HITL plan-review gate; and a reasoned comparison of when to use each pattern.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Handoff/Magentic import errors | Orchestration API names drifted | Check installed `agent-framework` version docs; adjust builder names |
| Team never hands off to network | DB specialist instruction missing the "edge" clause | Add "if healthy but unreachable, suspect network" |
| Magentic loops / stalls | Manager can't make progress | Ensure specialists return crisp findings; rely on stall-detection/replan |
| Runs very slow / quota errors | Many agent calls | Use a faster model for specialists; check deployment quota |
| Wrong root cause (blames DB) | Network specialist lacks tools/data | Verify `check_connectivity`/`get_nsg_rules` return the partition from `incident_complex.json` |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Add a **group-chat** orchestration variant and compare its dynamics to handoff and Magentic.
2. Give each specialist `search_knowledge` (L6) and have them cite domain-specific runbooks.
3. Add a fifth **storage** specialist and a new incident that requires a 3-hop handoff (triage→infra→storage→network).
4. Capture the **handoff path** as structured output for an incident timeline.

**[ANSWER]** (task 1 framing): group chat models a collaborative conversation among agents coordinated by a manager that picks the next speaker — more open than handoff (no fixed transfer rules) but more constrained than Magentic (no task-ledger replanning). Expect it to land between the two on predictability and cost.

---

### Self-check
**[PARTICIPANT]** 1. Why use multiple specialist agents instead of one generalist? 2. Contrast handoff vs. Magentic orchestration. 3. What single instruction enabled the correct DB→network handoff? 4. When is handoff the better choice than Magentic? 5. Where will the plan-review gate you met here become mandatory?

**[ANSWER]** (1) Domain depth, focused toolsets, and the ability to escalate across domains — a generalist with the wrong tools confidently reaches wrong conclusions on multi-domain incidents. (2) Handoff = explicit agent-to-agent control transfer along defined paths (deterministic, traceable, cheaper); Magentic = a manager dynamically plans, selects agents, and replans on stalls (flexible for open-ended problems, costlier, less predictable). (3) "If the DB is healthy but unreachable, suspect network and say so" — specialists knowing the edge of their domain. (4) For known/well-understood incident flows with clear escalation paths, where dynamic planning adds cost without benefit. (5) In L10, where a human must approve before an agent executes remediation on production.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"You scaled one agent into a coordinated team and saw orchestration choice matter — handoff for known paths, Magentic for the unknown. But notice: so far the agents only **diagnose**. They read, reason, and recommend — they can't yet *do* anything to real systems. **Keep your agents.** Next, in L8, we give them hands: MCP servers that expose runbook execution, ticketing, and topology as standardized tools — the bridge from diagnosis to action that Block E's self-healing depends on."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — `specialists.py` (complete simulation tools)
```python
# specialists.py — simulated specialist tools backed by incident_complex.json.
# These stand in for real Azure Resource Graph / NSG / connectivity probes.
import json
_INC = json.load(open("data/incident_complex.json"))
_F = _INC["facts"]

def check_db_health(service: str = "db") -> dict:
    """Return DB health and reachability for the incident under investigation."""
    return {"service": service, "health": _F["db_health"], "reachability": _F["db_reachability"]}

def check_connectivity(src: str, dst: str = "db") -> dict:
    """Check network reachability from src to dst across subnets."""
    reachable = "UNREACHABLE" not in _F["db_reachability"].upper()
    return {"from": src, "to": dst, "reachable": reachable, "detail": _F["db_reachability"]}

def get_nsg_rules(subnet: str = "db-subnet") -> list[dict]:
    """Return recent NSG rule changes affecting a subnet."""
    return [{"subnet": subnet, "change": _F["nsg_change"]}]

def get_resource_metrics(service: str) -> dict:
    """Return compute/memory/disk/node health for a service."""
    return {"service": service, "infra": _F["infra"]}
```

### Appendix B — `incident_complex.json` (in `scripts/` (code) / `data/` (JSON))
```json
{
  "symptom": "api/cache/queue timing out against db",
  "ground_truth_root": "network-partition",
  "facts": {
    "db_health": "healthy (CPU/mem normal, accepting local connections)",
    "db_reachability": "UNREACHABLE from api/cache subnet",
    "nsg_change": "deny-rule added to db-subnet 4m ago",
    "infra": "all nodes healthy"
  }
}
```

### Appendix C — Cleanup
```powershell
# No new persistent Azure resources beyond shared deployments/index. Stop DevUI with Ctrl-C.
```
