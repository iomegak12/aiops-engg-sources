#!/usr/bin/env python
"""
storm.py - emit a correlated alert storm into Application Insights.

Self-contained: needs only APPLICATIONINSIGHTS_CONNECTION_STRING (in .env, written
by Lab 1 Step 1). No Data Collection Rule, custom table, or extra Azure setup.

Each synthetic alert is emitted as one OpenTelemetry log record via the same
azure-monitor-opentelemetry distro the app uses. The records land in the
Application Insights `traces` table, with the alert fields under customDimensions.
Emission is spread over a short real-time window so the time-bucket correlation in
the lab queries has texture (OTel stamps each record with its real emission time).

Usage:
    python storm.py --incident db-failover    --count 120
    python storm.py --incident cache-eviction --count 150 --window 60
"""
import argparse
import logging
import random
import time

from dotenv import load_dotenv
from azure.monitor.opentelemetry import configure_azure_monitor
from opentelemetry import _logs

load_dotenv()              # reads APPLICATIONINSIGHTS_CONNECTION_STRING from .env
configure_azure_monitor()

logger = logging.getLogger("alert_storm")
logger.setLevel(logging.INFO)

# severity per service tier (Sev1 = worst)
SEVERITY = {"db": "1", "api": "2", "cache": "2", "queue": "3", "probe": "2"}

# each named storm starts from one root service: (service, root alert text, resource)
ROOTS = {
    "db-failover":    ("db",    "DB failover initiated", "sql-order-01"),
    "cache-eviction": ("cache", "Cache mass eviction",   "redis-order-01"),
}


def emit_alert(service, alert_name, resource, incident):
    """Emit one alert as a structured log record -> App Insights `traces`."""
    logger.info(alert_name, extra={
        "signal_type":    "alert_storm",
        "alert_service":  service,
        "alert_severity": SEVERITY[service],
        "alert_name":     alert_name,
        "alert_resource": resource,
        "incident_id":    incident,
    })


def build_storm(incident, count, window):
    root_svc, root_name, root_res = ROOTS.get(incident, ROOTS["db-failover"])
    emit_alert(root_svc, root_name, root_res, incident)            # root fires first
    downstream = [s for s in SEVERITY if s != root_svc]
    weights = [5, 3, 2, 2][: len(downstream)]
    gap = window / max(count - 1, 1)                               # spread over `window` seconds
    for _ in range(count - 1):                                     # cascade downstream
        svc = random.choices(downstream, weights=weights)[0]
        emit_alert(svc, f"{svc} degraded (downstream of {root_svc})",
                   f"{svc}-order-01", incident)
        time.sleep(gap)


def main():
    ap = argparse.ArgumentParser(description="Emit a correlated alert storm.")
    ap.add_argument("--incident", default="db-failover",
                    help="storm name / ground-truth incident id")
    ap.add_argument("--count", type=int, default=120, help="number of alerts")
    ap.add_argument("--window", type=float, default=60.0,
                    help="seconds to spread the cascade over")
    args = ap.parse_args()

    build_storm(args.incident, args.count, args.window)
    _logs.get_logger_provider().force_flush(timeout_millis=15000)  # ensure export
    print(f"Emitted {args.count} alerts for incident '{args.incident}'. "
          "Allow 2-5 min for ingestion, then query the `traces` table.")


if __name__ == "__main__":
    main()
