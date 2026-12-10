"""Time-ordered model search, then one locked score.

Validation average precision picks the model.
The locked window does not pick the model or the threshold.
Bins that are still open at the cutoff never enter the features.
"""

from __future__ import annotations

import numpy as np
from sklearn.inspection import permutation_importance
from threadpoolctl import threadpool_limits

from btcupdown.study.clock import (
    ALL_CUTOFFS,
    DEV_END,
    DEV_START,
    OFFICIAL_CUTOFFS,
    PAPER_PUSH_CUT,
    UNUSED_GAP_END,
    UNUSED_GAP_START,
    completed_bin_count,
)
from btcupdown.study.features import FEATURE_SETS, CutoffFeatures, HistoryColumns
from btcupdown.study.intensity import IntensityScores, future_pressure
from btcupdown.study.metrics import BootstrapInterval, ClassificationMetrics, ProportionInterval
from btcupdown.study.models import EarlyRatioRule, ModelFactory, PipelineModel
from btcupdown.study.panel_store import PanelFrame

SCREEN_MODELS = ("rule", "logit", "hgb")


class OccurrenceRace:
    """Fit occurrence models for one horizon and score a later window."""

    def __init__(self, frame: PanelFrame, scores: IntensityScores, history: HistoryColumns) -> None:
        self.frame = frame
        self.scores = scores
        self.history = history
        self.features = CutoffFeatures()
        self.metrics = ClassificationMetrics()
        self.factory = ModelFactory()

    def development(self, task: dict) -> dict:
        """Score candidates on the validation slice. Do not score the locked window."""
        train, val, locked = self._split(task)
        if len(train) < 200 or len(val) < 50:
            print(f"skip {task['name']} train={len(train)} val={len(val)}", flush=True)
            return {
                "name": task["name"],
                "horizon": self.frame.horizon,
                "regime": task["regime"],
                "label_mode": task["label_mode"],
                "split_mode": task["split_mode"],
                "train_n": int(len(train)),
                "val_n": int(len(val)),
                "later_n": int(len(locked)),
                "candidates": [],
                "skipped": True,
            }
        probe, probe_cut = self._outcome(task, train, 60)
        print(
            f"dev {task['name']} train={len(train)} val={len(val)} "
            f"later={len(locked)} rate60={probe[train].mean():.3f} cut60={probe_cut:.3f}",
            flush=True,
        )
        candidates = []
        for cutoff in ALL_CUTOFFS:
            labels, cut = self._outcome(task, train, cutoff)
            screened = []
            for kind in FEATURE_SETS:
                for model_name in SCREEN_MODELS:
                    row = self._stamp(
                        self._candidate(train, val, labels, cutoff, kind, model_name), cut
                    )
                    if row is None:
                        continue
                    candidates.append(row)
                    screened.append(row)
                if task.get("full_grid_rf"):
                    row = self._stamp(
                        self._candidate(train, val, labels, cutoff, kind, "rf"), cut
                    )
                    if row is not None:
                        candidates.append(row)
                        screened.append(row)
            if not task.get("full_grid_rf"):
                best = self._best(screened)
                if best is not None:
                    row = self._stamp(
                        self._candidate(
                            train, val, labels, cutoff, best["features"], "rf"
                        ),
                        cut,
                    )
                    if row is not None:
                        candidates.append(row)
        return {
            "name": task["name"],
            "horizon": self.frame.horizon,
            "regime": task["regime"],
            "label_mode": task["label_mode"],
            "split_mode": task["split_mode"],
            "train_n": int(len(train)),
            "val_n": int(len(val)),
            "later_n": int(len(locked)),
            "train_rate": float(probe[train].mean()),
            "val_rate": float(probe[val].mean()),
            "cut_value": float(probe_cut),
            "candidates": candidates,
        }

    def locked(self, task: dict, dev_payload: dict) -> dict:
        """Refit each cutoff winner on train and score the later window once."""
        train, val, test = self._split(task)
        rows = []
        rate_60 = None
        cut_60 = None
        for cutoff in ALL_CUTOFFS:
            winner = self._best(
                [row for row in dev_payload["candidates"] if row.get("cutoff") == cutoff]
            )
            if winner is None:
                continue
            labels, cut = self._outcome(task, train, cutoff)
            if cutoff == 60:
                rate_60 = float(labels[test].mean()) if len(test) else None
                cut_60 = float(cut)
            print(
                f"lock {task['name']} cutoff={cutoff} "
                f"{winner['model']}/{winner['features']}",
                flush=True,
            )
            rows.append(self._score_locked(task, train, val, test, labels, cutoff, winner))
        return {
            "name": task["name"],
            "horizon": self.frame.horizon,
            "regime": task["regime"],
            "label_mode": task["label_mode"],
            "split_mode": task["split_mode"],
            "cut_value": cut_60,
            "test_n": int(len(test)),
            "test_rate": rate_60,
            "cutoffs": rows,
        }

    def transfer(self, task: dict, dev_payload: dict, target_regime: str) -> dict:
        """Apply a frozen recipe to a later regime without retuning.

        The threshold comes from the source validation slice.
        Target labels are the legacy push cut.
        Minute-close samples are small. The interval will be wide.
        """
        train, val, _ = self._split(task)
        labels, _ = self._labels(task, train)
        target = np.flatnonzero(self.frame.regime == target_regime)
        target_y = self.scores.legacy[target].astype(np.int8)
        rows = []
        for cutoff in OFFICIAL_CUTOFFS:
            winner = self._best(
                [row for row in dev_payload["candidates"] if row.get("cutoff") == cutoff]
            )
            if winner is None or len(target) == 0:
                continue
            fitted = self._fit_pair(train, val, labels, cutoff, winner["features"], winner["model"])
            if fitted is None:
                continue
            x_target, _ = self.features.build(
                self.frame, self.history, target, cutoff, winner["features"]
            )
            score = fitted["model"].score(x_target)
            summary = self._rank_summary(target_y, score, fitted["threshold"])
            summary.update(
                {
                    "cutoff": cutoff,
                    "model": winner["model"],
                    "features": winner["features"],
                    "source": task["name"],
                }
            )
            rows.append(summary)
        return {
            "source": task["name"],
            "target_regime": target_regime,
            "target_n": int(len(target)),
            "target_rate": float(target_y.mean()) if len(target) else None,
            "cutoffs": rows,
        }

    def _score_locked(self, task, train, val, test, labels, cutoff, winner) -> dict:
        """Fit the winner, tune the threshold on validation, score test."""
        kind = winner["features"]
        fitted = self._fit_pair(train, val, labels, cutoff, kind, winner["model"])
        x_test, names = self.features.build(self.frame, self.history, test, cutoff, kind)
        y_test = labels[test]
        score = fitted["model"].score(x_test)
        summary = self._rank_summary(y_test, score, fitted["threshold"])
        reliability = []
        if winner["model"] != "rule":
            reliability = self.metrics.reliability(y_test, np.clip(score, 0.0, 1.0))
        summary.update(
            {
                "cutoff": cutoff,
                "official": cutoff in OFFICIAL_CUTOFFS,
                "model": winner["model"],
                "features": kind,
                "val_ap": winner.get("val_ap"),
                "train_ap": winner.get("train_ap"),
                "pr_curve": self.metrics.pr_curve(y_test, score),
                "reliability": reliability,
                "importance": self._importance(
                    task, fitted["model"], val, labels, cutoff, kind, names
                ),
                "direction": self._direction(train, val, test, cutoff),
            }
        )
        return summary

    def _outcome(self, task: dict, train: np.ndarray, cutoff: int) -> tuple[np.ndarray, float]:
        """Return labels for one cutoff.

        Legacy and settlement labels do not depend on the cutoff.
        The residual label does. Its numerator is only the unfinished bins.
        The training quantile is the cut. Validation and test rows are not in it.
        """
        if task["label_mode"] != "residual":
            return self._labels(task, train)
        n_done = completed_bin_count(self.frame.horizon, cutoff)
        values = future_pressure(self.frame.flow, n_done)
        cut = float(np.quantile(values[train], 0.90))
        return (values >= cut).astype(np.int8), cut

    def _stamp(self, row: dict | None, cut: float) -> dict | None:
        """Attach the frozen cut to one candidate row."""
        if row is None:
            return None
        row["cut_value"] = float(cut)
        return row

    def _candidate(self, train, val, labels, cutoff, kind, model_name) -> dict | None:
        """Fit one cell and return validation average precision."""
        if model_name == "rule" and kind == "context":
            return None
        try:
            x_train, names = self.features.build(
                self.frame, self.history, train, cutoff, kind
            )
            x_val, _ = self.features.build(self.frame, self.history, val, cutoff, kind)
            y_train = labels[train]
            y_val = labels[val]
            if self.metrics._single_class(y_train):
                return None
            model = self._fit(model_name, x_train, y_train, names)
            train_score = model.score(x_train)
            val_score = model.score(x_val)
        except Exception as exc:
            print(f"fail {model_name} {kind} t-{cutoff} {exc}", flush=True)
            return {
                "cutoff": cutoff,
                "features": kind,
                "model": model_name,
                "val_ap": None,
                "error": str(exc),
            }
        val_ap = self.metrics.average_precision(y_val, val_score)
        print(
            f"  t-{cutoff:3d} {model_name:5s} {kind:7s} val_ap={val_ap:.4f}",
            flush=True,
        )
        return {
            "cutoff": cutoff,
            "features": kind,
            "model": model_name,
            "train_ap": self.metrics.average_precision(y_train, train_score),
            "val_ap": val_ap,
            "val_roc": self.metrics.roc_auc(y_val, val_score),
            "val_base": float(y_val.mean()),
        }

    def _fit_pair(self, train, val, labels, cutoff, kind, model_name) -> dict | None:
        """Fit on train and choose the F1 threshold on validation."""
        x_train, names = self.features.build(self.frame, self.history, train, cutoff, kind)
        x_val, _ = self.features.build(self.frame, self.history, val, cutoff, kind)
        model = self._fit(model_name, x_train, labels[train], names)
        val_score = model.score(x_val)
        threshold = self.metrics.threshold_for_f1(labels[val], val_score)
        return {"model": model, "threshold": threshold, "names": names, "x_val": x_val}

    def _fit(self, model_name, x_train, y_train, names):
        """Fit one fresh model. The rule needs the column names."""
        model = self.factory.build(model_name)
        if isinstance(model, EarlyRatioRule):
            model.fit(x_train, y_train, names)
        else:
            model.fit(x_train, y_train)
        return model

    def _labels(self, task: dict, train: np.ndarray) -> tuple[np.ndarray, float]:
        """Return full-length labels and the frozen cut.

        Legacy labels use 16.11 on every row.
        Settlement labels use the training 90th percentile of that regime's flow score.
        The percentile is not computed on validation or test rows.
        """
        if task["label_mode"] == "legacy" or task["regime"] == "point":
            return self.scores.legacy.astype(np.int8), PAPER_PUSH_CUT
        if task["regime"] == "minute":
            values = self.scores.minute_pressure
        else:
            values = self.scores.window_pressure
        cut = float(np.quantile(values[train], 0.90))
        return (values >= cut).astype(np.int8), cut

    def _split(self, task: dict):
        """Return train, validation, and later-window indexes in time order."""
        if task["split_mode"] == "internal":
            idx = np.flatnonzero(self.frame.regime == task["regime"])
            n_train = int(round(len(idx) * 0.60))
            n_val = int(round(len(idx) * 0.20))
            return idx[:n_train], idx[n_train : n_train + n_val], idx[n_train + n_val :]
        dev = self._dev_mask(task["regime"])
        idx = np.flatnonzero(dev)
        n_val = max(1, int(round(len(idx) * 0.20)))
        train, val = idx[:-n_val], idx[-n_val:]
        locked = np.flatnonzero(self._lock_mask(task["regime"]))
        return train, val, locked

    def _dev_mask(self, regime: str) -> np.ndarray:
        """Development rows for a locked split. The unused paper gap stays out."""
        key = (self.frame.horizon, regime)
        start = self.frame.start
        gap = (start >= UNUSED_GAP_START) & (start < UNUSED_GAP_END)
        return (
            (self.frame.regime == regime)
            & (start >= DEV_START[key])
            & (start < DEV_END[key])
            & ~gap
        )

    def _lock_mask(self, regime: str) -> np.ndarray:
        """Rows strictly after the development window, inside the same regime."""
        key = (self.frame.horizon, regime)
        return (self.frame.regime == regime) & (self.frame.start >= DEV_END[key])

    def _rank_summary(self, y: np.ndarray, score: np.ndarray, threshold: float) -> dict:
        """Average precision, interval, and the validation threshold's precision."""
        ap = self.metrics.average_precision(y, score)
        roc = self.metrics.roc_auc(y, score)
        ap_low, ap_high = BootstrapInterval().average_precision(y, score)
        point = self.metrics.operating_point(y, score, threshold)
        p_low, p_high = BootstrapInterval().precision(y, score, threshold)
        base = float(y.mean()) if len(y) else float("nan")
        return {
            "test_ap": ap,
            "test_ap_low": ap_low,
            "test_ap_high": ap_high,
            "test_roc": roc,
            "test_base": base,
            "threshold": threshold,
            "precision": point["precision"],
            "precision_low": p_low,
            "precision_high": p_high,
            "recall": point["recall"],
            "f1": point["f1"],
            "flagged": point["flagged"],
            "positives": int(y.sum()) if len(y) else 0,
            "n": int(len(y)),
            "lift": (point["precision"] / base) if base else None,
            "beats_base_rate": bool(np.isfinite(ap_low) and ap_low > base),
            "point_above_base": bool(np.isfinite(ap) and ap > base),
        }

    def _direction(self, train, val, test, cutoff) -> dict:
        """Predict the sign of the last-10-second price move.

        The target is the push return, not a feature.
        Momentum uses the return that is already finished at the cutoff.
        Logit and trees use the inside path and the context columns.
        The winner is chosen by validation accuracy.
        """
        try:
            return self._direction_fit(train, val, test, cutoff)
        except Exception as exc:
            print(f"direction failed t-{cutoff} {exc}", flush=True)
            return {"error": str(exc)}

    def _direction_fit(self, train, val, test, cutoff) -> dict:
        """Search direction models on the validation slice, then score test once."""
        y_all, usable = self._up_labels(self.scores.push_return)
        settle_up, settle_ok = self._up_labels(self.scores.settlement_return)
        kind = "both"
        x_train, names = self.features.build(self.frame, self.history, train, cutoff, kind)
        x_val, _ = self.features.build(self.frame, self.history, val, cutoff, kind)
        x_test, _ = self.features.build(self.frame, self.history, test, cutoff, kind)
        train_rows = usable[train]
        if train_rows.sum() < 20 or self.metrics._single_class(y_all[train][train_rows]):
            return {}
        candidates = []
        for model_name in ("logit", "hgb"):
            model = self._fit(model_name, x_train[train_rows], y_all[train][train_rows], names)
            val_score = model.score(x_val)
            threshold = self._threshold_for_accuracy(y_all[val], val_score, usable[val])
            val_hat = val_score >= threshold
            acc = self._accuracy(val_hat, y_all[val], usable[val])
            candidates.append((acc, model_name, model, threshold))
        mom_val = self._momentum(val, cutoff)
        mom_acc = self._accuracy(mom_val, y_all[val], usable[val])
        best_acc, best_name, best_model, best_t = max(candidates, key=lambda item: item[0])
        if mom_acc > best_acc:
            test_hat = self._momentum(test, cutoff)
            chosen = "momentum"
            chosen_val = mom_acc
        else:
            test_hat = best_model.score(x_test) >= best_t
            chosen = best_name
            chosen_val = best_acc
        overall = self._accuracy_record(test_hat, y_all[test], usable[test])
        on_push = self._accuracy_record(
            test_hat, y_all[test], usable[test] & (self.scores.legacy[test] == 1)
        )
        return {
            "model": chosen,
            "val_accuracy": float(chosen_val),
            "momentum_val_accuracy": float(mom_acc),
            "test": overall,
            "on_legacy_push": on_push,
            "momentum_test": self._accuracy_record(
                self._momentum(test, cutoff), y_all[test], usable[test]
            ),
            "majority_test": self._majority(train, test, y_all, usable),
            "settlement_test": self._accuracy_record(test_hat, settle_up[test], settle_ok[test]),
        }

    def _threshold_for_accuracy(
        self, y: np.ndarray, score: np.ndarray, mask: np.ndarray
    ) -> float:
        """Pick a direction threshold on the validation rows.

        The grid is the score quantiles on the usable rows.
        The test rows are not in this grid.
        """
        if int(mask.sum()) == 0:
            return 0.5
        grid = np.quantile(score[mask], np.linspace(0.05, 0.95, 19))
        best_t = 0.5
        best_a = -1.0
        actual = y[mask]
        for threshold in np.unique(grid):
            pred = score >= threshold
            accuracy = float((pred[mask] == actual).mean())
            if accuracy > best_a:
                best_a = accuracy
                best_t = float(threshold)
        return best_t

    def _importance(self, task, model, val, labels, cutoff, kind, names) -> list[dict]:
        """Permute validation columns for the two lead cutoffs on 5-minute tasks.

        This explains the fitted model.
        It is not used to choose the model.
        """
        if self.frame.horizon != "5m" or cutoff not in (60, 10):
            return []
        if not isinstance(model, PipelineModel):
            return []
        if "legacy" not in task["name"]:
            return []
        try:
            return self._permute(model, val, labels, cutoff, kind, names)
        except Exception as exc:
            print(f"importance failed t-{cutoff} {exc}", flush=True)
            return []

    def _permute(self, model, val, labels, cutoff, kind, names) -> list[dict]:
        """Permute a validation sample and return the top columns."""
        y_val = labels[val]
        if self.metrics._single_class(y_val):
            return []
        take = np.arange(len(val))
        if len(val) > 1200:
            take = np.sort(np.random.default_rng(7).choice(len(val), 1200, replace=False))
        x_val, _ = self.features.build(self.frame, self.history, val[take], cutoff, kind)
        with threadpool_limits(limits=2):
            result = permutation_importance(
                model.pipeline,
                x_val,
                y_val[take],
                n_repeats=3,
                random_state=7,
                scoring="average_precision",
                n_jobs=1,
            )
        order = np.argsort(result.importances_mean)[::-1][:8]
        return [
            {"name": names[int(i)], "mean": float(result.importances_mean[int(i)])}
            for i in order
        ]

    def _momentum(self, rows: np.ndarray, cutoff: int) -> np.ndarray:
        """Predict up when the finished path is already up."""
        n_done = completed_bin_count(self.frame.horizon, cutoff)
        later = self.frame.bin_close[rows, n_done - 1]
        earlier = self.frame.open_px[rows]
        return later > earlier

    def _up_labels(self, returns: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Code a positive return as 1. A zero return is unusable."""
        usable = returns != 0
        up = (returns > 0).astype(np.int8)
        return up, usable

    def _accuracy(self, pred_up: np.ndarray, actual_up: np.ndarray, mask: np.ndarray) -> float:
        """Return accuracy on the usable rows. An empty mask returns zero."""
        if mask.sum() == 0:
            return 0.0
        return float((pred_up[mask] == actual_up[mask]).mean())

    def _accuracy_record(self, pred_up, actual_up, mask) -> dict:
        """Accuracy plus a Wilson interval."""
        n = int(mask.sum())
        if n == 0:
            return {"accuracy": None, "low": None, "high": None, "n": 0}
        correct = int((pred_up[mask] == actual_up[mask]).sum())
        low, high = ProportionInterval().wilson(correct, n)
        return {"accuracy": correct / n, "low": low, "high": high, "n": n, "correct": correct}

    def _majority(self, train, test, y_all, usable) -> dict:
        """Always predict the training majority direction."""
        train_up = y_all[train][usable[train]]
        if len(train_up) == 0:
            return {}
        guess_up = bool(train_up.mean() >= 0.5)
        pred = np.full(len(test), guess_up)
        record = self._accuracy_record(pred, y_all[test], usable[test])
        record["guess_up"] = guess_up
        return record

    def _best(self, rows: list[dict]) -> dict | None:
        """Pick the highest validation average precision."""
        usable = [
            row
            for row in rows
            if row.get("val_ap") is not None and np.isfinite(row["val_ap"])
        ]
        if not usable:
            return None
        return max(usable, key=lambda row: row["val_ap"])
