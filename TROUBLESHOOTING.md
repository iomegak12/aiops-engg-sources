# Troubleshooting

Cross-lab problems and fixes. Each lab also has its own `### Troubleshooting` table for lab-specific issues; this file collects the recurring, environment-level ones.

Maintainer: Ramkumar J Dhamodharan · REDIVAC · <https://www.redivac.co.in>

---

## Azure CLI

### `az` fails on every command after a dynamic extension install
Symptom: every `az …` call errors with a traceback ending in
`PermissionError: [WinError 5] Access is denied: …\.azure\cliextensions\scheduled-query\…dist-info`.
Cause: a dynamically-installed extension (e.g. `scheduled-query`, auto-installed by the L2 alert command) left a directory with broken ACLs, which blocks the CLI's extension-table load for **all** commands.
Fix (run in an **elevated / Administrator** PowerShell):
```powershell
takeown /F "$env:USERPROFILE\.azure\cliextensions\scheduled-query" /R /D Y
icacls  "$env:USERPROFILE\.azure\cliextensions\scheduled-query" /grant "$($env:USERNAME):(OI)(CI)F" /T
Remove-Item "$env:USERPROFILE\.azure\cliextensions\scheduled-query" -Recurse -Force
az extension add -n scheduled-query
```

### `az monitor app-insights … : 'list' is not recognized`
`component list` does not exist. List components in a resource group with `show`:
```powershell
az monitor app-insights component show -g rg-aiops-lab --query "[0].connectionString" -o tsv
```
(`az monitor log-analytics workspace list -g rg-aiops-lab --query "[0].customerId"` **is** valid.)

### `az monitor app-insights` not found
Install the extension once: `az extension add -n application-insights`.

### First-run extension prompt blocks a script
Pre-install on the delivery machine: `az extension add -n application-insights` (and any others the lab needs) before class.

---

## Telemetry & ingestion

### Queries return nothing for the first few minutes
Application Insights ingestion lag is typically **2–5 minutes**. Wait, re-run the generator, and don't debug an empty query in the first 2 minutes.

### `requests` table stays empty (but traces/metrics/exceptions appear)
The web framework was imported **before** `configure_azure_monitor()`, so it was never auto-instrumented. Import `FastAPI` (or `Flask`) **after** `configure_azure_monitor()`. Do **not** also call `FastAPIInstrumentor.instrument_app()` — double-instrumenting suppresses the request span. See `scripts/app.py`.

### No log lines in App Insights `traces`
The logger level is above your messages — the default is `WARNING`, which drops `INFO`. Set `logger.setLevel(logging.INFO)`.

### `customMetrics` has no rows yet
The metrics export cycle hasn't flushed. Wait ~60 s, or stop the app to force a flush.

### `operation_Id` is empty when correlating
You started the correlation from a non-request row. Begin from a `requests` row.

---

## Alerts

### `LinkedInvalidPropertyId … property id 'az' at properties.scopes[0]`
You passed the **text of the `az … show` command** (or a `<placeholder>`) to `--scopes` instead of the **resource ID** it prints. Capture the ID first, then pass the variable:
```powershell
$APPI_ID = az monitor app-insights component show -g $RG --query "[0].id" -o tsv   # /subscriptions/...
az monitor scheduled-query create … --scopes $APPI_ID …
```

### Command mangled / "unexpected token" on Windows
You used bash `\` line-continuation in PowerShell. The continuation character is a backtick `` ` ``. Keep multi-line KQL in a here-string whose closing `'@` sits at **column 0**.

### Alert never fires
Evaluation lags a few cycles; the burn may also be under threshold. Wait two cycles, concentrate the failures, and verify the threshold.

---

## Running the scripts

### `ModuleNotFoundError` on `from rca_agent import …` (or `world`, `specialists`, `metric_correlation`)
Run from the **repo root** and make sure Step 0 set `PYTHONPATH`:
```powershell
$env:PYTHONPATH = "$PWD/scripts"
```
For notebooks, launch them from a shell where that is set, or add `import sys; sys.path.insert(0, "scripts")`.

### `FileNotFoundError: topology.json` (or another data file)
Scripts reference data as `data/<file>` relative to the repo root — run Python **from the repo root** (`python scripts/<name>.py`), not from inside `scripts/`.

### `.env` not picked up
Step 0 writes `.env` in the repo root; `load_dotenv()` finds it when you run from root. Confirm it contains `APPLICATIONINSIGHTS_CONNECTION_STRING=…` (re-run Step 0 to rebuild it).

### `pip` installs to the wrong interpreter / venv has no pip
If a project `.venv` exists, use its interpreter: `python -m ensurepip --upgrade` then `python -m pip install -r requirements.txt`. Verify with `python -c "import sys; print(sys.executable)"`.

---

## Agents, MCP & models (Blocks C–G)

### `ImportError` on `HandoffBuilder` / `MagenticBuilder` / `MCPStdioTool`
The Microsoft Agent Framework orchestration/MCP APIs evolve quickly. Check the installed `agent-framework` version's docs and adjust the builder/tool class names. Dry-run the imports before class.

### Agent never calls its tools
Use a **function-calling-capable** deployment, and ensure every tool has a typed signature **and** a docstring (that pair is the tool's contract).

### 401 / auth errors (Foundry, Search, embeddings)
Verify the relevant env vars set in Step 0: `FOUNDRY_ENDPOINT` / `CHAT_DEPLOY` / `FOUNDRY_KEY`, `EMBED_*`, `SEARCH_ENDPOINT` / `SEARCH_KEY`. Telemetry tools use `DefaultAzureCredential` — run `az login`.

### MCP server "hangs" on start
A stdio MCP server is meant to stay running and wait for a client; the agent connects to it. That is normal.

### Embedding/index dimension mismatch
Set the index `vector_search_dimensions` to the embedding model's size (1536 for `text-embedding-3-small`).

---

## Costs / cleanup

- Stop billable resources when idle: the **Stream Analytics** job (L9), **Azure AI Search** service (L6), **Azure ML** compute (L13).
- Course-wide teardown is in **L1, Appendix D**: `az group delete -n rg-aiops-lab --yes --no-wait`.

---

© 2026 Ramkumar J Dhamodharan · REDIVAC · MIT Licensed
