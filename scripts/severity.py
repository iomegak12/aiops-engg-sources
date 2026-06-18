#!/usr/bin/env python
"""
severity.py - auto severity scoring & prioritization for concurrent incidents (Lab 4b spine).

Self-contained: it reads the alert storms Lab 3/4 emit (via storm.py) back from the
Log Analytics workspace, plus two local JSON assets (topology.json, business_impact.json).
It ranks the live incident queue by a PRIORITY SCORE so the L5 RCA agent works the
highest-priority incident first, and feeds the L11 risk gate (guardrails.risk_tier).

    PRIORITY SCORE = severity_weight  x  blast_radius  x  business_impact

where
    severity_weight  Sev1=1.0, Sev2=0.6, Sev3=0.3 (worse severity -> larger weight)
    blast_radius     count of services transitively DOWNSTREAM-dependent on the root
                     (from topology.json's depends_on edges)
    business_impact  per-service weight from business_impact.json

Labs 11+ reuse this with:  from severity import rank_incidents, blast_radius

Environment (set by each lab's Step 0 bootstrap; run `az login` first):
    LAW_ID            Log Analytics workspace customer id (GUID)
"""
import json
import os

from azure.identity import DefaultAzureCredential
from azure.monitor.query import LogsQueryClient

TOPO = json.load(open("data/topology.json"))                  # {"api": {"depends_on": ["db","cache"]}, ...}
IMPACT = json.load(open("data/business_impact.json"))         # {"db": 1.0, "api": 0.9, ...}
_logs = LogsQueryClient(DefaultAzureCredential())
_WS = os.environ.get("LAW_ID", "")

# Sev1 is worst. The storm stamps numeric severities ("1","2","3") in customDimensions.
SEV_WEIGHT = {1: 1.0, 2: 0.6, 3: 0.3}


def _run_kql(kql: str) -> list[dict]:
    r = _logs.query_workspace(_WS, kql, timespan=None)
    t = r.tables[0]
    return [dict(zip(t.columns, row)) for row in t.rows]


def blast_radius(root: str) -> int:
    """Count services transitively DOWNSTREAM-dependent on `root`.

    topology.json stores upstream edges (a "depends_on" b means a is downstream of b).
    So the blast radius of a root is every service whose dependency chain transitively
    includes the root. We resolve the transitive closure of depends_on, then count the
    services (other than the root) that reach the root through it.
    """
    def reaches(service: str, target: str, seen: set) -> bool:
        if service in seen:
            return False
        seen.add(service)
        for dep in TOPO.get(service, {}).get("depends_on", []):
            if dep == target or reaches(dep, target, seen):
                return True
        return False

    return sum(1 for svc in TOPO if svc != root and reaches(svc, root, set()))


def sev_weight(worst_sev: int) -> float:
    """Map a numeric worst severity (1/2/3) to its scoring weight; unknown -> Sev3 floor."""
    return SEV_WEIGHT.get(int(worst_sev), SEV_WEIGHT[3])


def get_incidents() -> list[dict]:
    """Return one row per live incident_id from the workspace: root service
    (earliest-firing), worst severity, and the set of affected services.

    Reads the storm Lab 3/4 emitted; in the workspace the App Insights `traces`
    table is `AppTraces` and `customDimensions` is `Properties`.
    """
    kql = """
    let Alerts = AppTraces
        | where TimeGenerated > ago(30m) and tostring(Properties.signal_type) == "alert_storm"
        | extend Service  = tostring(Properties.alert_service),
                 Severity  = toint(Properties.alert_severity),
                 Incident  = tostring(Properties.incident_id),
                 TimeGenerated = TimeGenerated;
    Alerts
    | summarize
        root_service = arg_min(TimeGenerated, Service),
        worst_sev    = min(Severity),
        services     = make_set(Service),
        alerts       = count(),
        started      = min(TimeGenerated)
      by incident = Incident
    | order by started asc
    """
    return _run_kql(kql)


def rank_incidents() -> list[dict]:
    """Pull the live incident queue and rank it by PRIORITY SCORE, score-descending."""
    ranked = []
    for inc in get_incidents():
        root = inc["root_service"]
        radius = blast_radius(root)
        impact = IMPACT.get(root, 0.1)               # unknown service -> small floor weight
        weight = sev_weight(inc["worst_sev"])
        # blast_radius can be 0 for a leaf root; +1 so a real incident never scores 0.
        score = round(weight * (radius + 1) * impact, 3)
        ranked.append({
            "incident":       inc["incident"],
            "root_service":   root,
            "worst_sev":      int(inc["worst_sev"]),
            "blast_radius":   radius,
            "business_impact": impact,
            "sev_weight":     weight,
            "priority_score": score,
            "alerts":         inc.get("alerts"),
        })
    ranked.sort(key=lambda x: x["priority_score"], reverse=True)
    return ranked


def main():
    queue = rank_incidents()
    print(f"Ranked on-call queue ({len(queue)} incidents, score-desc):")
    for rank, inc in enumerate(queue, start=1):
        print(
            f"  #{rank}  score={inc['priority_score']:<6} "
            f"incident={inc['incident']:<16} root={inc['root_service']:<6} "
            f"sev={inc['worst_sev']} blast={inc['blast_radius']} "
            f"impact={inc['business_impact']}"
        )


if __name__ == "__main__":
    main()
