"""Classifiers used in the development horse race.

Each model exposes a score.
The decision threshold is chosen later, on the validation slice.
Random forests use two threads.
"""

from __future__ import annotations

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits


class ScoreModel:
    """Fit on train rows and return a rank score."""

    name = "base"

    def fit(self, x: np.ndarray, y: np.ndarray) -> None:
        """Fit the model. Subclasses replace this."""

    def score(self, x: np.ndarray) -> np.ndarray:
        """Return one score per row. Higher means more likely."""
        raise NotImplementedError


class EarlyRatioRule(ScoreModel):
    """Rank cycles by the latest finished bin's intensity.

    The score is early_ratio.
    No coefficient is fit.
    The validation slice still chooses the flag threshold.
    """

    name = "rule"

    def fit(self, x: np.ndarray, y: np.ndarray, names: list[str]) -> None:
        """Store the early_ratio column. The labels are not used."""
        if "early_ratio" not in names:
            raise ValueError("early_ratio is not in this feature set")
        self.column = names.index("early_ratio")

    def score(self, x: np.ndarray) -> np.ndarray:
        """Return the early-ratio column."""
        return x[:, self.column]


class PipelineModel(ScoreModel):
    """A scikit-learn pipeline that outputs P(manipulated)."""

    def __init__(self, name: str, pipeline: Pipeline) -> None:
        self.name = name
        self.pipeline = pipeline

    def fit(self, x: np.ndarray, y: np.ndarray) -> None:
        """Fit under a two-thread limit."""
        with threadpool_limits(limits=2):
            self.pipeline.fit(x, y)

    def score(self, x: np.ndarray) -> np.ndarray:
        """Return the positive-class probability."""
        with threadpool_limits(limits=2):
            proba = self.pipeline.predict_proba(x)
        return proba[:, 1]


class ModelFactory:
    """Build a fresh model for one horse-race cell."""

    def build(self, name: str) -> ScoreModel:
        """Return a new unfitted model."""
        if name == "rule":
            return EarlyRatioRule()
        if name == "logit":
            return PipelineModel("logit", self._logit())
        if name == "hgb":
            return PipelineModel("hgb", self._hgb())
        if name == "rf":
            return PipelineModel("rf", self._forest())
        raise ValueError(name)

    def _logit(self) -> Pipeline:
        """L2 logistic regression with a train-only scale."""
        return Pipeline(
            [
                ("impute", SimpleImputer(strategy="median")),
                ("scale", StandardScaler()),
                (
                    "model",
                    LogisticRegression(
                        C=0.5,
                        class_weight="balanced",
                        max_iter=500,
                        solver="lbfgs",
                    ),
                ),
            ]
        )

    def _hgb(self) -> Pipeline:
        """Small gradient-boosted trees.

        Early stopping is off.
        A random validation split inside the booster would cross time.
        """
        return Pipeline(
            [
                ("impute", SimpleImputer(strategy="median")),
                (
                    "model",
                    HistGradientBoostingClassifier(
                        max_iter=120,
                        learning_rate=0.08,
                        max_depth=3,
                        min_samples_leaf=40,
                        l2_regularization=0.1,
                        early_stopping=False,
                        class_weight="balanced",
                        random_state=7,
                    ),
                ),
            ]
        )

    def _forest(self) -> Pipeline:
        """A shallow forest. Depth and leaf size limit a pure memorizer."""
        return Pipeline(
            [
                ("impute", SimpleImputer(strategy="median")),
                (
                    "model",
                    RandomForestClassifier(
                        n_estimators=80,
                        max_depth=6,
                        min_samples_leaf=25,
                        max_features="sqrt",
                        class_weight="balanced_subsample",
                        n_jobs=2,
                        random_state=7,
                    ),
                ),
            ]
        )
