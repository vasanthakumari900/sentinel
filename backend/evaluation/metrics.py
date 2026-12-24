import math
import random
import re
import statistics
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple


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


def _validate_binary_labels_and_scores(
    y_true: Sequence[Any],
    y_score: Sequence[Any],
    *,
    require_probability_bounds: bool = False,
) -> Tuple[List[int], List[float]]:
    """
    Validates paired binary labels ({0, 1} / bool) and finite numeric scores.

    Raises ValueError on empty inputs, length mismatch, invalid label values,
    bool-typed scores, NaN, or +/-infinity. When `require_probability_bounds=True`,
    enforces 0.0 <= score <= 1.0.
    """
    if y_true is None or y_score is None:
        raise ValueError("y_true and y_score must not be None.")
    n_true = len(y_true)
    n_score = len(y_score)
    if n_true == 0 or n_score == 0:
        raise ValueError("y_true and y_score must be non-empty.")
    if n_true != n_score:
        raise ValueError(f"y_true and y_score lengths must match (got {n_true} vs {n_score}).")

    labels: List[int] = []
    scores: List[float] = []
    for idx, (raw_y, raw_s) in enumerate(zip(y_true, y_score)):
        if isinstance(raw_y, bool):
            label = 1 if raw_y else 0
        elif isinstance(raw_y, int) and raw_y in (0, 1):
            label = int(raw_y)
        else:
            raise ValueError(f"Invalid binary label at index {idx}: expected bool or 0/1.")

        if isinstance(raw_s, bool) or not isinstance(raw_s, (int, float)):
            raise ValueError(f"Invalid numeric score at index {idx}: expected finite real number.")
        val = float(raw_s)
        if not math.isfinite(val):
            raise ValueError(f"Non-finite score at index {idx}: NaN and Infinity are not permitted.")
        if require_probability_bounds and not (0.0 <= val <= 1.0):
            raise ValueError(f"Probability at index {idx} must lie in [0.0, 1.0] (got {val}).")
        labels.append(label)
        scores.append(val)
    return labels, scores


