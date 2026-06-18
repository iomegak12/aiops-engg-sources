# Block C · Lab 8 — MCP-Based Tool Integration
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block C · Lab 8 — MCP-Based Tool Integration**. Equips the RCA agents to act on real ops systems via standardized MCP servers — the bridge into Block E (self-healing). Sibling labs in this block: Lab 5–7. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. Agent and MCP-server code is Python.

**Self-contained:** Step 0 re-derives state. The three MCP servers are reproduced complete in Appendix A — they are runnable as-is and simulate their backends (no real ITSM/CMDB/production touched). The agent reuses the Foundry deployment from L5.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L8 · MCP-Based Tool Integration
**Module 4 (advanced) · Block C · 85 min · Advanced · Agentic**

**[PRE-CLASS]** **setup**
- Reuse the Foundry **chat deployment** from L5–L7.
- Install the MCP bits in the lab venv: the `mcp` Python package (server SDK) and confirm `agent-framework` can attach MCP tools (`from agent_framework import MCPStreamableHTTPTool` / stdio variant — **dry-run the import**, MCP attachment APIs are newer and may drift).
- The three MCP servers (`runbook_server.py`, `ticket_server.py`, `topology_server.py`) are complete in Appendix A — each a runnable MCP server exposing a couple of tools, all **simulations** (no real production systems touched).
- Decide transport: **stdio** (simplest, local subprocess) vs **streamable HTTP** (closer to production, networked). This guide shows stdio for the core and HTTP as a stretch.
- Dry-run the agent calling an MCP tool end to end; confirm the tool list is discovered.

**[INSTRUCTOR]** **Timebox (85 min):** Brief 0:00–0:06 · Why MCP 0:06–0:16 · Build an MCP server 0:16–0:40 · Attach to agent 0:40–1:00 · Multi-server + safety 1:00–1:18 · Wrap 1:18–1:25.

---

### Objectives
By the end, participants can: explain what **MCP (Model Context Protocol)** standardizes and why it matters; build a simple **MCP server** exposing ops tools; **attach** MCP servers to a Microsoft Agent Framework agent so their tools are auto-discovered; have the agent **call real ops actions** (look up + execute a runbook, open a ticket, query topology) through MCP; and reason about why a standardized, auditable tool interface matters before any agent is allowed to act.

**[INSTRUCTOR]** Set the stakes — this is the diagnosis→action turning point: *"Until now your agents could only look. MCP is where they get hands. But hands that can restart databases need a standard, auditable interface — not a pile of bespoke functions glued to one agent. That's the problem MCP solves, and it's the prerequisite for safe self-healing."*

---

### Scenario
**[PARTICIPANT]** Your RCA agents diagnose well, but every fix still needs a human to go run the runbook, open the ticket, and update the topology record. You'll expose those three capabilities as **MCP servers** — standardized, discoverable, reusable across every agent — so an agent can look up the DB-failover runbook, execute its (simulated) remediation step, and open a ticket, all through one protocol.

---

### Architecture / flow

```mermaid
flowchart LR
    AGENT["RCA / remediation agent<br/>(Microsoft Agent Framework)"]
    subgraph MCP["MCP servers (standard interface)"]
        RB["runbook_server<br/>find_runbook · execute_step"]
        TK["ticket_server<br/>create_ticket · update_ticket"]
        TP["topology_server<br/>get_dependencies · update_topology"]
    end
    AGENT <-->|"MCP: discover + call tools"| MCP
    RB -. simulates .-> OPS["Runbook engine"]
    TK -. simulates .-> ITSM["Ticketing / ITSM"]
    TP -. simulates .-> CMDB["CMDB / topology store"]
```

