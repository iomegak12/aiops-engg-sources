#!/usr/bin/env python
"""
seasonal_gen.py - emit a short synthetic *seasonal* metric into Application Insights.

Self-contained: needs only APPLICATIONINSIGHTS_CONNECTION_STRING (in .env, written
by Lab 1 Step 1). No Data Collection Rule, custom table, or extra Azure setup.

A real daily/weekly season can't be watched inside a 70-minute lab, so this emits a
*compressed* synthetic season: a sine wave with a SHORT period (default 120 s) plus
noise, sampled every ~10 s for a few minutes. A couple of off-pattern spikes/dips are
injected so the lab's residual/anomaly queries have something abnormal to catch.

    value = base + amplitude * sin(2*pi*t/period) + noise   (+ injected spikes/dips)

Each sample is emitted as one OpenTelemetry log record via the same
azure-monitor-opentelemetry distro the app uses. Records land in the Application
Insights `traces` table, with the metric fields under customDimensions. OTel stamps
each record with its real emission time, so make-series / series_decompose see a
genuine, evenly-spaced time series.

Usage:
    python seasonal_gen.py --minutes 12
    python seasonal_gen.py --minutes 15 --period 120
"""
import argparse
import logging
import math
import random
import time

from dotenv import load_dotenv
from azure.monitor.opentelemetry import configure_azure_monitor
from opentelemetry import _logs

load_dotenv()              # reads APPLICATIONINSIGHTS_CONNECTION_STRING from .env
configure_azure_monitor()

logger = logging.getLogger("seasonal_metric")
logger.setLevel(logging.INFO)

# series shape (deliberately keeps the benign peak BELOW a naive static threshold of 90,
# so the injected anomalies are what actually matters, not the seasonal high)
BASE       = 50.0          # mid-line of the wave
AMPLITUDE  = 25.0          # peak ~75, trough ~25 before noise -> benign peak < 90
NOISE_SD   = 2.5           # gaussian jitter
STEP_SECS  = 10.0          # one sample every ~10 s


def emit_sample(val, device="node-01"):
    """Emit one seasonal metric sample as a structured log record -> App Insights `traces`."""
    logger.info("seasonal sample", extra={
        "signal_type":  "seasonal_metric",
        "device":       device,
        "metric_value": round(val, 2),
    })


def build_series(minutes, period):
    total_secs = minutes * 60.0
    n = max(int(total_secs / STEP_SECS), 1)

    # Inject two off-pattern events at fixed fractions of the run so they're reproducible:
    #   - a DIP in the OFF-PEAK region (still < 90, so a static 90 threshold misses it)
    #   - a SPIKE that briefly exceeds the seasonal peak (abnormal for that point in cycle)
    dip_idx   = int(n * 0.45)
    spike_idx = int(n * 0.75)

    for i in range(n):
        t = i * STEP_SECS
        val = BASE + AMPLITUDE * math.sin(2.0 * math.pi * t / period) + random.gauss(0.0, NOISE_SD)
        if i == dip_idx:
            val -= 22.0        # sudden off-peak dip: abnormal for the cycle, but value stays well under 90
        elif i == spike_idx:
            val += 28.0        # sudden spike above the seasonal envelope
        emit_sample(val)
        time.sleep(STEP_SECS)


def main():
    ap = argparse.ArgumentParser(description="Emit a short synthetic seasonal metric series.")
    ap.add_argument("--minutes", type=int, default=12,
                    help="how many minutes of data to emit (default 12)")
    ap.add_argument("--period", type=float, default=120.0,
                    help="seasonal period in seconds (default 120 -> several cycles in 12 min)")
    args = ap.parse_args()

    build_series(args.minutes, args.period)
    _logs.get_logger_provider().force_flush(timeout_millis=15000)   # ensure export
    print(f"Emitted ~{int(args.minutes * 60 / STEP_SECS)} seasonal samples over "
          f"{args.minutes} min (period {int(args.period)} s). "
          "Allow 2-5 min for ingestion, then query the `traces` table.")


if __name__ == "__main__":
    main()
