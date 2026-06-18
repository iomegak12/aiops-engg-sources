# Contributing

Thanks for helping improve the AIOps Engineering lab guides. This repo follows a strict **house style** so all 20 labs read and run identically. Please keep edits consistent with it.

Maintainer: **Ramkumar J Dhamodharan** · **REDIVAC** · <https://www.redivac.co.in>

---

## Ground rules

1. **No emojis.** Audience tagging uses bracket labels, never emoji.
2. **PowerShell Core (`pwsh`) for all shell.** No `bash` code fences. App/agent code is Python; queries are KQL/SQL.
3. **Run from the repo root.** Commands are `python scripts/<name>.py` and `pwsh ps-scripts/<name>.ps1`; data is referenced as `data/<file>`.
4. **Every lab is self-contained** via a `Step 0 · Environment bootstrap` that re-derives state and regenerates inputs — no reliance on a prior shell or lab session.
5. **Complete, runnable artifacts.** Code lives as real files in `scripts/` (and is reproduced in the lab's appendix). No "see the asset bundle" placeholders.

## Markdown house style

Every lab guide includes, in order:

- Title `# Block X · Lab N — …`, a `> ` positioning blurb naming sibling labs.
- `### How this guide works` with the 4-row legend table (`[PARTICIPANT]` / `[INSTRUCTOR]` / `[ANSWER]` / `[PRE-CLASS]`), the `Other inline tags:` line, a `**Shells & tooling:**` line, a `**Self-contained:**` line, and the `**Delivery model:**` line.
- `# Lab Lx · …` module line, `[PRE-CLASS]` setup bullets, `[INSTRUCTOR]` timebox.
- `### Objectives`, `### Scenario`, `### Architecture / flow` (mermaid).
- `### Step 0 · Environment bootstrap (run this every session)`.
- Numbered steps using `[PARTICIPANT]` / `[CHECKPOINT]` / `[INSTRUCTOR]` / `[TASK]` / `[ANSWER]`.
- `### Expected end state`, `### Troubleshooting` (table), `### [STRETCH] goals`, `### Self-check`, `### Wrap-up & transition`.
- Appendices with the complete artifact source.

### Marker reference

| Tag | Use |
|-----|-----|
| `[PARTICIPANT]` | shareable steps/commands/queries/tasks |
| `[INSTRUCTOR]` | narration, pacing, the "why" |
| `[ANSWER]` | solution to the task directly above |
| `[PRE-CLASS]` | prep before the room arrives |
| `[CHECKPOINT]` | a verify-your-progress gate |
| `[TASK]` | a hands-on "your turn" |
| `[TIP]` | a hint or aside |
| `[STRETCH]` | optional advanced goals |
| `[WARNING]` | a gotcha / risk |

## Shell conventions (PowerShell Core)

- Assignment: `$X = "value"`; environment: `$env:X = "value"`.
- Capture CLI output: `$VAR = az … -o tsv` (no `$( )` needed).
- Line continuation is a backtick `` ` ``, never `\`.
- Loops: `1..N | ForEach-Object { … }`. HTTP: `Invoke-RestMethod` (consistent across OSes).
- Azure CLI: use `az monitor app-insights component show -g $RG --query "[0].connectionString" -o tsv` — **`component list` is not a valid subcommand.** `az monitor log-analytics workspace list -g $RG --query "[0].customerId"` is valid.

## Step 0 bootstrap template

Each lab's Step 0 re-derives state in a fresh shell. Minimum shape:

```powershell
$RG = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN = az monitor app-insights component show -g $RG --query "[0].connectionString" -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
# lab-specific: $env:LAW_ID (workspace list customerId), Foundry/Search/EventHubs vars,
# and regeneration (e.g. python scripts/storm.py --incident db-failover --count 120)
Write-Host "Bootstrap OK."
```

## Python / artifact conventions

- Place new scripts in `scripts/`; new JSON assets in `data/`. Reference data as `data/<file>.json` from scripts (run from root).
- Keep heavy/optional imports (`agent_framework`, `azure-*`, `mcp`) **inside functions** so modules `py_compile` even when those packages are absent.
- Reuse the shared spine where possible: `from rca_agent import detect_anomalies, get_topology, …, build_rca_agent`.
- Read secrets from `.env` via `load_dotenv()`; never hard-code keys or connection strings.

## Naming

- Core labs keep their number (`Lab-3`, `Lab-9`, …). **Inserted feature-labs use a sub-letter** (`Lab-2b`, `Lab-4b`, `Lab-4c`, `Lab-6b`, `Lab-8b`) so existing numbering and cross-references stay stable.
- When you insert a lab, update the **forward "Wrap-up & transition" pointer** of the preceding lab and the new lab so the reading chain stays continuous.

## Before you open a PR — local verification

```powershell
# 1. All scripts must compile
python -m py_compile scripts/*.py

# 2. All tracked JSON must parse
python -c "import json,glob; [json.load(open(f)) for f in glob.glob('data/*.json')]; print('json ok')"

# 3. No emojis, no bash fences, no invalid 'component list' in docs
#    (use ripgrep or your editor's search across docs/)
```

A PR should: keep the house style above, pass the three checks, update `CHANGELOG.md`, and — if it adds/edits a lab — keep the reading-chain pointers consistent. Document anything you could not verify (e.g. live Azure/agent runs).

---

© 2026 Ramkumar J Dhamodharan · REDIVAC · MIT Licensed