**[INSTRUCTOR]** *"One protocol, many tool servers. The agent doesn't know or care how each server is implemented — it just discovers the tools and calls them. Swap the simulated ticket server for a real ServiceNow MCP server later and the agent code doesn't change. That decoupling is the whole point."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** Re-derives state and sets the Foundry env vars the agent reads. The MCP servers are local files (Appendix A) and need no Azure resources.
```powershell
$RG   = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN = az monitor app-insights component show -g $RG --query "[0].connectionString" -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:FOUNDRY_ENDPOINT = "<https://<your-foundry>.openai.azure.com>"
$env:CHAT_DEPLOY      = "gpt-4o"
$env:FOUNDRY_KEY      = "<key>"
Write-Host "Bootstrap OK. MCP servers: runbook_server.py, ticket_server.py, topology_server.py (Appendix A)."
```

**[CHECKPOINT]** **0:** env vars set; the three `*_server.py` files are present in your working folder.

---

### Step 1 · Why MCP (the 60-second frame)

**[INSTRUCTOR]** Put this up before any code:
- In L5 you hard-coded Python functions onto **one** agent. That doesn't scale — every new agent re-wires every tool, and there's no standard for discovery, auth, or audit.
- **MCP** standardizes how agents discover and call external tools and data over a defined protocol. Build a tool server once; **any** MCP-capable agent (yours, Copilot, others) can use it.
- For AIOps it means your runbook/ticketing/CMDB capabilities become reusable, swappable, and auditable — the foundation for letting agents *act*.

**[PARTICIPANT]** No action this step — orient on the "build once, use everywhere" model.

---

### Step 2 · Build an MCP server (runbook)

