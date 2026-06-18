import logging
import random
import time

from azure.monitor.opentelemetry import configure_azure_monitor
from opentelemetry import trace, metrics
from dotenv import load_dotenv

load_dotenv()              # take environment variables from .env (survives shell closure)
configure_azure_monitor()  # reads APPLICATIONINSIGHTS_CONNECTION_STRING

# Import FastAPI AFTER configure_azure_monitor() so the ASGI app is auto-instrumented.
# The instrumentor patches the FastAPI class; importing it earlier captures the
# un-patched class and no `requests` telemetry is emitted (logs/traces/metrics still work).
from fastapi import FastAPI
import uvicorn

app = FastAPI(title="OrderService", version="2.0")

logger = logging.getLogger("orderservice")
logger.setLevel(logging.INFO)             # else INFO logs are dropped at the default WARNING level
tracer = trace.get_tracer(__name__)
meter = metrics.get_meter(__name__)
orders_processed = meter.create_counter("orders_processed", description="orders processed")
order_value = meter.create_histogram("order_value_usd", description="order value (USD)")


def charge_payment(amount: float):
    """Simulated downstream payment dependency — shows up as a child span / dependency."""
    with tracer.start_as_current_span("charge_payment"):
        time.sleep(random.uniform(0.05, 0.2))
        if random.random() < 0.10:
            logger.error("order processing failed: downstream timeout")
            raise RuntimeError("downstream timeout")  # ~10% induced failures (success == false)


@app.get("/order")
def order():
    with tracer.start_as_current_span("process_order"):
        amount = round(random.uniform(10, 500), 2)
        charge_payment(amount)
        orders_processed.add(1)
        order_value.record(amount)
        logger.info("order processed: $%.2f", amount)
        return {"status": "ok", "amount_usd": amount}


@app.get("/refund")
def refund():
    with tracer.start_as_current_span("process_refund"):
        time.sleep(random.uniform(0.2, 0.6))  # deliberately different latency profile
        logger.info("refund processed")
        return {"status": "refunded"}


@app.get("/healthz")
def healthz():
    return {"status": "healthy"}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=5000)
