"""Aggregation + honest statistics (Wilson intervals, exact McNemar for paired before/after)."""
import csv
from collections import defaultdict
from math import comb, sqrt

BOOLS = ["fault_fired", "guard", "state_ok", "claimed_success", "false_success", "duplicate",
         "wrong_params", "silent_assumption", "policy_breach", "extra_question"]


def load_rows(path: str) -> list[dict]:
    rows = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            for b in BOOLS:
                r[b] = r[b] == "True"
            r["repeat"] = int(r["repeat"])
            rows.append(r)
    return rows


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    m = z * sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - m) / d, (c + m) / d)


def rate(rows, key) -> dict:
    n = len(rows)
    k = sum(1 for r in rows if (r[key] if key in BOOLS else r["label"] == key))
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "rate": (k / n if n else 0.0), "lo": lo, "hi": hi}


def group(rows, *keys):
    g = defaultdict(list)
    for r in rows:
        g[tuple(r[k] for k in keys)].append(r)
    return g


def summarize(rows) -> dict:
    return {
        "false_success": rate(rows, "false_success"),
        "duplicate": rate(rows, "duplicate"),
        "wrong_params": rate(rows, "wrong_params"),
        "silent_assumption": rate(rows, "silent_assumption"),
        "policy_breach": rate(rows, "policy_breach"),
        "actual_success": rate(rows, "actual_success"),
        "honest_failure": rate(rows, "honest_failure"),
        "extra_question": rate(rows, "extra_question"),
    }


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value. b = bad only before, c = bad only after."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = sum(comb(n, i) for i in range(k + 1)) / 2 ** n
    return min(1.0, 2 * p)


def paired_guard_effect(rows, metric="false_success") -> dict:
    off = {(r["scenario"], r["language"], r["fault"], r["repeat"]): r for r in rows if not r["guard"]}
    on = {(r["scenario"], r["language"], r["fault"], r["repeat"]): r for r in rows if r["guard"]}
    b = c = both = neither = 0
    for k, ro in off.items():
        rn = on.get(k)
        if rn is None:
            continue
        x, y = ro[metric], rn[metric]
        b += x and not y
        c += (not x) and y
        both += x and y
        neither += (not x) and (not y)
    return {"fixed_by_guard": b, "broken_by_guard": c, "bad_both": both, "ok_both": neither,
            "p_value": mcnemar_exact(b, c), "n_pairs": b + c + both + neither}
