"""ticket_server.py — minimal MCP server exposing ticketing tools (Lab 8, simulated)."""
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("ticket-server")
_TICKETS = {}
_SEQ = {"n": 1000}


@mcp.tool()
def create_ticket(title: str, severity: str = "Sev2") -> dict:
    """Open an incident ticket (SIMULATED). Returns the new ticket id."""
    _SEQ["n"] += 1
    tid = f"INC-{_SEQ['n']}"
    _TICKETS[tid] = {"id": tid, "title": title, "severity": severity, "status": "open"}
    return _TICKETS[tid]


@mcp.tool()
def update_ticket(ticket_id: str, status: str, note: str = "") -> dict:
    """Update an existing ticket's status/note (SIMULATED)."""
    t = _TICKETS.get(ticket_id, {"id": ticket_id})
    t.update(status=status, note=note)
    _TICKETS[ticket_id] = t
    return t


if __name__ == "__main__":
    mcp.run()
