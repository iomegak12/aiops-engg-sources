"""runbook_server.py — minimal MCP server exposing runbook tools (Lab 8, simulated)."""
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
    if "db" in symptom.lower() or "failover" in symptom.lower():
        return RUNBOOKS["RB-014"]
    return {}


@mcp.tool()
def execute_step(runbook_id: str, step_index: int) -> dict:
    """Execute a single runbook step (SIMULATED — returns the outcome, touches nothing real)."""
    step = RUNBOOKS[runbook_id]["steps"][step_index]
    return {"runbook": runbook_id, "step": step, "status": "completed (simulated)"}


if __name__ == "__main__":
    mcp.run()        # stdio transport by default
