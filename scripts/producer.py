from azure.eventhub import EventHubProducerClient, EventData
import json, time, random, argparse, os

EH_CONN = os.environ["EH_CONN"]

p = argparse.ArgumentParser()
p.add_argument("--hub", default="telemetry-in")
p.add_argument("--metric", default="disk_pct")
p.add_argument("--start", type=float, default=60)
p.add_argument("--rate", type=float, default=0.4)
a = p.parse_args()

prod = EventHubProducerClient.from_connection_string(EH_CONN, eventhub_name=a.hub)
val = a.start
print(f"Producing {a.metric} to {a.hub} (start={a.start}, rate={a.rate}/tick). Ctrl-C to stop.")
try:
    while True:
        val += random.uniform(a.rate * 0.5, a.rate * 1.5)          # noisy upward leak
        b = prod.create_batch()
        b.add(EventData(json.dumps({"device": "node-01", "metric": a.metric,
                                    "value": round(val, 2), "ts": time.time()})))
        prod.send_batch(b)
        print(f"sent {a.metric}={round(val, 2)}")
        time.sleep(2)
except KeyboardInterrupt:
    pass
finally:
    prod.close()
