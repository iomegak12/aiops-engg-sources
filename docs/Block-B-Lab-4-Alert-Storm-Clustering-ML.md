# Block B · Lab 4 — Alert-Storm Clustering (ML Noise Reduction)
## AIOps Engineering: Building Intelligent Operations at Scale

> **Block B · Lab 4 — Alert-Storm Clustering (ML)**. Sibling lab in this block: Lab 3 — Event Correlation & Noise Reduction (rule-based). Reuses Lab 3's storm data. Heaviest ML lab in the course. Part of the AIOps Engineering hands-on track (Blocks A–G).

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

**Shells & tooling:** all shell commands are **PowerShell Core (`pwsh`)** — they run identically on Windows, macOS, and Linux. The lab body is Python (notebook); queries are KQL.

**Delivery model:** 24 h = 2 h lecture (single block, Day 1) + 22 h hands-on, run as 6 days × 4 h. Default region: **Central India** (`centralindia`).

---

# Lab L4 · Alert-Storm Clustering (ML Noise Reduction)
**Module 3 (advanced) · Block B · 100 min · Advanced**

**[PRE-CLASS]** **setup**
- This is the **most ML-heavy lab**. Confirm participants have the Python lab venv with `scikit-learn`, `hdbscan`, `numpy`, `pandas`, `azure-monitor-query`, `azure-identity`, and `azure-ai-inference` (or `openai`) installed — plus the Lab 1 deps (`azure-monitor-opentelemetry`, `python-dotenv`) so `storm.py` runs. Add a verification cell at the top of the notebook. The notebook authenticates to the workspace with `DefaultAzureCredential` (run `az login` first).
- Requires an **embedding model deployment** in Azure AI Foundry / Azure OpenAI (e.g., `text-embedding-3-small`). Provision and share the endpoint + deployment name **before** class — model deployment can take time and is the #1 cause of a stalled start.
- Uses the same storm `storm.py` emits into Application Insights `traces` (Lab 3), but this lab **regenerates the storm itself in Step 0**, so a participant returning a day later with nothing cached is fine. Have a **second, unseen storm** ready (`storm.py --incident cache-eviction --count 150`) for the "run it again and watch it improve" moment in Step 6.
- Provide the lab as an **Azure ML notebook** (or local Jupyter) — `alert_clustering.ipynb` skeleton in Appendix A.
- Dry-run end to end; note the embedding-call time for ~120 alerts so your pacing accounts for it.

**[INSTRUCTOR]** **Timebox (100 min):** Brief 0:00–0:08 · Featurize 0:08–0:30 · Cluster 0:30–0:55 · Score 0:55–1:10 · Feedback loop 1:10–1:30 · Agentic summary + wrap 1:30–1:40.

---

### Objectives
By the end, participants can: turn raw alerts into **feature vectors** (text embeddings + structured features); **cluster** a storm into distinct incidents with HDBSCAN (no preset K); **measure** noise reduction against ground truth; apply an **operator feedback loop** that tunes the clustering; and optionally attach a **Microsoft Agent Framework** agent that names each cluster and proposes a suppression rule.

**[INSTRUCTOR]** Anchor against L3 immediately: *"Yesterday's rules collapsed a storm you'd seen before. Today we cluster a storm the system has **never** seen — no rule written for it — and it still finds the incidents. That's the leap from rule-based to learned noise reduction."*

---

### Scenario
**[PARTICIPANT]** A new failure mode hits OrderService — one nobody wrote a correlation rule for. The on-call sees another wall of alerts. Instead of authoring rules under pressure, you'll let the data group itself: embed each alert, cluster by combined similarity, and surface a handful of incidents. Then an operator correction makes the **next** storm cleaner.

---

### Architecture / flow