**[PARTICIPANT]** A minimal MCP server exposing two tools. (Simulated — `execute_step` doesn't touch production.) Full file in Appendix A.
```python
# runbook_server.py
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("runbook-server")

RUNBOOKS = {
    "RB-014": {"title": "DB Failover Runbook",
               "steps": ["verify replica health", "confirm connection-string cutover",
                         "flush stale cache connections", "watch error-rate recovery"]}
}

@mcp.tool()
def find_runbook(symptom: str) -> dict:
    """Find the most relevant runbook for an incident symptom."""
    return RUNBOOKS["RB-014"] if "db" in symptom.lower() or "failover" in symptom.lower() else {}

@mcp.tool()
def execute_step(runbook_id: str, step_index: int) -> dict:
    """Execute a single runbook step (SIMULATED — returns the outcome, touches nothing real)."""
    step = RUNBOOKS[runbook_id]["steps"][step_index]
    return {"runbook": runbook_id, "step": step, "status": "completed (simulated)"}

if __name__ == "__main__":
    mcp.run()        # stdio transport by default
```

**[CHECKPOINT]** **2:** `python scripts/runbook_server.py` starts and stays running (stdio server awaiting a client).

**[INSTRUCTOR]** *"`@mcp.tool()` plus a docstring and types — that's the entire contract. The docstring becomes the tool description the model reads; the signature becomes the schema. Same discipline as L5's functions, now exposed over a protocol."*

---

### Step 3 · Attach the MCP server to an agent

**[PARTICIPANT]** Point the agent at the MCP server; its tools are auto-discovered.
```python
import os
from agent_framework import ChatAgent, MCPStdioTool          # see dry-run note on exact name
from agent_framework.azure import AzureOpenAIChatClient

runbook_tools = MCPStdioTool(name="runbook", command="python", args=["scripts/runbook_server.py"])

agent = ChatAgent(
    chat_client=AzureOpenAIChatClient(endpoint=os.environ["FOUNDRY_ENDPOINT"],
                                      deployment_name=os.environ["CHAT_DEPLOY"],
                                      api_key=os.environ["FOUNDRY_KEY"]),
    name="remediation-agent",
    instructions=("You are an incident remediation agent. Given a diagnosed incident, "
                  "find the relevant runbook and execute its steps in order. Report each "
                  "step's outcome. Do NOT skip steps."),
    tools=[runbook_tools],
)

result = await agent.run("The DB failed over. Find and run the remediation runbook.")
print(result.text)
```

**[CHECKPOINT]** **3:** the agent discovers `find_runbook` + `execute_step`, finds RB-014, and executes its steps in order, reporting each as "completed (simulated)".

**[INSTRUCTOR]** *"You never listed the individual tools on the agent — you attached the **server** and the agent discovered them. Add a tool to the server later and the agent gets it for free. That's MCP's discovery in action."*

**[TASK]** the `execute_step` tool is *simulated*. List three things that MUST be true before you'd let this call a **real** production action.

**[ANSWER]** strong candidates — (1) **authorization/identity**: the action runs under a scoped, least-privilege identity (managed identity + RBAC), not an ambient admin; (2) **human approval gate** for high-risk steps (the HITL pattern from L7, mandatory here); (3) **auditability**: every call logged immutably (who/what/when/result); plus blast-radius limits, idempotency/rollback, and a dry-run mode. Accept any reasonable subset — this is the exact agenda of L11 (guardrails & governance), so use it to foreshadow that lab.

---

### Step 4 · Multiple MCP servers + the RCA→action bridge

**[PARTICIPANT]** Attach all three servers so one agent can diagnose-adjacent *and* act.
```python
ticket   = MCPStdioTool(name="ticket",   command="python", args=["scripts/ticket_server.py"])
topology = MCPStdioTool(name="topology", command="python", args=["scripts/topology_server.py"])

agent = ChatAgent(
    chat_client=AzureOpenAIChatClient(endpoint=os.environ["FOUNDRY_ENDPOINT"],
                                      deployment_name=os.environ["CHAT_DEPLOY"],
                                      api_key=os.environ["FOUNDRY_KEY"]),
    name="ops-agent",
    instructions=("Given a diagnosed incident: 1) open a ticket, 2) find and run the "
                  "remediation runbook, 3) update the topology record if anything changed. "
                  "Report a concise incident summary with the ticket id."),
    tools=[runbook_tools, ticket, topology],
)
result = await agent.run("Diagnosed: db failover cascade. Open a ticket and remediate per runbook.")
print(result.text)
```

**[CHECKPOINT]** **4:** the agent opens a ticket (gets an id), runs the runbook steps, and returns a summary — all via MCP tools across three servers.

**[INSTRUCTOR]** *"This is the bridge out of Block C. You now have an agent that diagnoses (L5–L7) and **acts** (L8) through a standard interface. Block E turns this into a closed loop with the safety rails it desperately needs — because right now nothing stops this agent from doing the wrong thing."*

---

### Step 5 · Inspect the calls (audit preview)

**[PARTICIPANT]** Re-run with DevUI (or logging) and confirm every MCP tool call is visible: tool name, arguments, result.
```python
from agent_framework.devui import serve
serve(entities=[agent], port=8080)
```

**[CHECKPOINT]** **5:** the trace shows each MCP call with inputs/outputs — the audit trail that L11/L12 build on.

**[INSTRUCTOR]** *"Every action the agent took is recorded — what it called, with what arguments, and what came back. When an agent can change production, this trace stops being 'nice to have' and becomes the thing your auditor and your 3 a.m. self both depend on."*

---

### Expected end state
**[PARTICIPANT]** Three runnable MCP servers; an agent that discovers and calls their tools via MCP; a multi-server agent that opens a ticket, runs a runbook, and updates topology; and a visible audit trail of every MCP call.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| MCP import errors | Attachment API name drifted | Check installed `agent-framework` MCP tool class names; adjust |
| Agent finds no tools | Server not started / wrong command path | Ensure the server command/args launch it; check stdio wiring |
| Tool schema rejected | Missing types/docstring on `@mcp.tool()` | Add typed signature + docstring (that's the contract) |
| Server hangs on start | stdio server waiting for a client (normal) | It's meant to stay running; the agent connects to it |
| Agent skips steps | Instruction too loose | Add "execute steps in order, do NOT skip" |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Switch the runbook server to **streamable HTTP** transport and connect the agent over the network (`MCPStreamableHTTPTool`) — closer to production topology.
2. Add an `approval_required=True` semantic to `execute_step` so high-risk steps **pause for human approval** (preview L10/L11).
3. Point the agent at a **real** community MCP server (read-only) and have it list available tools — feel the "any MCP server works" promise.
4. Add a `rollback_step` tool and have the agent undo a step on failure.

**[ANSWER]** (task 2 framing): wrap `execute_step` so that for steps flagged high-risk it returns a "pending approval" result and the orchestration surfaces an approval request (the HITL primitive from L7). This is precisely the guardrail L10/L11 formalize — building it here as a stretch primes participants for the mandatory version later.

---

### Self-check
**[PARTICIPANT]** 1. What does MCP standardize, and what's the benefit over hard-coded tools? 2. What is the entire "contract" for an MCP tool? 3. Why is auditability of MCP calls critical once agents can act? 4. Name two prerequisites before an MCP tool may touch real production. 5. How does this lab bridge Block C (diagnosis) to Block E (self-healing)?

**[ANSWER]** (1) A standard protocol for agents to discover and call external tools/data; benefits — build once and reuse across any MCP-capable agent, swappable implementations, and consistent discovery/auth/audit. (2) A typed function signature plus a docstring (schema + description) exposed via `@mcp.tool()`. (3) Because an acting agent can change production, every call must be logged immutably so actions can be reviewed, attributed, and rolled back. (4) Any two of: scoped least-privilege identity (managed identity + RBAC), human approval gate, immutable audit, blast-radius limits, rollback/idempotency, dry-run. (5) It gives diagnostic agents the ability to **act** through a standard interface — the missing piece that Block E turns into a safe closed loop.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"Your agents now have hands — they can run runbooks, open tickets, and update records through a standard, auditable protocol. That's powerful and, right now, **dangerous**: nothing yet stops a wrong diagnosis from triggering a wrong action on production. **Keep your MCP servers.** Next, in **L8b**, you'll add a semantic dedup gate so the agent stops opening duplicate tickets for one underlying incident — then Block D (**L9**) turns to prediction, and Block E closes the loop — L10 builds the detect→diagnose→remediate→verify cycle, and L11 wraps it in the guardrails (identity, approval, blast-radius, rollback) that make self-healing safe to switch on."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — MCP servers (complete, in `scripts/` (code) / `data/` (JSON))

`runbook_server.py` — see Step 2 (complete above).

`ticket_server.py`
```python
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("ticket-server")
_TICKETS = {}
_SEQ = {"n": 1000}

@mcp.tool()
def create_ticket(title: str, severity: str = "Sev2") -> dict:
    """Open an incident ticket (SIMULATED). Returns the new ticket id."""
    _SEQ["n"] += 1
    tid = f"INC-{_SEQ['n']}"
    _TICKETS[tid] = {"id": tid, "title": title, "severity": severity, "status": "open"}
    return _TICKETS[tid]

@mcp.tool()
def update_ticket(ticket_id: str, status: str, note: str = "") -> dict:
    """Update an existing ticket's status/note (SIMULATED)."""
    t = _TICKETS.get(ticket_id, {"id": ticket_id})
    t.update(status=status, note=note)
    _TICKETS[ticket_id] = t
    return t

if __name__ == "__main__":
    mcp.run()
```

`topology_server.py`
```python
import json
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("topology-server")
_TOPO = json.load(open("data/topology.json"))    # reuses the Lab 5 topology asset

@mcp.tool()
def get_dependencies(service: str) -> dict:
    """Return the dependency record for a service from the topology store."""
    return _TOPO.get(service, {})

@mcp.tool()
def update_topology(service: str, depends_on: list[str]) -> dict:
    """Update a service's dependencies in the topology store (SIMULATED, in-memory)."""
    _TOPO[service] = {"depends_on": depends_on, "tier": _TOPO.get(service, {}).get("tier", "unknown")}
    return _TOPO[service]

if __name__ == "__main__":
    mcp.run()
```

### Appendix B — Cleanup
```powershell
# Stop MCP server subprocesses (Ctrl-C each, or they exit with the agent for stdio).
# No new persistent Azure resources. Resource-group teardown handled course-wide (Lab 1, Appendix D).
```
