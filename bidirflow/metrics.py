"""Ranking metrics (no scikit-learn dependency)."""

import numpy as np


def _rank_avg(x):
    order = np.argsort(x, kind="mergesort")
    ranks = np.empty(x.size, dtype=np.float64)
    xs = x[order]
    i = 0
    while i < xs.size:
        j = i
        while j + 1 < xs.size and xs[j + 1] == xs[i]:
            j += 1
        ranks[order[i:j + 1]] = (i + j) / 2.0 + 1.0
        i = j + 1
    return ranks


def roc_auc(scores, labels):
    labels = np.asarray(labels, dtype=bool)
    npos, nneg = labels.sum(), (~labels).sum()
    if npos == 0 or nneg == 0:
        return float("nan")
    r = _rank_avg(np.asarray(scores, dtype=np.float64))
    return float((r[labels].sum() - npos * (npos + 1) / 2.0) / (npos * nneg))


def average_precision(scores, labels):
    labels = np.asarray(labels, dtype=bool)
    if labels.sum() == 0:
        return float("nan")
    # random tie-breaking would be fairer, but ties at the top are rare for continuous scores;
    # put negatives first among ties (pessimistic)
    order = np.lexsort((labels, -np.asarray(scores, dtype=np.float64)))
    hits = labels[order]
    cum = np.cumsum(hits)
    prec = cum / np.arange(1, hits.size + 1)
    return float(prec[hits].sum() / labels.sum())


def precision_recall_at_k(scores, labels, k):
    labels = np.asarray(labels, dtype=bool)
    order = np.lexsort((labels, -np.asarray(scores, dtype=np.float64)))[:k]
    tp = labels[order].sum()
    return float(tp / k), float(tp / max(labels.sum(), 1))


def summarize(scores, labels, k=None):
    labels = np.asarray(labels, dtype=bool)
    k = k or int(labels.sum())
    p, r = precision_recall_at_k(scores, labels, k)
    return {"AP": average_precision(scores, labels), "AUC": roc_auc(scores, labels),
            "P@k": p, "R@k": r, "k": k}


def overlap_at_k(a, b, k=100):
    """Fraction of the top-k items under score a (sketch) that are also in the exact
    top-k under score b, ties included (an item counts if b >= the k-th largest b)."""
    a, b = np.asarray(a), np.asarray(b)
    thr = np.partition(b, -k)[-k]
    return float((b[np.argsort(-a)[:k]] >= thr).mean())
