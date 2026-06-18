"""topology_server.py — minimal MCP server exposing topology tools (Lab 8, simulated)."""
import json
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("topology-server")
_TOPO = json.load(open("data/topology.json"))    # reuses the Lab 5 topology asset


@mcp.tool()
def get_dependencies(service: str) -> dict:
    """Return the dependency record for a service from the topology store."""
    return _TOPO.get(service, {})


@mcp.tool()
def update_topology(service: str, depends_on: list[str]) -> dict:
    """Update a service's dependencies in the topology store (SIMULATED, in-memory)."""
    tier = _TOPO.get(service, {}).get("tier", "unknown")
    _TOPO[service] = {"depends_on": depends_on, "tier": tier}
    return _TOPO[service]


if __name__ == "__main__":
    mcp.run()
