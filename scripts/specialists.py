"""specialists.py — simulated specialist tools backed by incident_complex.json (Lab 7).

These stand in for real Azure Resource Graph / NSG / connectivity probes. Imported by
the multi-agent orchestration alongside the base tools in rca_agent.py.
"""
import json

_INC = json.load(open("data/incident_complex.json"))
_F = _INC["facts"]


def check_db_health(service: str = "db") -> dict:
    """Return DB health and reachability for the incident under investigation."""
    return {"service": service, "health": _F["db_health"], "reachability": _F["db_reachability"]}


def check_connectivity(src: str, dst: str = "db") -> dict:
    """Check network reachability from src to dst across subnets."""
    reachable = "UNREACHABLE" not in _F["db_reachability"].upper()
    return {"from": src, "to": dst, "reachable": reachable, "detail": _F["db_reachability"]}


def get_nsg_rules(subnet: str = "db-subnet") -> list[dict]:
    """Return recent NSG rule changes affecting a subnet."""
    return [{"subnet": subnet, "change": _F["nsg_change"]}]


def get_resource_metrics(service: str) -> dict:
    """Return compute/memory/disk/node health for a service."""
    return {"service": service, "infra": _F["infra"]}
