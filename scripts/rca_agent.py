#!/usr/bin/env python
"""
rca_agent.py - single-agent RCA over OrderService telemetry (Lab 5 spine).

Self-contained: it reads the alert storm Lab 3 emits (via storm.py) from the
Log Analytics workspace and two local JSON assets (topology.json, changes.json).
Labs 6-8 reuse these tools with:  from rca_agent import (
    detect_anomalies, get_topology, get_recent_errors, get_recent_changes, build_rca_agent)

Environment (set by each lab's Step 0 bootstrap; run `az login` first):
    LAW_ID            Log Analytics workspace customer id (GUID)
    FOUNDRY_ENDPOINT  Azure OpenAI / Foundry endpoint
    CHAT_DEPLOY       chat deployment name (must support function calling)
    FOUNDRY_KEY       api key for the deployment
"""
import json
import os

from azure.identity import DefaultAzureCredential
from azure.monitor.query import LogsQueryClient

TOPO = json.load(open("data/topology.json"))           # service dependency map
CHANGES = json.load(open("data/changes.json"))         # simulated change feed
_logs = LogsQueryClient(DefaultAzureCredential())
_WS = os.environ.get("LAW_ID", "")


def _run_kql(kql: str) -> list[dict]:
    r = _logs.query_workspace(_WS, kql, timespan=None)
    t = r.tables[0]
    return [dict(zip(t.columns, row)) for row in t.rows]


def detect_anomalies(metric: str = "alert_volume") -> list[dict]:
    """Return services with anomalous recent alert volume, ranked by anomaly score.
    Uses the KQL pre-built detector series_decompose_anomalies over the alert storm."""
    kql = """
    let s = AppTraces
        | where TimeGenerated > ago(20m) and tostring(Properties.signal_type) == "alert_storm"
        | make-series n = count() default=0 on TimeGenerated from ago(20m) to now() step 10s
            by service = tostring(Properties.alert_service);
    s
    | extend (anomalies, score, baseline) = series_decompose_anomalies(n, 1.5)
    | mv-expand TimeGenerated to typeof(datetime), n to typeof(double),
                anomalies to typeof(double), score to typeof(double)
    | where anomalies > 0
    | summarize score = round(max(score), 2) by service
    | order by score desc
    """
    return _run_kql(kql)


def get_topology(service: str) -> dict:
    """Return the upstream dependencies (depends_on) and tier of a service."""
    return TOPO.get(service, {})


def get_recent_errors(service: str) -> list[dict]:
    """Return recent alert/error messages for a service from the telemetry store."""
    kql = f"""
    AppTraces
    | where TimeGenerated > ago(20m) and tostring(Properties.signal_type) == "alert_storm"
        and tostring(Properties.alert_service) == "{service}"
    | project TimeGenerated, alert = Message, severity = tostring(Properties.alert_severity)
    | order by TimeGenerated asc
    | take 5
    """
    return _run_kql(kql)


def get_recent_changes(service: str) -> list[dict]:
    """Return recent deployments or config changes for a service (change feed)."""
    return [c for c in CHANGES if c["service"] == service]


def build_rca_agent(tools=None, name="rca-agent", extra_instructions=""):
    """Build the Foundry RCA agent. Imported here so Labs 6-8 can reuse it.
    Kept inside a function so importing the tools above never requires agent-framework."""
    from agent_framework import ChatAgent
    from agent_framework.azure import AzureOpenAIChatClient

    base_tools = [detect_anomalies, get_topology, get_recent_errors, get_recent_changes]
    return ChatAgent(
        chat_client=AzureOpenAIChatClient(
            endpoint=os.environ["FOUNDRY_ENDPOINT"],
            deployment_name=os.environ["CHAT_DEPLOY"],
            api_key=os.environ["FOUNDRY_KEY"]),
        name=name,
        instructions=(
            "You are an SRE root-cause analysis agent. Given an anomalous service, "
            "investigate by walking its dependency topology and checking each dependency's "
            "recent errors and changes. Identify the SINGLE most likely root-cause service. "
            "You MUST cite the tool evidence you used. If evidence is weak, say so. "
            "Stop once you have a probable root cause. " + extra_instructions),
        tools=tools if tools is not None else base_tools,
    )


if __name__ == "__main__":
    import asyncio

    async def main():
        agent = build_rca_agent()
        result = await agent.run(
            "Latency on the 'api' service is anomalous. Find the root cause.")
        print(result.text)

    asyncio.run(main())
