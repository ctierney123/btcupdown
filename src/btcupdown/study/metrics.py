"""Scores for a frozen vector of predictions.

The functions do not fit a model.
Average precision is the ranking score.
A constant score has average precision equal to the base rate.
"""

from __future__ import annotations

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    f1_score,
    precision_recall_curve,
    precision_score,
    recall_score,
    roc_auc_score,
)


class ClassificationMetrics:
    """Compute occurrence metrics for one score vector."""

    def average_precision(self, y: np.ndarray, score: np.ndarray) -> float:
        """Return average precision, or NaN when the slice has one class."""
        if self._single_class(y):
            return float("nan")
        return float(average_precision_score(y, score))

    def roc_auc(self, y: np.ndarray, score: np.ndarray) -> float:
        """Return ROC AUC, or NaN when the slice has one class."""
        if self._single_class(y):
            return float("nan")
        return float(roc_auc_score(y, score))

    def operating_point(self, y: np.ndarray, score: np.ndarray, threshold: float) -> dict:
        """Return precision, recall, and F1 at one threshold."""
        pred = score >= threshold
        return {
            "precision": float(precision_score(y, pred, zero_division=0)),
            "recall": float(recall_score(y, pred, zero_division=0)),
            "f1": float(f1_score(y, pred, zero_division=0)),
            "flagged": int(pred.sum()),
        }

    def brier(self, y: np.ndarray, score: np.ndarray) -> float:
        """Return the mean squared error of the scores against the labels."""
        if len(y) == 0:
            return float("nan")
        clipped = np.clip(score, 0.0, 1.0)
        return float(brier_score_loss(y, clipped))

    def threshold_for_f1(self, y: np.ndarray, score: np.ndarray) -> float:
        """Pick a threshold on this slice by F1.

        The caller must pass the validation slice, not the test slice.
        The grid is the score quantiles.
        """
        if len(y) == 0 or y.sum() == 0:
            return 0.5
        grid = np.quantile(score, np.linspace(0.02, 0.98, 49))
        best_t = 0.5
        best_f = -1.0
        for threshold in np.unique(grid):
            score_f = f1_score(y, score >= threshold, zero_division=0)
            if score_f > best_f:
                best_f = float(score_f)
                best_t = float(threshold)
        return best_t

    def pr_curve(self, y: np.ndarray, score: np.ndarray, points: int = 16) -> list[dict]:
        """Downsample the precision-recall curve for the report."""
        if self._single_class(y):
            return []
        precision, recall, _ = precision_recall_curve(y, score)
        if len(recall) == 1:
            return [{"recall": float(recall[0]), "precision": float(precision[0])}]
        targets = np.linspace(float(recall.min()), float(recall.max()), points)
        chosen = []
        for target in targets:
            spot = int(np.argmin(np.abs(recall - target)))
            chosen.append(
                {"recall": float(recall[spot]), "precision": float(precision[spot])}
            )
        return chosen

    def reliability(self, y: np.ndarray, score: np.ndarray, bins: int = 8) -> list[dict]:
        """Bin scores by rank and compare the mean score with the hit rate.

        Equal-frequency bins keep the tails visible.
        A calibrated score has hit rate near the mean score.
        Class-weighted models are often miscalibrated.
        Average precision can still be valid when the probabilities are not.
        """
        if len(y) < bins:
            return []
        order = np.argsort(score)
        folds = np.array_split(order, bins)
        rows = []
        for fold in folds:
            if len(fold) == 0:
                continue
            rows.append(
                {
                    "n": int(len(fold)),
                    "mean_score": float(score[fold].mean()),
                    "hit_rate": float(y[fold].mean()),
                }
            )
        return rows

    def _single_class(self, y: np.ndarray) -> bool:
        """Return true when both classes are not present."""
        if len(y) == 0:
            return True
        total = float(y.sum())
        return total == 0.0 or total == float(len(y))


class BootstrapInterval:
    """Percentile intervals from resampling rows, not from refitting."""

    def __init__(self, seed: int = 7, draws: int = 400) -> None:
        self.rng = np.random.default_rng(seed)
        self.draws = draws

    def average_precision(self, y: np.ndarray, score: np.ndarray) -> tuple[float, float]:
        """Return the 2.5 and 97.5 percentiles of average precision."""
        return self._interval(y, score, self._ap)

    def precision(self, y: np.ndarray, score: np.ndarray, threshold: float) -> tuple[float, float]:
        """Return a percentile interval for precision at a frozen threshold."""
        return self._interval(y, score, lambda a, b: self._precision(a, b, threshold))

    def _interval(self, y, score, fn) -> tuple[float, float]:
        stats = []
        n = len(y)
        if n == 0:
            return float("nan"), float("nan")
        for _ in range(self.draws):
            take = self.rng.integers(0, n, n)
            stats.append(fn(y[take], score[take]))
        clean = np.array(stats, dtype=np.float64)
        clean = clean[np.isfinite(clean)]
        if clean.size == 0:
            return float("nan"), float("nan")
        low, high = np.percentile(clean, [2.5, 97.5])
        return float(low), float(high)

    def _ap(self, y, score) -> float:
        if y.sum() == 0 or y.sum() == len(y):
            return float("nan")
        return float(average_precision_score(y, score))

    def _precision(self, y, score, threshold: float) -> float:
        pred = score >= threshold
        if pred.sum() == 0:
            return float("nan")
        return float(y[pred].mean())


class ProportionInterval:
    """Wilson interval for a rate."""

    def wilson(self, hits: int, total: int, z: float = 1.96) -> tuple[float, float]:
        """Return the low and high bounds of a Wilson interval.

        The interval stays inside zero and one.
        A zero count does not collapse to a zero-width interval.
        """
        if total <= 0:
            return float("nan"), float("nan")
        p = hits / total
        z2 = z * z
        denom = 1.0 + z2 / total
        center = (p + z2 / (2 * total)) / denom
        margin = z * np.sqrt(p * (1 - p) / total + z2 / (4 * total * total)) / denom
        return float(center - margin), float(center + margin)

    def rate_difference(
        self, left: np.ndarray, right: np.ndarray, seed: int = 7, draws: int = 400
    ) -> dict:
        """Bootstrap right minus left.

        Each draw resamples the two slices separately.
        The interval is the percentile interval of the difference.
        """
        rng = np.random.default_rng(seed)
        diffs = np.empty(draws, dtype=np.float64)
        n_left = len(left)
        n_right = len(right)
        for i in range(draws):
            a = left[rng.integers(0, n_left, n_left)].mean()
            b = right[rng.integers(0, n_right, n_right)].mean()
            diffs[i] = b - a
        low, high = np.percentile(diffs, [2.5, 97.5])
        return {
            "rate_a": float(left.mean()) if n_left else float("nan"),
            "rate_b": float(right.mean()) if n_right else float("nan"),
            "diff": float(right.mean() - left.mean()) if n_left and n_right else float("nan"),
            "low": float(low),
            "high": float(high),
            "n_a": int(n_left),
            "n_b": int(n_right),
        }
