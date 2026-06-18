# AIOps Engineering — Lab Guides

**Course:** AIOps Engineering: Building Intelligent Operations at Scale
**Format:** 24 hours = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h
**Stack:** Azure Monitor · Application Insights · Event Hubs · Stream Analytics · Azure ML · Azure AI Foundry · Azure AI Search · Microsoft Agent Framework (Python) · MCP · DevUI

Author: **Ramkumar J Dhamodharan** · Company: **REDIVAC** · <https://www.redivac.co.in>

---

Each file under [`docs/`](docs/) is a **single unified lab guide** with four marked voices — there is no separate participant workbook; the instructor controls what is shared:

| Tag | Meaning | Audience |
|-----|---------|----------|
| `[PARTICIPANT]` | The actual step — commands, queries, checkpoints, tasks | Share this |
| `[INSTRUCTOR]` | Pacing, narration, the "why" | Yours |
| `[ANSWER]` | Solution to the task immediately above it | Yours — reveal on demand |
| `[PRE-CLASS]` | Prep you do before the room arrives | Yours |

Other inline tags: `[CHECKPOINT]` · `[TASK]` · `[TIP]` · `[STRETCH]` · `[WARNING]`.

## Conventions

- **Shells:** every shell command is **PowerShell Core (`pwsh`)** — identical on Windows, macOS, and Linux. App/agent code is Python; queries are KQL.
- **Run from the repo root.** Scripts read `data/` and write `.env` relative to root, and each lab's **Step 0** sets `PYTHONPATH` so inline imports (`from rca_agent import …`) resolve. Invoke as `python scripts/<name>.py`.
- **Self-contained labs.** Every lab opens with a **Step 0 · Environment bootstrap** that re-derives all state from Azure and regenerates any telemetry it needs — so a participant can run any lab in a brand-new shell, even days later, without relying on a prior session.
- **Complete, runnable artifacts.** All code lives as real files under `scripts/` (reproduced in each lab's appendix), not abstract skeletons.

## Repository layout

```
AIOps-Lab-Guides/
├─ docs/         the 20 lab guides (Markdown)
├─ scripts/      Python artifacts (app, storm, rca_agent, world, chaos, severity, dedup, …)
├─ data/         JSON assets + generated outputs (audit.log, *.pkl, *.npy)
├─ ps-scripts/   PowerShell Core helpers (load.ps1)
├─ requirements.txt   core app dependencies
├─ pyproject.toml     project metadata (uv-compatible)
└─ .env          your Azure connection string (git-ignored; written by Step 0)
```

## Quickstart

```powershell
# Prerequisites: PowerShell Core (pwsh), Python 3.12+, Azure CLI (az), an Azure subscription
az login
pip install -r requirements.txt            # or: uv sync
az extension add -n application-insights

# Then open docs/Block-A-Lab-1-Observability-Foundation.md and follow Step 1 to provision,
# then Step 0 (every later session) re-derives state. Run Python from the repo root:
python scripts/app.py                       # OrderService (FastAPI) on http://localhost:5000
pwsh ps-scripts/load.ps1                     # generate test traffic
```

Agentic labs additionally need a **Foundry chat deployment** (function-calling capable) and, per lab, packages such as `agent-framework`, `azure-monitor-query`, `azure-search-documents`, `azure-ai-inference`, `mcp`, `scikit-learn`, `hdbscan`, `azure-eventhub`, `azure-ai-ml`. Each lab's `[PRE-CLASS]` section lists what it needs.

## Labs in sequence

The course threads a single demo service (**OrderService**) through a detect → correlate → diagnose → predict → remediate → govern → validate arc. `Agentic` = uses Microsoft Agent Framework / Azure AI Foundry agents.

| # | Lab | Block | Time | Type |
|---|-----|-------|------|------|
| L1 | [Observability Foundation](docs/Block-A-Lab-1-Observability-Foundation.md) | A | 70m | Core |
| L2 | [SRE Reliability Design](docs/Block-A-Lab-2-SRE-Reliability-Design.md) | A | 70m | Core |
| L2b | [Seasonality-Aware Forecast Alerting](docs/Block-A-Lab-2b-Seasonality-Forecast-Alerting.md) | A | 70m | Core |
| L3 | [Event Correlation & Noise Reduction](docs/Block-B-Lab-3-Event-Correlation-Noise-Reduction.md) | B | 70m | Core |
| L4 | [Alert-Storm Clustering (ML)](docs/Block-B-Lab-4-Alert-Storm-Clustering-ML.md) | B | 100m | Advanced |
| L4b | [Incident Severity Scoring](docs/Block-B-Lab-4b-Incident-Severity-Scoring.md) | B | 70m | Core |
| L4c | [Metric Correlation & Blast-Radius](docs/Block-B-Lab-4c-Metric-Correlation-Blast-Radius.md) | B | 70m | Core |
| L5 | [Anomaly Detection & Single-Agent RCA](docs/Block-C-Lab-5-Anomaly-Detection-Single-Agent-RCA.md) | C | 85m | Core · Agentic |
| L6 | [Knowledge-Grounded RCA (RAG)](docs/Block-C-Lab-6-Knowledge-Grounded-RCA-RAG.md) | C | 85m | Advanced · Agentic |
| L6b | [Auto-Postmortem Generation](docs/Block-C-Lab-6b-Auto-Postmortem-Generation.md) | C | 85m | Advanced · Agentic |
| L7 | [Multi-Agent RCA Orchestration](docs/Block-C-Lab-7-Multi-Agent-RCA-Orchestration.md) | C | 100m | Advanced · Agentic |
| L8 | [MCP Tool Integration](docs/Block-C-Lab-8-MCP-Tool-Integration.md) | C | 85m | Advanced · Agentic |
| L8b | [Semantic Incident Dedup](docs/Block-C-Lab-8b-Semantic-Incident-Dedup.md) | C | 70m | Advanced · Agentic |
| L9 | [Predictive Real-Time Pipeline](docs/Block-D-Lab-9-Predictive-Realtime-Pipeline.md) | D | 85m | Core |
| L10 | [Closed-Loop Self-Healing](docs/Block-E-Lab-10-Closed-Loop-Self-Healing.md) | E | 100m | Core · Agentic |
| L11 | [Guardrails, Safety & Governance](docs/Block-E-Lab-11-Guardrails-Safety-Governance.md) | E | 85m | Advanced · Agentic |
| L12 | [Agent Observability & Evaluation](docs/Block-E-Lab-12-Agent-Observability-Evaluation.md) | E | 85m | Advanced · Agentic |
| L13 | [MLOps for AIOps](docs/Block-F-Lab-13-MLOps-for-AIOps.md) | F | 85m | Core · Agentic |
| L14 | [Chaos Game-Day Validation](docs/Block-G-Lab-14-Chaos-Gameday-Validation.md) | G | 85m | Advanced · Agentic |
| L15 | [Capstone — End-to-End AIOps Prototype](docs/Block-G-Lab-15-Capstone-End-to-End-AIOps-Prototype.md) | G | 130m | Core · Agentic |

> Labs `2b`, `4b`, `4c`, `6b`, `8b` are focused feature-labs inserted between the core labs; their sub-letter IDs keep the original numbering stable. Reading order: **L1 → L2 → L2b → L3 → L4 → L4b → L4c → L5 → L6 → L6b → L7 → L8 → L8b → L9 → L10 → L11 → L12 → L13 → L14 → L15.**

## Notes for delivery

- Labs are **cumulative** — each builds on prior artifacts in a single `rg-aiops-lab` resource group. "Do not delete resources" appears at the end of each lab; the course-wide teardown is in **L1, Appendix D**.
- Agentic labs target the **Microsoft Agent Framework 1.0** line. SDK import paths and some orchestration APIs evolve quickly — **dry-run each lab on your delivery environment** before class (each `[PRE-CLASS]` section flags this).
- Hitting a snag? See **[TROUBLESHOOTING.md](TROUBLESHOOTING.md)** for the cross-lab issues (Azure CLI, ingestion lag, FastAPI instrumentation, auth, agent/MCP drift).

## Project docs

- [CONTRIBUTING.md](CONTRIBUTING.md) — house style and how to add or edit a lab
- [CHANGELOG.md](CHANGELOG.md) — version history
- [TROUBLESHOOTING.md](TROUBLESHOOTING.md) — cross-lab problem/fix reference
- [LICENSE](LICENSE) — MIT

---

© 2026 Ramkumar J Dhamodharan · [REDIVAC](https://www.redivac.co.in) · MIT Licensed