```mermaid
flowchart TD
    SRC["Lab 3 storm in traces / AppTraces<br/>+ unseen storm"] --> FE["Featurize<br/>embedding(text) + structured fields"]
    FE --> DIST["Weighted distance<br/>semantic + temporal + topological"]
    DIST --> CL["HDBSCAN<br/>no preset K · strays = noise"]
    CL --> COL["Collapse → 1 signal/cluster"]
    COL --> SCORE["Score<br/>noise-reduction % · precision/recall"]
    COL --> AGENT["MAF agent (optional)<br/>name · summarize · propose rule"]
    SCORE --> OPS["Operator review"]
    OPS -->|"merge / benign / suppress"| TUNE["Tune weights + threshold"]
    TUNE -. next storm .-> DIST
```

**[INSTRUCTOR]** Point at stages DIST→CL: *"This is where the ML actually lives. The distance function defines what 'similar' means; HDBSCAN decides how many incidents are hiding without you telling it a number. Everything else is plumbing."*

---

### Step 0 · Environment bootstrap (run this every session)

**[PARTICIPANT]** This lab is **self-contained**. This step re-derives your workspace ID and embedding-model settings in a fresh shell, rewrites `.env`, and **regenerates the storm itself** so a participant returning a day later with nothing cached is fine. The storm from Lab 3 lands in Application Insights `traces` (which, because App Insights is workspace-based, is also queryable as `AppTraces` in the Log Analytics workspace — that's what the notebook reads via `azure-monitor-query`). Run this before opening the notebook (the notebook reads these environment variables).

```powershell
$RG     = "rg-aiops-lab"
$env:PYTHONPATH = "$PWD/scripts"   # run Python from the repo root
$CONN   = az monitor app-insights component show          -g $RG --query "[0].connectionString" -o tsv
$LAW_ID = az monitor log-analytics workspace list         -g $RG --query "[0].customerId"        -o tsv
"APPLICATIONINSIGHTS_CONNECTION_STRING=$CONN" | Out-File -FilePath .env -Encoding utf8
$env:LAW_ID = $LAW_ID                                       # notebook reads this to load the storm

# Embedding model (from your Azure AI Foundry / Azure OpenAI deployment)
$env:EMBED_ENDPOINT = "<https://<your-foundry>.openai.azure.com>"
$env:EMBED_KEY      = "<key>"
$env:EMBED_DEPLOY   = "text-embedding-3-small"

# (Re)generate the storm so this lab never depends on Lab 3 still having data:
python scripts/storm.py --incident db-failover --count 120          # storm.py is the same file from Lab 3 Appendix A
Write-Host "Bootstrap OK. LAW_ID=$LAW_ID"
```

**[CHECKPOINT]** **0:** `$LAW_ID` prints a GUID, `$env:EMBED_ENDPOINT` / `$env:EMBED_DEPLOY` are set, and `storm.py` reports `Emitted 120 alerts`.

**[TIP]** Verify the storm is present before featurizing (allow 2–5 min for ingestion) — in **Application Insights → Logs**:
```kusto
traces
| where timestamp > ago(20m) and tostring(customDimensions.signal_type) == "alert_storm"
| summarize count() by tostring(customDimensions.alert_service)
```
If it returns nothing, wait for ingestion or re-run the `storm.py` line above.

---

### Step 1 · Pull and featurize the storm

**[PARTICIPANT]** First load the storm from the workspace into a DataFrame (via `azure-monitor-query`), pulling the alert fields out of `customDimensions` into clean columns. Then build features.
```python
import os, numpy as np, pandas as pd
from azure.identity import DefaultAzureCredential
from azure.monitor.query import LogsQueryClient

# --- Load: storm alerts from AppTraces -> DataFrame[TimeGenerated, Service, Severity, AlertName, Resource, Incident]
kql = """
AppTraces
| where TimeGenerated > ago(30m) and tostring(Properties.signal_type) == "alert_storm"
| project TimeGenerated,
          Service   = tostring(Properties.alert_service),
          Severity  = tostring(Properties.alert_severity),
          AlertName = tostring(Properties.alert_name),
          Resource  = tostring(Properties.alert_resource),
          Incident  = tostring(Properties.incident_id)
"""
client = LogsQueryClient(DefaultAzureCredential())
resp   = client.query_workspace(os.environ["LAW_ID"], kql, timespan=None)
alerts = pd.DataFrame(resp.tables[0].rows, columns=resp.tables[0].columns)
alerts["TimeGenerated"] = pd.to_datetime(alerts["TimeGenerated"])

# 1) Semantic feature: embed the alert text
from azure.ai.inference import EmbeddingsClient
from azure.core.credentials import AzureKeyCredential
emb = EmbeddingsClient(endpoint=os.environ["EMBED_ENDPOINT"],
                       credential=AzureKeyCredential(os.environ["EMBED_KEY"]))
texts = (alerts["AlertName"] + " on " + alerts["Resource"]).tolist()
vecs  = np.array([d.embedding for d in emb.embed(input=texts,
                                                 model=os.environ["EMBED_DEPLOY"]).data])

# 2) Structured features (scaled)
t0 = alerts["TimeGenerated"].min()
alerts["t_rel"]  = (alerts["TimeGenerated"] - t0).dt.total_seconds()
svc_idx          = {s:i for i,s in enumerate(alerts["Service"].unique())}
alerts["svc_id"] = alerts["Service"].map(svc_idx)
```
**[TIP]** In the Log Analytics workspace the App Insights `traces` table is named `AppTraces`, and `customDimensions` is named `Properties` — that's why the KQL above uses `AppTraces` / `Properties`. (In the App Insights **Logs** blade the same data is `traces` / `customDimensions`.)

**[CHECKPOINT]** **1:** `vecs.shape` is `(n_alerts, embedding_dim)` (e.g., `(120, 1536)`), and `alerts` has `t_rel` and `svc_id` columns.

**[INSTRUCTOR]** *"Embeddings let 'CPU > 90%' and 'processor saturation' land near each other — something string-match dedup in L3 could never do. That semantic closeness is the upgrade."*

**[TASK]** why embed the **text** at all — why not cluster on service + severity + time alone?

**[ANSWER]** structured fields capture *where/when/how-bad* but not *what the alert means*. Two alerts with different services and timing can describe the same failure ("connection pool exhausted" vs "no available DB connections"); embeddings catch that semantic identity. Conversely, identical structured fields can describe unrelated issues. Text embeddings add the meaning axis that structured features miss — and real alert corpora are mostly free text.

---

### Step 2 · Build the weighted distance

**[PARTICIPANT]** Combine three notions of "close": semantic (embedding cosine), temporal (time gap), topological (same dependency root). Normalize each to [0,1] and blend with tunable weights.
```python
from sklearn.preprocessing import minmax_scale
from sklearn.metrics.pairwise import cosine_distances

W = {"semantic": 0.6, "temporal": 0.25, "topo": 0.15}   # tunable in Step 5

D_sem  = cosine_distances(vecs)                                  # 0..2 -> scale below
t      = alerts["t_rel"].to_numpy()
D_time = np.abs(t[:,None] - t[None,:]); D_time = D_time / D_time.max()
# topo: distance 0 if same upstream root, else 1  (api/cache/queue all -> db)
root   = alerts["Service"].map(lambda s: "db").to_numpy()        # demo: shared root
D_topo = (root[:,None] != root[None,:]).astype(float)

D = (W["semantic"] * minmax_scale(D_sem.ravel()).reshape(D_sem.shape)
     + W["temporal"] * D_time
     + W["topo"] * D_topo)
```

**[CHECKPOINT]** **2:** `D` is a square `(n, n)` distance matrix with zeros on the diagonal.

**[INSTRUCTOR]** *"The weights are a policy choice: weight semantics high and you group by meaning; weight time high and you group by 'happened together.' There's no universally right blend — which is exactly why Step 5 lets operators tune it."*

---

### Step 3 · Cluster with HDBSCAN

**[PARTICIPANT]** Cluster on the precomputed distance matrix — no need to guess the number of incidents.
```python
import hdbscan
clusterer = hdbscan.HDBSCAN(metric="precomputed", min_cluster_size=3,
                            cluster_selection_epsilon=0.0)
labels = clusterer.fit_predict(D.astype("float64"))
alerts["cluster"] = labels                       # -1 = noise/outlier
print(pd.Series(labels).value_counts())
```

**[CHECKPOINT]** **3:** ~120 alerts collapse to a small number of clusters (typically 1–4 for the db-failover storm), plus some `-1` outliers.

**[INSTRUCTOR]** Two things to land: *"First — we never told it 'find 1 incident.' HDBSCAN found the natural grouping. Second — the `-1` label is a feature: density clustering **refuses** to force stray alerts into a cluster, which is honest. K-means can't do either."*

**[TASK]** with `min_cluster_size=3`, what happens to a genuine but tiny 2-alert incident? Is that good or bad?

**[ANSWER]** it gets labeled `-1` (noise) because it's below the minimum cluster size, so a real small incident could be missed. It's a precision/recall tradeoff: larger `min_cluster_size` = cleaner clusters but more missed small incidents; smaller = catches small incidents but admits more spurious micro-clusters. For alert storms you usually want it low (2–3) and rely on the operator loop to merge/split. Good teaching point: every hyperparameter is an operational risk decision.

---

### Step 4 · Collapse and score

**[PARTICIPANT]** Reduce each cluster to one signal, then measure against ground truth (`Incident` is the true label `storm.py` stamped as `incident_id`).
```python
signals = (alerts[alerts.cluster != -1]
           .groupby("cluster")
           .agg(alerts=("AlertName","size"),
                services=("Service", lambda s: sorted(set(s))),
                root=("Service", lambda s: alerts.loc[s.index, "TimeGenerated"].idxmin()),
                started=("TimeGenerated","min")))

raw, out = len(alerts), len(signals)
noise_reduction = round(100 * (1 - out/raw), 1)

from sklearn.metrics import adjusted_rand_score
ari = adjusted_rand_score(alerts["Incident"], alerts["cluster"])
print(f"raw={raw} signals={out} noise_reduction={noise_reduction}%  ARI={ari:.2f}")
```

**[CHECKPOINT]** **4:** `noise_reduction` is high (often >95% for the single-root storm) and `ARI` is close to 1.0 (clusters match true incidents).

**[INSTRUCTOR]** *"Two numbers leadership cares about: how much noise you removed, and whether the clusters were **right** (ARI vs. ground truth). A high noise-reduction with low ARI means you merged unrelated incidents — worse than the noise."*

---

### Step 5 · Operator feedback loop

**[PARTICIPANT]** Apply a correction and re-cluster — the part most teams never build.
```python
# Operator says: "these two clusters are actually one incident" -> merge
# Implement as a must-link constraint by shrinking their inter-distance, then refit:
def apply_must_link(D, idx_a, idx_b, pull=0.0):
    D[np.ix_(idx_a, idx_b)] = pull
    D[np.ix_(idx_b, idx_a)] = pull
    return D

# Operator says: "this cluster is benign" -> learn a suppression candidate
benign_signature = signals.loc[benign_cluster, ["services"]].to_dict()
suppression_rules.append(benign_signature)        # auto-applied to future storms
```

**[CHECKPOINT]** **5:** after a merge correction, re-running Step 3 yields the operator-intended grouping; a benign cluster produces a stored suppression candidate.

**[INSTRUCTOR]** *"Two outputs from one human action: better clustering **now** (the merge) and a standing rule for **later** (the suppression candidate). That's how the system compounds — every storm makes the next one cleaner."*

---

### Step 6 · Prove it learns (second, unseen storm)

**[PARTICIPANT]** First emit a **new, unseen** storm (different incident type) from a terminal:
```powershell
python scripts/storm.py --incident cache-eviction --count 150
```
Then, in the notebook, reload just that incident from `AppTraces` and run the **same** trained pipeline (tuned weights + suppression candidates from Step 5) without touching the code:
```python
def load_incident(incident_id, minutes=20):
    kql = f"""
    AppTraces
    | where TimeGenerated > ago({minutes}m)
        and tostring(Properties.signal_type) == "alert_storm"
        and tostring(Properties.incident_id) == "{incident_id}"
    | project TimeGenerated,
              Service=tostring(Properties.alert_service), Severity=tostring(Properties.alert_severity),
              AlertName=tostring(Properties.alert_name), Resource=tostring(Properties.alert_resource),
              Incident=tostring(Properties.incident_id)
    """
    r = client.query_workspace(os.environ["LAW_ID"], kql, timespan=None)
    df = pd.DataFrame(r.tables[0].rows, columns=r.tables[0].columns)
    df["TimeGenerated"] = pd.to_datetime(df["TimeGenerated"])
    return df

storm2 = load_incident("cache-eviction")         # unseen incident type
# featurize -> distance (tuned weights) -> apply suppression candidates -> HDBSCAN -> score
nr2 = score(run_pipeline(storm2))
print(f"second storm noise_reduction={nr2}%")
```
**[TIP]** `run_pipeline` / `score` are the functions you factored out of Steps 1–4 (the Appendix A skeleton lists them as reusable cells) — the point is to call them unchanged on the new storm.

**[CHECKPOINT]** **6:** the second storm is grouped correctly **despite no rule being written for it**, and benign-signature suppression fires automatically.

**[INSTRUCTOR]** This is the lab's emotional peak — let it land: *"No one wrote a rule for 'cache-eviction.' The system handled it anyway, and applied what it learned from the last storm. That's the difference between automation and intelligence."*

---

### Step 7 · (Optional) Agentic summary — Microsoft Agent Framework

**[PARTICIPANT]** Attach a small agent that turns each cluster into a human incident and a proposed action.
```python
from agent_framework import ChatAgent
from agent_framework.azure import AzureOpenAIChatClient

agent = ChatAgent(
    chat_client=AzureOpenAIChatClient(endpoint=EP, deployment_name=CHAT_DEPLOY),
    instructions=("You are an incident summarizer. Given a cluster of alerts, "
                  "produce: a one-line incident title, the likely root service, "
                  "the blast radius, and a proposed suppression rule. Be terse."))

for cid, sig in signals.iterrows():
    print(agent.run(f"Cluster {cid}: {sig.to_dict()}").text)
```

**[CHECKPOINT]** **7:** the agent emits a named incident + proposed rule per cluster — the bridge from ML output to the agentic labs in Block C.

**[INSTRUCTOR]** *"This is where Block B hands off to Block C. The clusters are the *what*; the agent turns them into the *so what* and the *now what* — exactly the RCA and remediation we automate next."*

---

### Expected end state
**[PARTICIPANT]** A notebook that featurizes alerts (embeddings + structured), clusters a storm with HDBSCAN, scores noise reduction and ARI against ground truth, applies an operator correction that improves a second unseen storm, and (optionally) summarizes clusters with a MAF agent.

---

### Troubleshooting
| Symptom | Cause | Fix |
|---------|-------|-----|
| Embedding call fails/401 | Endpoint/key/deployment wrong | Verify `$env:EMBED_ENDPOINT` / `$env:EMBED_KEY` / `$env:EMBED_DEPLOY`; check network egress |
| `alerts` DataFrame empty | Storm data missing in this workspace | Re-run Step 0's `storm.py` regenerate line; confirm `$env:LAW_ID` |
| Everything in one giant cluster | `semantic` weight too high or epsilon too large | Lower semantic weight; set `cluster_selection_epsilon=0` |
| Everything is `-1` (noise) | `min_cluster_size` too high or distances too large | Lower `min_cluster_size`; re-check distance normalization |
| Low ARI despite high noise-reduction | Merged distinct incidents | Increase temporal/topo weight; inspect merged clusters |
| `hdbscan` import error | Package/ABI mismatch | Reinstall `hdbscan` matching the venv's numpy |

---

### [STRETCH] goals
**[PARTICIPANT]**
1. Add a **UMAP** 2-D projection of the embeddings colored by cluster — a vivid visual of the storm separating into incidents.
2. Replace the binary topo distance with **true hop distance** on a small dependency graph (api→db = 1, probe→api→db = 2).
3. Persist suppression candidates to a small store and **auto-apply** them in L3's rule-based pipeline — closing the ML→rules loop.
4. Track **MTTA proxy**: time from storm onset to first emitted signal, before vs. after tuning.

**[ANSWER]** (task 1 sketch):
```python
import umap, matplotlib.pyplot as plt
xy = umap.UMAP(metric="precomputed").fit_transform(D)
plt.scatter(xy[:,0], xy[:,1], c=alerts["cluster"], cmap="tab10"); plt.show()
```

---

### Self-check
**[PARTICIPANT]** 1. Why use embeddings instead of string matching for alert text? 2. What does an HDBSCAN label of `-1` mean, and why is it valuable? 3. Name the three components of the weighted distance and what each captures. 4. Why measure ARI alongside noise-reduction %? 5. What two things does a single operator correction produce?

**[ANSWER]** (1) Embeddings capture semantic meaning, so differently-worded alerts describing the same failure cluster together; string matching can't. (2) `-1` = outlier/noise — HDBSCAN's refusal to force a stray alert into a cluster, which is honest and prevents false grouping. (3) Semantic (cosine distance of text embeddings = meaning), temporal (time gap = happened-together), topological (shared dependency root = same blast radius). (4) Noise-reduction alone can be gamed by merging everything; ARI checks the clusters actually match real incidents, so you measure *correctness*, not just *compression*. (5) Better clustering now (e.g., a merge constraint) and a standing suppression/merge rule applied to future storms.

---

### Wrap-up & transition
**[INSTRUCTOR]** *"You moved from hand-written rules (L3) to a system that **learns** the noise — clusters unseen storms, scores itself against truth, and improves with every operator correction. **Keep your notebook and tuned weights.** Next, in **L4b**, you'll rank those incidents by blast radius and business impact; in **L4c** you'll scope each to the services that move together; and only then does Block C take over (**L5**), where an RCA agent reasons across that tight candidate set to find **why** — and a team of agents does it together."*
**[PARTICIPANT]** **Do not delete resources.**

---

### Appendix A — `alert_clustering.ipynb` (skeleton cells)
```text
[1] Setup & verify:  import sklearn, hdbscan, numpy, pandas, azure.ai.inference,
                     azure.monitor.query  (+ print versions)
[2] Load storm from AppTraces (azure-monitor-query, query_workspace) -> DataFrame
                     [Service, Severity, AlertName, Resource, Incident, TimeGenerated]
[3] Step 1  Featurize (embeddings + structured)        -> define featurize(df)
[4] Step 2  Weighted distance matrix                    -> define distance(vecs, df, W)
[5] Step 3  HDBSCAN fit_predict
[6] Step 4  Collapse + score (noise-reduction %, ARI)   -> define run_pipeline(df), score(df)
[7] Step 5  Operator feedback (merge / benign -> suppression candidate)
[8] Step 6  Second unseen storm (storm.py --incident cache-eviction) -> reload -> re-score
[9] Step 7  (optional) MAF agent summary per cluster
```

### Appendix B — Cleanup
```powershell
# Stop/deallocate the Azure ML compute instance when done to avoid charges:
az ml compute stop -n <compute-instance> -g rg-aiops-lab --workspace-name <aml-ws>
```
