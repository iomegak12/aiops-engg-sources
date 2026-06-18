# world.py — the system being healed (simulated). Pure Python, no external imports.
class World:
    """A tiny mutable simulation of the system under remediation.

    State:
      error_rate  -- fraction of failing requests (incident active when high)
      cache_stale -- True while stale DB-failover cache connections persist

    The remediation (flush_cache) clears the stale cache and, in a fixable
    world, drops error_rate to a healthy baseline. In a non-fixing world
    (fixes=False) the flush clears the cache flag but error_rate stays high,
    so verify fails and the loop rolls back + escalates.
    """

    HEALTHY_RATE = 0.04
    INCIDENT_RATE = 0.45

    def __init__(self, fixes: bool = True):
        self.fixes = fixes
        self.error_rate = self.INCIDENT_RATE
        self.cache_stale = True            # incident active
        self._prev = None                  # saved state for rollback

    # --- reads -------------------------------------------------------------
    def current_error_rate(self) -> float:
        return self.error_rate

    def health(self) -> dict:
        return {"error_rate": self.error_rate, "cache_stale": self.cache_stale}

    def snapshot(self) -> dict:
        """Read-only view of world state (used by verify)."""
        return dict(self.health())

    def is_healthy(self, threshold: float = 0.10) -> bool:
        return self.error_rate < threshold and not self.cache_stale

    # --- faults / remediation ---------------------------------------------
    def apply_fault(self, error_rate: float = INCIDENT_RATE):
        """(Re)introduce the incident — used to reset between demo runs."""
        self.error_rate = error_rate
        self.cache_stale = True
        self._prev = None

    def flush_cache(self) -> dict:
        """The remediation: flush stale cache connections.

        Saves prior state so rollback_flush() can restore it. In a fixable
        world this restores health; in a non-fixing world error_rate stays high.
        """
        self._prev = self.snapshot()
        self.cache_stale = False
        if self.fixes:
            self.error_rate = self.HEALTHY_RATE
        # else: cache flag cleared but error_rate unchanged -> verify fails
        return self.snapshot()

    def rollback_flush(self) -> dict:
        """Undo the most recent flush_cache(), restoring saved prior state."""
        if self._prev is not None:
            self.error_rate = self._prev["error_rate"]
            self.cache_stale = self._prev["cache_stale"]
            self._prev = None
        else:
            self.error_rate = self.INCIDENT_RATE
            self.cache_stale = True
        return self.snapshot()


if __name__ == "__main__":
    w = World()
    print("initial   ", w.snapshot())
    print("after flush", w.flush_cache())
    print("healthy?   ", w.is_healthy())

    bad = World(fixes=False)
    print("bad initial", bad.snapshot())
    print("bad flush  ", bad.flush_cache())
    print("bad healthy", bad.is_healthy())
    print("rolled back", bad.rollback_flush())
