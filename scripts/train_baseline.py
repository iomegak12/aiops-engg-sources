#!/usr/bin/env python
"""train_baseline.py - fit the baseline anomaly model and generate datasets for Lab 13.

Self-contained: depends only on numpy, scikit-learn, and joblib. Running this once
produces every asset the lab consumes, so nothing is carried over from another lab:

    anomaly_model.pkl   IsolationForest fit on "old" (lower-baseline) latency traffic
    baseline_latency.npy  the training distribution (old normal)
    live_latency.npy      the drifted distribution (load doubled -> higher normal)
    holdout_latency.npy    labelled holdout for the champion/challenger gate

Run:  python train_baseline.py
"""
import numpy as np
from sklearn.ensemble import IsolationForest
import joblib

RNG = np.random.default_rng(42)

# Latency (ms) of OrderService under last quarter's traffic: the "old normal".
BASELINE_MEAN = 120.0
BASELINE_STD = 15.0


def make_baseline(n: int = 2000) -> np.ndarray:
    """Training distribution: OrderService latency under the old, lower baseline load."""
    return RNG.normal(BASELINE_MEAN, BASELINE_STD, size=n).reshape(-1, 1)


def make_drifted(n: int = 2000, shift: float = 60.0) -> np.ndarray:
    """Drifted distribution: load doubled, so 'normal' latency sits higher.

    The relationship (input -> anomalous?) is unchanged; only the input
    distribution shifted. This is the data drift the lab detects with a KS test.
    """
    return RNG.normal(BASELINE_MEAN + shift, BASELINE_STD, size=n).reshape(-1, 1)


def make_holdout(n: int = 400) -> np.ndarray:
    """Labelled holdout used by the gated promotion step (Step 4)."""
    return RNG.normal(BASELINE_MEAN, BASELINE_STD, size=n).reshape(-1, 1)


def train_baseline_model(x: np.ndarray) -> IsolationForest:
    """Fit a simple anomaly detector on the baseline (old-normal) latency."""
    model = IsolationForest(n_estimators=100, contamination=0.02, random_state=42)
    model.fit(x)
    return model


def main() -> None:
    baseline = make_baseline()
    live = make_drifted()
    holdout = make_holdout()

    model = train_baseline_model(baseline)

    joblib.dump(model, "data/anomaly_model.pkl")
    np.save("data/baseline_latency.npy", baseline.ravel())
    np.save("data/live_latency.npy", live.ravel())
    np.save("data/holdout_latency.npy", holdout.ravel())

    # Quick sanity: the old model flags far more "anomalies" on drifted traffic.
    base_anom = (model.predict(baseline) == -1).mean()
    live_anom = (model.predict(live) == -1).mean()
    print("Saved anomaly_model.pkl + baseline/live/holdout .npy")
    print(f"Anomaly rate  baseline={base_anom:.1%}  live(drifted)={live_anom:.1%}")


if __name__ == "__main__":
    main()
