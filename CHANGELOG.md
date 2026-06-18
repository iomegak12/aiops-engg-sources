# Changelog

All notable changes to this project are documented here. The format is based on
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres
to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Maintainer: Ramkumar J Dhamodharan · REDIVAC · <https://www.redivac.co.in>

## [0.2.0] — 2026-06-18

A modernization pass that makes every lab self-contained, cross-platform, and runnable, plus five new feature-labs.

### Added
- **Five new feature-labs**, inserted with stable sub-letter IDs:
  - `L2b` — Seasonality-Aware Forecast Alerting (`series_decompose` / `series_decompose_forecast`).
  - `L4b` — Incident Severity Scoring (blast-radius × business-impact prioritization).
  - `L4c` — Metric Correlation & Blast-Radius Scoping (`series_pearson_correlation`, exposed as an RCA tool).
  - `L6b` — Auto-Postmortem Generation (LLM writes a postmortem and indexes it back into the L6 knowledge base).
  - `L8b` — Semantic Incident Dedup (embedding dedup-before-create on the MCP ticket tool).
- **Step 0 · Environment bootstrap** in every lab — re-derives state from Azure and regenerates telemetry so any lab runs standalone in a fresh shell.
- **Complete, runnable artifacts** under `scripts/` for previously abridged code: `app.py`, `storm.py`, `load.ps1`, `rca_agent.py`, `specialists.py`, the three MCP servers, `world.py`, `guardrails.py`, `producer.py`, `alert_consumer.py`, `train_baseline.py`, `chaos.py`, `seasonal_gen.py`, `severity.py`, `metric_correlation.py`, `postmortem.py`, `dedup.py`, plus JSON data assets.
- Project scaffolding: `.gitignore`, `LICENSE` (MIT), `CONTRIBUTING.md`, `CHANGELOG.md`, `TROUBLESHOOTING.md`, and a rewritten `README.md`.

### Changed
- **Markers:** every emoji marker replaced with plain-text bracket labels (`[PARTICIPANT]`, `[INSTRUCTOR]`, `[ANSWER]`, `[PRE-CLASS]`, `[CHECKPOINT]`, `[TASK]`, `[TIP]`, `[STRETCH]`, `[WARNING]`).
- **Shells:** all shell snippets converted to **PowerShell Core (`pwsh`)** — cross-platform, no `bash` fences.
- **Demo service:** OrderService modernized from **Flask to FastAPI** (async, richer telemetry: `/refund`, `/healthz`, `charge_payment` dependency span, `order_value_usd` metric) while preserving the telemetry contract later labs depend on.
- **Self-containment:** removed cross-lab/cross-session assumptions and "asset bundle" references; labs now re-derive resources by discovery and regenerate their own data.
- **Repository layout:** Python moved to `scripts/`, JSON to `data/`, PowerShell to `ps-scripts/`; scripts updated to read/write `data/` and run from the repo root (each Step 0 sets `PYTHONPATH`).
- **Cross-references:** "Wrap-up & transition" pointers rechained through the inserted labs (L2→L2b→L3, L4→L4b→L4c→L5, L6→L6b→L7, L8→L8b→L9).
- `README.md` and `pyproject.toml` updated to reflect the FastAPI stack, the 20-lab set, and project metadata.

### Fixed
- **No `requests` telemetry** in App Insights — caused by importing the web framework before `configure_azure_monitor()`; documented and fixed (FastAPI imported after instrumentation; do not also call `instrument_app()`).
- **INFO logs dropped** — `logger.setLevel(logging.INFO)` added (default `WARNING` suppressed them).
- **`LinkedInvalidPropertyId … 'az' at scopes[0]`** in the burn-rate alert — caused by passing the `az … show` command text instead of the resource ID; bootstrap now captures `$APPI_ID` first.
- **Invalid `az monitor app-insights component list`** replaced with the valid `component show -g $RG --query "[0]…"` throughout.
- **Lab 3/4 dependency on a Data Collection Rule** removed — `storm.py` now emits directly into Application Insights `traces` using the existing connection string (no DCR endpoint, no external setup); Lab 4 retargeted from `AlertStorm_CL` to `AppTraces`/`Properties`.

## [0.1.0] — 2026-06-17

### Added
- Initial release: 15 unified lab guides (Blocks A–G) for the AIOps Engineering course, covering observability, SRE, event correlation, ML noise reduction, agentic RCA (single, RAG, multi-agent, MCP), predictive pipelines, self-healing, guardrails, evaluation, MLOps, chaos game-day, and a capstone.

[0.2.0]: https://www.redivac.co.in
[0.1.0]: https://www.redivac.co.in
