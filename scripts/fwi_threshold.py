"""Fixed-threshold comparisons of numerical FWI, not source hazard classes."""

import math
import numpy as np


def threshold_labels(values, common_valid, threshold):
    values = np.asarray(values, dtype=float)
    valid = np.asarray(common_valid, dtype=bool)
    if values.ndim != 1 or values.shape != valid.shape:
        raise ValueError("FWI and common-cohort mask must be aligned one-dimensional arrays.")
    if not math.isfinite(threshold) or threshold < 0:
        raise ValueError("Threshold must be finite and nonnegative.")
    valid = valid & np.isfinite(values) & (values > 0)
    labels = np.full(len(values), "unknown", dtype="<U7")
    labels[valid] = np.where(values[valid] > threshold, "above", "below")
    return labels


def threshold_summary(labels):
    labels = np.asarray(labels)
    if labels.ndim != 1 or not np.isin(labels, ["above", "below", "unknown"]).all():
        raise ValueError("Unsupported fixed-threshold category.")
    n = len(labels)
    counts = {key:int((labels == key).sum()) for key in ["above", "below", "unknown"]}
    v = n-counts["unknown"]
    return {"mapped_buildings":n,"common_valid_buildings":v,"unknown_buildings":counts["unknown"],
        "class_counts":counts,
        "above_threshold_count":counts["above"], "at_or_below_threshold_count":counts["below"],
        "above_percent_of_common_valid":100*counts["above"]/v if v else None,
        "above_percent_of_mapped_inventory":100*counts["above"]/n if n else None,
        "coverage_percent":100*v/n if n else None,
        "category_percent_of_common_valid":{k:100*counts[k]/v if v else None for k in ["above","below"]}}
