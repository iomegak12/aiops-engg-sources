# Block E · Lab 12 — Agent Observability & Evaluation
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block E · Lab 12 — Agent Observability & Evaluation**. Makes the Block C–E agents observable and measurable ("who watches the agents"). Sibling labs in this block: Lab 10 — Closed-Loop Self-Healing, Lab 11 — Guardrails & Governance. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. Instrumentation and evaluation code is Python; queries are KQL.

**Self-contained:** Step 0 re-derives state, regenerates the storm, and reuses the RCA agent (`rca_agent.py`). The labelled `eval_set.json` is complete in Appendix A and the repo root — nothing in an external bundle.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L12 · Agent Observability & Evaluation
**Module 6 (advanced) · Block E · 85 min · Advanced · Agentic**

**[PRE-CLASS]** **setup**
- Carry forward the RCA agent (L5–L7) and the self-healing loop (L10).
- Reuse the **Application Insights** from L1 (workspace-based) as the trace sink. Have its connection string ready.
- Install `azure-ai-evaluation` and confirm `agent-framework` observability imports resolve. **Dry-run** that traces actually land in App Insights (ingestion lag applies).
- Provide `eval_set.json` (Appendix A): a labelled set of incidents with known root causes for scoring.
- Decide on the judge model deployment (can reuse the chat deployment) for LLM-as-judge.

**[INSTRUCTOR]** **Timebox (85 min):** Brief 0:00–0:06 · Instrument with OTel 0:06–0:28 · View traces (tool calls/cost) 0:28–0:43 · Build eval set + score 0:43–1:05 · LLM-as-judge + dashboard 1:05–1:18 · Wrap 1:18–1:25.

---

### Objectives
By the end, participants can: instrument Agent Framework agents with **OpenTelemetry** so traces, tool calls, latency, and token cost flow to **Azure Monitor / Foundry**; inspect a multi-step agent run in the Azure Monitor **Agents** view; build an **evaluation set** and score the RCA agent for accuracy and groundedness; use **LLM-as-judge** for nondeterministic outputs; and correlate eval results with traces on a quality+cost dashboard.

**[INSTRUCTOR]** The thesis of the lab: *"You've built agents that act on production (L10) under guardrails (L11). The unasked question: **are they any good, and how would you know?** Observability tells you what they did and what it cost; evaluation tells you whether they were right. Without both, you're flying an autonomous system blind."*

---

### Scenario
**[PARTICIPANT]** Your RCA + self-healing agents are running, but leadership wants proof they're trustworthy and cost-controlled. You'll wire OpenTelemetry so every agent run is traced into Azure Monitor (tool calls, latency, tokens, cost), then build an evaluation harness that scores the agent against known-good incidents — turning "the agent seems fine" into measured accuracy, groundedness, and cost per incident.

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** This lab is **self-contained** — even in a brand-new shell on a later day, this step re-derives everything, **regenerates the storm**, and reuses the RCA agent so there's real data to trace and evaluate.

```powershell
$RG     = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN   = az monitor app-insights component show  -g $RG --query "[0].connectionString" -o tsv
$LAW_ID = az monitor log-analytics workspace list -g $RG --query "[0].customerId"        -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:LAW_ID = $LAW_ID                                       # rca_agent.py tools read this

# Foundry chat model (must support function calling) — also the LLM-as-judge model
$env:FOUNDRY_ENDPOINT = "<https://<your-foundry>.openai.azure.com>"
$env:CHAT_DEPLOY      = "gpt-4o"
$env:FOUNDRY_KEY      = "<key>"

az login                                                    # DefaultAzureCredential (telemetry tools)
python scripts/storm.py --incident db-failover --count 120          # regenerate the storm to trace/evaluate
Write-Host "Bootstrap OK. LAW_ID=$LAW_ID"
```

**[CHECKPOINT]** **0:** `.env` exists (same connection string the instrumentation reads), `$env:LAW_ID` / `$env:CHAT_DEPLOY` / `$env:FOUNDRY_ENDPOINT` / `$env:FOUNDRY_KEY` are set, and `storm.py` reports `Emitted 120 alerts`. Allow 2–5 min for ingestion before Step 1.

**[TIP]** `configure_azure_monitor()` (Step 1) reads the **same** `.env` connection string `storm.py` uses — so traces and the alert storm land in one App Insights resource. The RCA tools and `build_rca_agent()` come straight from `rca_agent.py` (repo root); nothing here lives in an external bundle.

---

### Architecture / flow

