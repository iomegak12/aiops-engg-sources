from azure.eventhub import EventHubConsumerClient
import json, argparse, os

EH_CONN = os.environ["EH_CONN"]

p = argparse.ArgumentParser()
p.add_argument("--hub", default="alerts-out")
a = p.parse_args()


def on_event(ctx, ev):
    if ev is None:
        return
    d = json.loads(ev.body_as_str())
    if d.get("mins_to_breach") is not None:
        print(f"ALERT: PREDICTED BREACH device={d['device']} now={d['avg_val']}% "
              f"rising {d['delta_per_min']}%/min -> 90% in ~{round(d['mins_to_breach'], 1)} min")
    ctx.update_checkpoint(ev)


c = EventHubConsumerClient.from_connection_string(
    EH_CONN, consumer_group="$Default", eventhub_name=a.hub)
print(f"Consuming predictive alerts from {a.hub}. Ctrl-C to stop.")
try:
    with c:
        c.receive(on_event=on_event, starting_position="-1")
except KeyboardInterrupt:
    pass
