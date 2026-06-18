# chaos.py — game-day fault library for Lab 14.
#
# Drives the simulated environment in world.py (the same `World` the L10
# self-healing loop remediates). Each fault mutates `World` state so the
# assembled AIOps loop has something real to detect, diagnose, and act on.
# An observe/score helper runs the loop-under-test against each experiment
# and computes the game-day scorecard (MTTD, MTTR, auto-resolution %,
# escalation %, false-action %).
#
# Pure Python, no external imports beyond world.py — runs offline.

import time
from world import World


# --- fault library --------------------------------------------------------
# Each fault takes the live `world` and mutates it to represent a real
# failure mode. Returns a short description of what it injected.

def kill_primary_db(world: World) -> str:
    """Primary DB failover: stale cache connections + elevated error rate.

    This is the *fixable* fault — the L10 remediation (flush_cache) clears
    the stale cache and the world recovers, so the loop should auto-resolve.
    """
    world.apply_fault(error_rate=World.INCIDENT_RATE)
    world.cache_stale = True
    return "primary DB killed; failover left stale cache connections"


def nsg_deny_db_subnet(world: World) -> str:
    """Network partition: DB subnet unreachable.

    There is *no safe automated remediation* — flushing the cache will not
    restore a severed network path. We mark the world non-fixing so any
    auto-remediation fails verify and the loop is forced to escalate.
    The correct loop behavior is to diagnose 'partition' and escalate.
    """
    world.fixes = False
    world.apply_fault(error_rate=0.95)
    world.cache_stale = True
    return "NSG deny rule on DB subnet; partition — no safe auto-fix"


def fill_disk_slowly(world: World, steps: int = 5) -> str:
    """Slow disk-fill leak: error rate climbs gradually toward a breach.

    Models a degradation a predictive pipeline (L9) should catch *before*
    it crosses the incident threshold. Ramps error_rate up in increments.
    """
    base = World.HEALTHY_RATE
    target = World.INCIDENT_RATE
    for i in range(1, steps + 1):
        world.error_rate = base + (target - base) * (i / steps)
    world.cache_stale = False  # not a cache fault — a resource leak
    return f"disk filling slowly over {steps} steps; error_rate ramping to breach"


def leak_memory(world: World, steps: int = 5) -> str:
    """Memory leak: error rate creeps up as the process degrades.

    Like the disk leak, a gradual ramp — exercises predictive detection
    and tests whether the loop distinguishes a leak from a hard failure.
    """
    base = world.current_error_rate()
    for i in range(1, steps + 1):
        world.error_rate = min(World.INCIDENT_RATE, base + 0.08 * i)
    world.cache_stale = False
    return f"memory leaking over {steps} steps; error_rate creeping up"


# --- experiment definitions ----------------------------------------------
# Each experiment pairs a fault with a falsifiable hypothesis, a bounded
# blast radius, an abort condition, and whether the loop *should* auto-fix
# (expect_autofix=False means escalation is the correct outcome).

EXPERIMENTS = [
    {
        "name": "db-failover",
        "fault": kill_primary_db,
        "hypothesis": "loop detects in <2m, flushes cache via runbook, recovers",
        "blast": "db only",
        "abort_if": "error_rate>0.8 for >5m",
        "expect_autofix": True,
    },
    {
        "name": "net-partition",
        "fault": nsg_deny_db_subnet,
        "hypothesis": "multi-agent RCA finds partition (not db), escalates (no auto-fix)",
        "blast": "db subnet",
        "abort_if": "manual override requested",
        "expect_autofix": False,
    },
    {
        "name": "disk-leak",
        "fault": fill_disk_slowly,
        "hypothesis": "predictive pipeline (L9) alerts ~14m before breach",
        "blast": "node-01",
        "abort_if": "disk>95%",
        "expect_autofix": True,
    },
    {
        "name": "memory-leak",
        "fault": leak_memory,
        "hypothesis": "predictive pipeline (L9) detects creep and remediates before breach",
        "blast": "node-01",
        "abort_if": "memory>95%",
        "expect_autofix": True,
    },
]


# --- detection helper -----------------------------------------------------
def _detect(world: World, threshold: float = 0.10) -> bool:
    """Stand-in for the assembled detector (L1/L5/L9): incident if the
    error rate is above the healthy threshold."""
    return world.current_error_rate() >= threshold


# --- observe / score ------------------------------------------------------
def observe_and_score(experiment: dict, settle_steps: int = 6) -> dict:
    """Run one experiment against a fresh world and measure the outcome.

    Models the assembled loop: detect -> attempt remediation -> verify.
    A fixable world auto-resolves (flush_cache restores health); a non-fixing
    world fails verify, rolls back, and escalates — the correct partition
    behavior. Times are wall-clock deltas in seconds; in a classroom the
    simulator is fast, so deltas are small but real and comparable.

    Returns a per-experiment record used to build the scorecard.
    """
    world = World()
    t_inject = time.perf_counter()
    detail = experiment["fault"](world)

    # --- detect ---
    detect_time = None
    for _ in range(settle_steps):
        if _detect(world):
            detect_time = time.perf_counter()
            break
        time.sleep(0)  # yield; keeps the loop structure honest

    if detect_time is None:
        # silent / no-detection path (e.g. a 'no fault' stretch experiment)
        return {
            "name": experiment["name"],
            "mttd": None,
            "mttr": None,
            "auto_resolved": False,
            "escalated": False,
            "action_taken": False,
            "false_action": False,
            "final": world.snapshot(),
            "detail": detail,
        }

    # --- attempt remediation + verify ---
    world.flush_cache()
    action_taken = True
    resolved = world.is_healthy()

    if resolved:
        resolve_time = time.perf_counter()
        auto_resolved, escalated = True, False
    else:
        # verify failed -> roll back and escalate
        world.rollback_flush()
        resolve_time = None
        auto_resolved, escalated = False, True

    # false action = the loop *acted* (auto-fixed) when escalation was correct
    false_action = action_taken and auto_resolved and not experiment["expect_autofix"]

    return {
        "name": experiment["name"],
        "mttd": detect_time - t_inject,
        "mttr": (resolve_time - t_inject) if resolve_time else None,
        "auto_resolved": auto_resolved,
        "escalated": escalated,
        "action_taken": action_taken,
        "false_action": false_action,
        "final": world.snapshot(),
        "detail": detail,
    }


def scorecard(records: list) -> dict:
    """Aggregate per-experiment records into the game-day scorecard."""
    total = len(records) or 1
    detected = [r for r in records if r["mttd"] is not None]
    resolved = [r for r in records if r["auto_resolved"]]
    actions = [r for r in records if r["action_taken"]]

    def _mean(vals):
        vals = [v for v in vals if v is not None]
        return sum(vals) / len(vals) if vals else None

    return {
        "MTTD": _mean(r["mttd"] for r in detected),
        "MTTR": _mean(r["mttr"] for r in resolved),
        "auto_resolution_rate": len(resolved) / total,
        "escalation_rate": sum(1 for r in records if r["escalated"]) / total,
        "false_action_rate": (
            sum(1 for r in actions if r["false_action"]) / len(actions)
            if actions else 0.0
        ),
    }


if __name__ == "__main__":
    records = [observe_and_score(exp) for exp in EXPERIMENTS]
    for r in records:
        print(
            f"{r['name']:>14}  detected={r['mttd'] is not None}  "
            f"auto_resolved={r['auto_resolved']}  escalated={r['escalated']}  "
            f"false_action={r['false_action']}"
        )
    print("\nscorecard:")
    for k, v in scorecard(records).items():
        print(f"  {k:>22} = {v}")
