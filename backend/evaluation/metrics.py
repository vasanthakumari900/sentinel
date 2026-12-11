import math
import re
import statistics
from typing import Any, Dict, List, Optional, Sequence


def normalize_whitespace(text: Optional[str]) -> str:
    if not text:
        return ""
    return re.sub(r"\s+", " ", str(text)).strip()


def levenshtein_distance(seq1: Sequence[Any], seq2: Sequence[Any]) -> int:
    """Computes exact Wagner-Fischer Levenshtein edit distance."""
    n, m = len(seq1), len(seq2)
    if n == 0:
        return m
    if m == 0:
        return n
    prev = list(range(m + 1))
    for i, item1 in enumerate(seq1, start=1):
        curr = [i] + [0] * m
        for j, item2 in enumerate(seq2, start=1):
            cost = 0 if item1 == item2 else 1
            curr[j] = min(
                prev[j] + 1,      # deletion
                curr[j - 1] + 1,  # insertion
                prev[j - 1] + cost,  # substitution
            )
        prev = curr
    return prev[m]


def compute_cer(reference: str, hypothesis: str) -> float:
    """Computes Character Error Rate (CER) on whitespace-normalized strings."""
    ref = normalize_whitespace(reference)
    hyp = normalize_whitespace(hypothesis)
    if not ref:
        return 0.0 if not hyp else 1.0
    dist = levenshtein_distance(list(ref), list(hyp))
    return round(dist / len(ref), 6)


def compute_wer(reference: str, hypothesis: str) -> float:
    """Computes Word Error Rate (WER) on whitespace-tokenized strings."""
    ref_tokens = normalize_whitespace(reference).split()
    hyp_tokens = normalize_whitespace(hypothesis).split()
    if not ref_tokens:
        return 0.0 if not hyp_tokens else 1.0
    dist = levenshtein_distance(ref_tokens, hyp_tokens)
    return round(dist / len(ref_tokens), 6)


def compute_binary_metrics(y_true: List[bool], y_pred: List[bool]) -> Dict[str, Any]:
    """Computes confusion matrix and standard binary classification metrics."""
    if len(y_true) != len(y_pred):
        raise ValueError("y_true and y_pred lengths must match.")

    tp = sum(1 for yt, yp in zip(y_true, y_pred) if yt and yp)
    tn = sum(1 for yt, yp in zip(y_true, y_pred) if (not yt) and (not yp))
    fp = sum(1 for yt, yp in zip(y_true, y_pred) if (not yt) and yp)
    fn = sum(1 for yt, yp in zip(y_true, y_pred) if yt and (not yp))
    total = len(y_true)

    accuracy = (tp + tn) / total if total > 0 else None
    precision = tp / (tp + fp) if (tp + fp) > 0 else None
    recall = tp / (tp + fn) if (tp + fn) > 0 else None
    f1_score = (
        (2.0 * precision * recall / (precision + recall))
        if (precision is not None and recall is not None and (precision + recall) > 0)
        else None
    )
    fpr = fp / (fp + tn) if (fp + tn) > 0 else None
    fnr = fn / (fn + tp) if (fn + tp) > 0 else None

    def _pct_or_none(val: Optional[float]) -> Optional[float]:
        return round(val * 100.0, 2) if val is not None else None

    return {
        "total": total,
        "positives": tp + fn,
        "negatives": tn + fp,
        "tp": tp,
        "tn": tn,
        "fp": fp,
        "fn": fn,
        "accuracy_pct": _pct_or_none(accuracy),
        "precision_pct": _pct_or_none(precision),
        "recall_pct": _pct_or_none(recall),
        "f1_score_pct": _pct_or_none(f1_score),
        "false_positive_rate_pct": _pct_or_none(fpr),
        "false_negative_rate_pct": _pct_or_none(fnr),
    }


def compute_timing_stats(latencies_ms: List[float]) -> Dict[str, float]:
    if not latencies_ms:
        return {"count": 0, "total_ms": 0.0, "mean_ms": 0.0, "median_ms": 0.0, "p95_ms": 0.0, "max_ms": 0.0}
    ordered = sorted(latencies_ms)
    p95_idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return {
        "count": len(ordered),
        "total_ms": round(sum(ordered), 2),
        "mean_ms": round(statistics.mean(ordered), 3),
        "median_ms": round(statistics.median(ordered), 3),
        "p95_ms": round(ordered[p95_idx], 3),
        "max_ms": round(ordered[-1], 3),
    }
