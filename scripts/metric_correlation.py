#!/usr/bin/env python
"""
metric_correlation.py - blast-radius scoping via metric co-variation (Lab 4c).

Self-contained: it reads the alert storm Lab 3 emits (via storm.py) back from the
Log Analytics workspace and computes pairwise Pearson correlation over each
service's per-10s alert-volume series. Services that move together belong to one
incident family; the correlated set IS the blast radius.

Exposed as a tool for the Lab 5 RCA agent (realizes L5 stretch goal #2):
    from metric_correlation import get_metric_correlation
    agent = build_rca_agent(tools=[detect_anomalies, get_topology,
                                   get_recent_errors, get_recent_changes,
                                   get_metric_correlation])

Environment (set by each lab's Step 0 bootstrap; run `az login` first):
    LAW_ID   Log Analytics workspace customer id (GUID)
"""
import os

from azure.identity import DefaultAzureCredential
from azure.monitor.query import LogsQueryClient

_logs = LogsQueryClient(DefaultAzureCredential())
_WS = os.environ.get("LAW_ID", "")


def _run_kql(kql: str) -> list[dict]:
    r = _logs.query_workspace(_WS, kql, timespan=None)
    t = r.tables[0]
    return [dict(zip(t.columns, row)) for row in t.rows]


def get_metric_correlation(service: str, threshold: float = 0.7) -> list[dict]:
    """Return services whose alert-volume series co-varies with `service`.

    Builds a per-service alert-volume time series (count per 10s) from the storm,
    then computes series_pearson_correlation between `service` and every other
    service. Returns the peers with correlation >= threshold, ranked descending --
    that correlated set is the blast radius the RCA agent should reason over.
    """
    kql = f"""
    let series = AppTraces
        | where TimeGenerated > ago(20m) and tostring(Properties.signal_type) == "alert_storm"
        | make-series n = count() default=0 on TimeGenerated from ago(20m) to now() step 10s
            by service = tostring(Properties.alert_service);
    let target = toscalar(series | where service == "{service}" | project n);
    series
    | where service != "{service}"
    | extend corr = series_pearson_correlation(target, n)
    | where corr >= {threshold}
    | project peer = service, corr = round(corr, 3)
    | order by corr desc
    """
    return _run_kql(kql)


if __name__ == "__main__":
    for row in get_metric_correlation("api"):
        print(row)