def _percentile_linear(sorted_values: List[float], q: float) -> float:
    """Linear-interpolated percentile in [0.0, 1.0] over a pre-sorted non-empty list."""
    if len(sorted_values) == 1:
        return sorted_values[0]
    pos = q * (len(sorted_values) - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_values[lo]
    frac = pos - lo
    return sorted_values[lo] + frac * (sorted_values[hi] - sorted_values[lo])


def compute_roc_auc(y_true: Sequence[Any], y_score: Sequence[Any]) -> Optional[float]:
    """
    Computes exact tie-aware ROC-AUC using the Mann-Whitney U rank statistic.

    Tied scores receive their average rank (matching scikit-learn's roc_auc_score).
    Returns None when only one class is present (ROC-AUC is undefined).
    """
    labels, scores = _validate_binary_labels_and_scores(y_true, y_score)
    n_pos = sum(labels)
    n_neg = len(labels) - n_pos
    if n_pos == 0 or n_neg == 0:
        return None

    paired = sorted(zip(scores, labels), key=lambda pair: pair[0])
    pos_rank_sum = 0.0
    i = 0
    n = len(paired)
    while i < n:
        j = i
        while j + 1 < n and paired[j + 1][0] == paired[i][0]:
            j += 1
        avg_rank = ((i + 1) + (j + 1)) / 2.0  # 1-based average rank for tie block
        pos_in_block = sum(paired[k][1] for k in range(i, j + 1))
        pos_rank_sum += pos_in_block * avg_rank
        i = j + 1

    u_stat = pos_rank_sum - (n_pos * (n_pos + 1) / 2.0)
    return round(u_stat / (n_pos * n_neg), 6)


def compute_pr_auc(y_true: Sequence[Any], y_score: Sequence[Any]) -> Optional[float]:
    """
    Computes tie-aware Average Precision (AP / step-wise PR-AUC):
        AP = sum_k (R_k - R_{k-1}) * P_k
    evaluated across distinct score thresholds in descending score order.

    Returns None when zero positive labels are present (PR-AUC is undefined).
    """
    labels, scores = _validate_binary_labels_and_scores(y_true, y_score)
    n_pos = sum(labels)
    if n_pos == 0:
        return None

    paired = sorted(zip(scores, labels), key=lambda pair: pair[0], reverse=True)
    tp = 0
    fp = 0
    prev_recall = 0.0
    ap = 0.0
    i = 0
    n = len(paired)
    while i < n:
        thr = paired[i][0]
        while i < n and paired[i][0] == thr:
            if paired[i][1] == 1:
                tp += 1
            else:
                fp += 1
            i += 1
        recall = tp / n_pos
        precision = tp / (tp + fp)
        ap += (recall - prev_recall) * precision
        prev_recall = recall
    return round(ap, 6)


def compute_brier_score(y_true: Sequence[Any], y_prob: Sequence[Any]) -> float:
    """
    Computes Brier score = mean((p_i - y_i)^2) for probabilities strictly in [0.0, 1.0].

    Note: Lower is better (0.0 = perfect calibration/discrimination).
    """
    labels, probs = _validate_binary_labels_and_scores(y_true, y_prob, require_probability_bounds=True)
    total_sq = sum((p - float(y)) ** 2 for y, p in zip(labels, probs))
    return round(total_sq / len(labels), 6)


def compute_ece(
    y_true: Sequence[Any],
    y_prob: Sequence[Any],
    n_bins: int = 10,
) -> Dict[str, Any]:
    """
    Computes Expected Calibration Error (ECE) and Maximum Calibration Error (MCE)
    using equal-width bins spanning [0.0, 1.0]. The final bin is closed on both ends.
    """
    if isinstance(n_bins, bool) or not isinstance(n_bins, int) or n_bins < 1:
        raise ValueError("n_bins must be a positive integer >= 1.")
    labels, probs = _validate_binary_labels_and_scores(y_true, y_prob, require_probability_bounds=True)
    total = len(labels)

    bin_buckets: List[List[Tuple[int, float]]] = [[] for _ in range(n_bins)]
    for y, p in zip(labels, probs):
        idx = min(n_bins - 1, int(p * n_bins))
        bin_buckets[idx].append((y, p))

    ece = 0.0
    mce = 0.0
    bin_reports: List[Dict[str, Any]] = []
    for idx, items in enumerate(bin_buckets):
        lo = idx / n_bins
        hi = (idx + 1) / n_bins
        count = len(items)
        if count == 0:
            bin_reports.append(
                {
                    "bin_index": idx,
                    "lower": round(lo, 4),
                    "upper": round(hi, 4),
                    "count": 0,
                    "mean_confidence": None,
                    "empirical_accuracy": None,
                    "abs_gap": None,
                }
            )
            continue
        mean_conf = sum(p for _, p in items) / count
        emp_acc = sum(y for y, _ in items) / count
        gap = abs(emp_acc - mean_conf)
        ece += (count / total) * gap
        mce = max(mce, gap)
        bin_reports.append(
            {
                "bin_index": idx,
                "lower": round(lo, 4),
                "upper": round(hi, 4),
                "count": count,
                "mean_confidence": round(mean_conf, 6),
                "empirical_accuracy": round(emp_acc, 6),
                "abs_gap": round(gap, 6),
            }
        )

    return {
        "ece": round(ece, 6),
        "mce": round(mce, 6),
        "n_bins": n_bins,
        "total": total,
        "bins": bin_reports,
    }


def sweep_thresholds(
    y_true: Sequence[Any],
    y_score: Sequence[Any],
    thresholds: Optional[Sequence[float]] = None,
) -> List[Dict[str, Any]]:
    """
    Evaluates binary classification metrics (predicted positive iff score >= threshold)
    across explicit finite thresholds or sorted unique observed scores.

    Undefined ratios (division by zero) are returned as None rather than fabricated zeroes.
    """
    labels, scores = _validate_binary_labels_and_scores(y_true, y_score)
    if thresholds is None:
        grid = sorted(set(scores), reverse=True)
    else:
        if len(thresholds) == 0:
            raise ValueError("thresholds must not be empty when supplied.")
        grid = []
        for idx, raw_t in enumerate(thresholds):
            if isinstance(raw_t, bool) or not isinstance(raw_t, (int, float)):
                raise ValueError(f"Invalid threshold at index {idx}: expected finite real number.")
            val_t = float(raw_t)
            if not math.isfinite(val_t):
                raise ValueError(f"Non-finite threshold at index {idx}.")
            grid.append(val_t)

    rows: List[Dict[str, Any]] = []
    for thr in grid:
        tp = sum(1 for y, s in zip(labels, scores) if y == 1 and s >= thr)
        tn = sum(1 for y, s in zip(labels, scores) if y == 0 and s < thr)
        fp = sum(1 for y, s in zip(labels, scores) if y == 0 and s >= thr)
        fn = sum(1 for y, s in zip(labels, scores) if y == 1 and s < thr)

        precision = tp / (tp + fp) if (tp + fp) > 0 else None
        recall = tp / (tp + fn) if (tp + fn) > 0 else None
        f1 = (
            (2.0 * precision * recall / (precision + recall))
            if (precision is not None and recall is not None and (precision + recall) > 0.0)
            else None
        )
        fpr = fp / (fp + tn) if (fp + tn) > 0 else None
        fnr = fn / (fn + tp) if (fn + tp) > 0 else None
        youden_j = (recall - fpr) if (recall is not None and fpr is not None) else None

        rows.append(
            {
                "threshold": round(thr, 6),
                "tp": tp,
                "tn": tn,
                "fp": fp,
                "fn": fn,
                "precision": round(precision, 6) if precision is not None else None,
                "recall": round(recall, 6) if recall is not None else None,
                "f1": round(f1, 6) if f1 is not None else None,
                "tpr": round(recall, 6) if recall is not None else None,
                "tar": round(recall, 6) if recall is not None else None,
                "fpr": round(fpr, 6) if fpr is not None else None,
                "far": round(fpr, 6) if fpr is not None else None,
                "fnr": round(fnr, 6) if fnr is not None else None,
                "frr": round(fnr, 6) if fnr is not None else None,
                "youden_j": round(youden_j, 6) if youden_j is not None else None,
            }
        )
    return rows


def compute_bootstrap_ci(
    y_true: Sequence[Any],
    y_score: Sequence[Any],
    metric_fn: Callable[[Sequence[int], Sequence[float]], Optional[float]],
    *,
    n_bootstrap: int = 1000,
    confidence: float = 0.95,
    seed: int = 42,
    stratified: bool = True,
    require_probability_bounds: bool = False,
) -> Dict[str, Any]:
    """
    Computes a deterministic percentile bootstrap confidence interval for `metric_fn`.

    When `stratified=True` and both classes exist, positives and negatives are resampled
    separately to preserve class prevalence and prevent degenerate single-class draws.
    Undefined replicates (metric_fn returning None) are counted and skipped rather than
    coerced to zero.
    """
    if isinstance(n_bootstrap, bool) or not isinstance(n_bootstrap, int) or n_bootstrap < 100:
        raise ValueError("n_bootstrap must be an integer >= 100.")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not (0.0 < float(confidence) < 1.0):
        raise ValueError("confidence must lie strictly in (0.0, 1.0).")
    labels, scores = _validate_binary_labels_and_scores(
        y_true, y_score, require_probability_bounds=require_probability_bounds
    )

    point_raw = metric_fn(labels, scores)
    point = float(point_raw) if (point_raw is not None and math.isfinite(float(point_raw))) else None
    if point is None:
        return {
            "point_estimate": None,
            "lower": None,
            "upper": None,
            "confidence": round(float(confidence), 4),
            "n_bootstrap": n_bootstrap,
            "valid_replicates": 0,
            "skipped_replicates": n_bootstrap,
            "seed": seed,
            "stratified": stratified,
        }

    rng = random.Random(seed)
    pos_idx = [i for i, y in enumerate(labels) if y == 1]
    neg_idx = [i for i, y in enumerate(labels) if y == 0]
    use_strat = bool(stratified and pos_idx and neg_idx)

    samples: List[float] = []
    skipped = 0
    n = len(labels)
    for _ in range(n_bootstrap):
        if use_strat:
            draw_idx = [rng.choice(pos_idx) for _ in range(len(pos_idx))] + [
                rng.choice(neg_idx) for _ in range(len(neg_idx))
            ]
        else:
            draw_idx = [rng.randrange(n) for _ in range(n)]
        draw_y = [labels[i] for i in draw_idx]
        draw_s = [scores[i] for i in draw_idx]
        val = metric_fn(draw_y, draw_s)
        if val is None or not math.isfinite(float(val)):
            skipped += 1
            continue
        samples.append(float(val))

    if not samples:
        return {
            "point_estimate": round(point, 6),
            "lower": None,
            "upper": None,
            "confidence": round(float(confidence), 4),
            "n_bootstrap": n_bootstrap,
            "valid_replicates": 0,
            "skipped_replicates": skipped,
            "seed": seed,
            "stratified": use_strat,
        }

    samples.sort()
    alpha = 1.0 - float(confidence)
    lo = _percentile_linear(samples, alpha / 2.0)
    hi = _percentile_linear(samples, 1.0 - alpha / 2.0)
    return {
        "point_estimate": round(point, 6),
        "lower": round(lo, 6),
        "upper": round(hi, 6),
        "confidence": round(float(confidence), 4),
        "n_bootstrap": n_bootstrap,
        "valid_replicates": len(samples),
        "skipped_replicates": skipped,
        "seed": seed,
        "stratified": use_strat,
    }
