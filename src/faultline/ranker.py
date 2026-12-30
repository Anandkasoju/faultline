"""A trained ranker: how often did clusters that looked like this one lead to a recall?"""

from datetime import date, timedelta

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier

from .detectors import HISTORY_DAYS, RECENT_DAYS, SIGNALS, Cluster, Detector, _ranked, poisson_tail
from .replay import Alert, Observation, Outcome, matches

TRAIN_EVERY_DAYS = 28
SEEDS = 3


def training_days(start: date, replay_start: date, horizon: int) -> list[date]:
    """Days whose outcome was fully known before the replay begins."""
    last = replay_start - timedelta(days=horizon)
    if last <= start:
        raise ValueError("training must start more than one horizon before the replay")
    return [start + timedelta(days=d) for d in range(0, (last - start).days + 1, TRAIN_EVERY_DAYS)]


def _matrix(clusters: list[Cluster]) -> np.ndarray:
    raw = np.array([c.signals for c in clusters], dtype=float).reshape(-1, len(SIGNALS))
    s = dict(zip(SIGNALS, raw.T, strict=True))
    n = s["recent"]
    expected = (s["history"] + 0.5) * RECENT_DAYS / HISTORY_DAYS
    surge = [poisson_tail(int(k), m) for k, m in zip(n, expected, strict=True)]
    shares = [s[name] / n for name in ("last_30_days", "severe", "age_to_2", "age_to_5")]
    ratios = [
        n / (s["history"] + 1),
        n / s["vehicle_recent"],
        s["vehicle_recent"] / (s["vehicle_history"] + 1),
    ]
    return np.column_stack([raw, surge, *shares, *ratios])


def train(observations: list[Observation], outcomes: list[Outcome], horizon: int = 365) -> Detector:
    """Learn from past clusters. `outcomes` must end where the replay begins."""
    by_key: dict[tuple[str, str, str], list[Outcome]] = {}
    for outcome in outcomes:
        for key in outcome.targets:
            by_key.setdefault(key, []).append(outcome)
    pairs = [(o.day, c) for o in observations for c in o.clusters]
    recalled = np.array(
        [any(matches(Alert(d, c), o, horizon) for o in by_key.get(c.key, ())) for d, c in pairs]
    )
    if not recalled.any() or recalled.all():
        raise ValueError("training needs clusters both with and without a later recall")
    x = _matrix([c for _, c in pairs])
    models = [
        HistGradientBoostingClassifier(
            max_iter=150,
            learning_rate=0.05,
            max_leaf_nodes=15,
            min_samples_leaf=60,
            l2_regularization=5,
            max_features=0.5,
            random_state=seed,
        ).fit(x, recalled)
        for seed in range(SEEDS)
    ]

    def ranker(clusters: list[Cluster], day: date) -> list[Cluster]:
        if not clusters:
            return []
        chances = np.mean([m.predict_proba(_matrix(clusters))[:, 1] for m in models], axis=0)
        by_cluster = {c.key: float(p) for c, p in zip(clusters, chances, strict=True)}
        return _ranked(clusters, lambda c: by_cluster[c.key])

    return ranker