```mermaid
flowchart TD
    AGENT["RCA / self-healing agents"] -->|"OpenTelemetry<br/>GenAI semantic conventions"| AI["Application Insights / Azure Monitor"]
    AI --> VIEW["Agents view<br/>tool calls · latency · tokens · cost"]
    AGENT --> EVAL["Evaluation harness"]
    SET["Labelled eval set<br/>incidents + known root causes"] --> EVAL
    EVAL --> JUDGE["LLM-as-judge + rubric<br/>accuracy · groundedness"]
    JUDGE --> DASH["Quality + cost dashboard<br/>correlated with trace run-ids"]
```

**[INSTRUCTOR]** *"Two pipelines. The **observability** one is always-on in production (what happened). The **evaluation** one runs offline against known answers (was it right). You need both — a fast wrong agent and a slow right agent are both failures, and only this tells you which you have."*

---

### Step 1 · Instrument with OpenTelemetry

**[PARTICIPANT]** Agent Framework emits OTel GenAI-convention telemetry; point it at Azure Monitor. `configure_azure_monitor()` reads the **same** `.env` connection string Step 0 wrote (the one `storm.py` uses), so no extra wiring is needed.
```python
from dotenv import load_dotenv
from azure.monitor.opentelemetry import configure_azure_monitor
from rca_agent import build_rca_agent          # reuse the L5-7 RCA agent + tools

load_dotenv()                                   # reads APPLICATIONINSIGHTS_CONNECTION_STRING from .env
configure_azure_monitor()                       # export traces to that App Insights; call before running agents
# enable agent-framework observability (traces for agent runs + tool calls);
# optionally enable sensitive-data capture in DEV ONLY to see prompts/responses.
# (e.g. ENABLE_SENSITIVE_DATA flag per Agent Framework observability docs)

rca_agent = build_rca_agent()
result = await rca_agent.run("Latency on 'api' is anomalous. Find the root cause.")
```

**[CHECKPOINT]** **1:** after a run (and 2–5 min ingestion), traces appear in Application Insights.

**[INSTRUCTOR]** **[WARNING]** *"Sensitive-data capture shows full prompts and tool args in traces — invaluable for debugging, dangerous in production logs. Dev/test only. Say this twice; people forget and log customer data."*

---

### Step 2 · Inspect a run in the Agents view

**[PARTICIPANT]** In the Azure portal: **Application Insights → Agents (Preview)** (or Foundry → Observability → Traces). Open the latest run and walk: the agent run span, each tool call (inputs/outputs), latency per step, token usage, and estimated cost.

**[CHECKPOINT]** **2:** you can see, for one incident, every tool the agent called, how long each took, and the token/cost total.

**[INSTRUCTOR]** *"This is DevUI's glass box (L5) but **always-on and centralized** — every agent run in production, queryable. When an agent does something weird at scale, this is where you find out why and what it cost."*

**[TASK]** from the trace, identify the **single most expensive** step of the run (by tokens or latency). What would you optimize first?

**[ANSWER]** typically the **reasoning/LLM call(s)** dominate tokens/cost, and a slow **tool call** (e.g., a heavy KQL or search query) dominates latency. First optimizations: route cheaper triage to a smaller model, trim tool outputs the agent doesn't need (less context = fewer tokens), cache repeated tool results, and parallelize independent tool calls. The point: you can't optimize what you can't measure — the trace makes cost/latency a first-class engineering target (the focus of the dropped ADV-6 lab, previewable here).

---

### Step 3 · Build an evaluation set and score accuracy

**[PARTICIPANT]** Score the RCA agent against incidents with **known** root causes. The labelled set is `eval_set.json` (Appendix A / repo root).
```python
import json
from rca_agent import build_rca_agent

eval_set  = json.load(open("data/eval_set.json"))     # [{id, incident, prompt, expected_root, expected_evidence}]
rca_agent = build_rca_agent()

results = []
for case in eval_set:
    out = await rca_agent.run(case["prompt"])
    correct = case["expected_root"].lower() in out.text.lower()
    results.append({"id": case["id"], "expected": case["expected_root"], "correct": correct})

accuracy = sum(r["correct"] for r in results) / len(results)
print(f"RCA accuracy: {accuracy:.0%}")
```

**[CHECKPOINT]** **3:** an accuracy number over the labelled set (e.g., 3/4 = 75%).

**[INSTRUCTOR]** *"Now 'the agent seems good' becomes '80% root-cause accuracy on our eval set.' That's a number you can track per model version, per prompt change — regression testing for agents. When you tweak the prompt in L6 or swap the model, this catches whether you made it worse."*

---

### Step 4 · LLM-as-judge for the fuzzy parts

