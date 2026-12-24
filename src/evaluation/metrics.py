"""Cutoffs from validation benign flows (D-09) and the metrics of D-12."""
from __future__ import annotations

import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score


def cutoff_for_fpr(val_benign_scores: np.ndarray, fpr: float) -> float:
    """Cutoff such that at most floor(fpr * n) validation benign flows score strictly above it.

    A flow raises an alarm when score > cutoff. Ties at the cutoff never alarm, so the
    validation FPR is <= the target."""
    s = np.sort(val_benign_scores)[::-1]
    k = int(np.floor(fpr * len(s)))              # allowed false positives on validation
    return float(s[min(k, len(s) - 1)])


def evaluate(cutoffs: dict[float, float], test_scores: np.ndarray, test_y: np.ndarray) -> dict:
    """Recall and realised FPR at each frozen cutoff, plus threshold-free metrics, on the test fold."""
    bot, ben = test_scores[test_y == 1], test_scores[test_y == 0]
    out = {"n_test_botnet": int(len(bot)), "n_test_benign": int(len(ben)),
           "pr_auc": float(average_precision_score(test_y, test_scores)),
           "roc_auc": float(roc_auc_score(test_y, test_scores))}
    for fpr, c in cutoffs.items():
        out[f"cutoff@{fpr:g}"] = c
        out[f"recall@{fpr:g}"] = float((bot > c).mean())
        out[f"realised_fpr@{fpr:g}"] = float((ben > c).mean())
    return out