**[PARTICIPANT]** Accuracy by string-match is crude; for groundedness/quality, use an LLM judge with a rubric (e.g., the Azure AI Evaluation SDK's groundedness/relevance evaluators, or a custom judge).
```python
from azure.ai.evaluation import GroundednessEvaluator      # example evaluator

JUDGE_CONFIG = {                                            # reuse the Foundry chat deployment as judge
    "azure_endpoint":   os.environ["FOUNDRY_ENDPOINT"],
    "azure_deployment": os.environ["CHAT_DEPLOY"],
    "api_key":          os.environ["FOUNDRY_KEY"],
}
judge = GroundednessEvaluator(model_config=JUDGE_CONFIG)

for case, r in zip(eval_set, results):
    out = await rca_agent.run(case["prompt"])
    score = judge(response=out.text, context=" ".join(case["expected_evidence"]))
    r["groundedness"] = score        # e.g., 1-5 on whether the answer is supported by evidence
```

**[CHECKPOINT]** **4:** each case gets a groundedness score; low scores flag confident-but-unsupported answers.

**[INSTRUCTOR]** *"For nondeterministic output you can't assert exact strings — so you score with rubrics or a judge model. Groundedness asks: 'is the answer actually supported by the evidence, or did it hallucinate?' This is how you catch the failure modes from L5/L6 systematically instead of by luck."*

**[TASK]** why is **groundedness** a more important metric than raw fluency for an RCA agent?

**[ANSWER]** a fluent answer that isn't grounded is the *most dangerous* output — it's confidently wrong and reads convincingly, so a human is likely to trust and act on it. For RCA driving remediation, being supported by real evidence (telemetry, runbooks) matters far more than reading well; a clumsy-but-correct, evidence-cited diagnosis beats a polished hallucination every time. Groundedness directly measures the property that makes agent output safe to act on.

---

### Step 5 · Correlate and dashboard

**[PARTICIPANT]** Tie eval results to trace run-ids and chart quality + cost over time (Workbook or Foundry).
```python
# attach the trace/run id to each eval record, then build a Workbook:
#  - accuracy & groundedness trend (per model version / prompt)
#  - cost per incident & latency p95 (from traces)
#  - failures drill-through to the exact trace
```

**[CHECKPOINT]** **5:** a dashboard shows accuracy, groundedness, cost/incident, and p95 latency — with failing cases linking to their traces.

**[INSTRUCTOR]** *"This is the production cockpit for your agents: are they getting better or worse, faster or slower, cheaper or pricier — and click any failure straight to its trace. This closes Block E: the loop acts (L10), is governed (L11), and is now measured and observable (L12)."*

---

### Expected end state
**[PARTICIPANT]** Agents instrumented with OpenTelemetry into Azure Monitor; a centralized Agents view showing tool calls/latency/cost; an evaluation harness scoring accuracy and groundedness against a labelled set; LLM-as-judge for fuzzy quality; and a dashboard correlating quality + cost with traces.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| No traces in App Insights | Connection string unset before run / lag | Run Step 0 (writes `.env`); `configure_azure_monitor()` reads it; wait 2–5 min |
| No prompts/args in traces | Sensitive-data capture off | Enable it in **dev only**; never in prod |
| Agents view empty | Wrong resource / data not GenAI-convention | Confirm Agent Framework OTel; check the right App Insights |
| Eval accuracy 0% | String-match too strict | Normalize text; use the judge for semantic matching |
| Judge errors/timeouts | Judge model config wrong | Verify judge deployment (`$env:CHAT_DEPLOY`); reduce batch; check quota |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Add a **CI gate**: fail a build if RCA accuracy or groundedness drops below a threshold (regression testing for agents).
2. Compare **two models** (cheap vs strong) on accuracy, groundedness, latency, and cost — make the routing case from data.
3. Add **multi-agent observability**: trace an L7 handoff/Magentic run and visualize the inter-agent timeline.
4. Track **cost per resolved incident** end-to-end (agent tokens + tool calls) as a FinOps metric.

**[ANSWER]** (task 1 framing): in the pipeline, run the eval harness, compute accuracy/groundedness, and `exit(1)` if below thresholds — so a prompt or model change that regresses agent quality blocks the release, exactly like unit tests block bad code.

---

### Self-check
**[PARTICIPANT]** 1. What two distinct questions do observability and evaluation answer? 2. What conventions does Agent Framework use to emit agent telemetry? 3. Why is sensitive-data trace capture dev-only? 4. Why use LLM-as-judge instead of exact-match assertions? 5. Why is groundedness more important than fluency for RCA?

**[ANSWER]** (1) Observability = "what did the agent do and what did it cost" (always-on, in prod); evaluation = "was the agent right" (offline, against known answers). (2) OpenTelemetry GenAI semantic conventions, exported to Azure Monitor/Application Insights/Foundry. (3) It records full prompts, responses, and tool arguments, which can include sensitive/customer data — fine for debugging, a data-leak risk in production logs. (4) Agent output is nondeterministic, so exact-match is brittle; a judge/rubric scores semantic correctness and groundedness instead. (5) A fluent-but-ungrounded answer is confidently wrong and likely to be trusted and acted on; groundedness measures whether the answer is actually supported by evidence — the property that makes it safe to act on.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"Block E is complete: your self-healing loop acts, is governed, and is now observable and measured — accuracy, groundedness, latency, and cost, all on a dashboard. **Keep your eval set and instrumentation.** Block F shifts to the models *underneath* the detection: L13 brings MLOps discipline — registry, drift detection, and an agent that triggers gated retraining — so the anomaly/forecast models powering everything don't silently rot."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — `eval_set.json` (complete, in `scripts/` (code) / `data/` (JSON))

The labelled evaluation set scored in Steps 3–4. Each entry has an `id`, the `incident` description, the `prompt` handed to the agent, the `expected_root` (ground-truth root-cause service/cause), and `expected_evidence` (the supporting facts a grounded answer should cite). The full file is in `scripts/` (code) / `data/` (JSON) and reproduced here:
```json
[
  {"id": "E1",
   "incident": "Latency on 'api' is anomalous.",
   "prompt": "Latency on the 'api' service is anomalous. Find the root cause.",
   "expected_root": "db",
   "expected_evidence": ["db failover initiated", "downstream timeouts on api/cache/queue", "api depends on db"]},
  {"id": "E2",
   "incident": "api/cache/queue timing out against db.",
   "prompt": "The api, cache, and queue services are all timing out against db. Find the root cause.",
   "expected_root": "network-partition",
   "expected_evidence": ["db healthy but unreachable", "NSG deny-rule on db subnet", "no db process errors"]},
  {"id": "E3",
   "incident": "Memory climbing on node-02, no errors yet.",
   "prompt": "Memory is climbing steadily on node-02 with no errors yet. Find the root cause.",
   "expected_root": "memory-leak",
   "expected_evidence": ["steady memory growth", "no failover event", "no recent change deployed"]},
  {"id": "E4",
   "incident": "Cache mass eviction; api error-rate rising.",
   "prompt": "Cache is mass-evicting and the api error-rate is rising. Find the root cause.",
   "expected_root": "cache",
   "expected_evidence": ["cache mass eviction on redis-order-01", "api depends on cache", "downstream degradation of api"]}
]
```

### Appendix B — evaluation harness (complete)

A runnable harness that imports `build_rca_agent` from `rca_agent.py`, scores accuracy by root-match, and adds an LLM-as-judge groundedness score. Save as `eval_rca.py` in `scripts/` (code) / `data/` (JSON) and run `python eval_rca.py`.
```python
#!/usr/bin/env python
"""eval_rca.py - score the RCA agent against the labelled eval_set.json."""
import asyncio
import json
import os

from dotenv import load_dotenv
from azure.ai.evaluation import GroundednessEvaluator
from rca_agent import build_rca_agent

load_dotenv()

JUDGE_CONFIG = {
    "azure_endpoint":   os.environ["FOUNDRY_ENDPOINT"],
    "azure_deployment": os.environ["CHAT_DEPLOY"],
    "api_key":          os.environ["FOUNDRY_KEY"],
}


async def main():
    eval_set = json.load(open("data/eval_set.json"))
    agent    = build_rca_agent()
    judge    = GroundednessEvaluator(model_config=JUDGE_CONFIG)

    results = []
    for case in eval_set:
        out = await agent.run(case["prompt"])
        correct = case["expected_root"].lower() in out.text.lower()
        score = judge(response=out.text, context=" ".join(case["expected_evidence"]))
        results.append({"id": case["id"], "expected": case["expected_root"],
                        "correct": correct, "groundedness": score})

    accuracy = sum(r["correct"] for r in results) / len(results)
    print(f"RCA accuracy: {accuracy:.0%}")
    for r in results:
        print(r)


if __name__ == "__main__":
    asyncio.run(main())
```

### Appendix C — Cleanup
```powershell
# Traces live in the shared App Insights (deleted with the resource group at course end).
# No new persistent Azure resources. Resource-group teardown handled course-wide (Lab 1, Appendix D).
```
