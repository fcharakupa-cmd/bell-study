#!/usr/bin/env python3
"""compare_runs.py -- every figure that differs between run 1 and run 2, and every figure only one of them has (one CSV per arm).

Compares the registered results only: E1-E5, M1, the sensitivities, the capture bound and the monitoring set-up, wherever both
files have the same item. The 'cause' column is left empty: it is filled in by hand, from amendment R2, before anything is published.

USAGE: python -P analysis/compare_runs.py <run-1 folder> <run-2 folder> <output folder>
"""
import csv, json, os, sys

SKIP = {"run", "secondary", "mirror", "amended_rules", "other_readings", "monthly_instrument_rechecks"}      # new in run 2, or provenance


def flat(x, at=""):
    """{path: value}; records in a list are keyed by their slot, or their date and trip, so a moved row is not read as a changed one."""
    if isinstance(x, dict):
        return {k2: v2 for k, v in x.items() for k2, v2 in flat(v, f"{at}/{k}").items()}
    if isinstance(x, list):
        name = lambda v: v.get("slot") or " ".join(str(v[k]) for k in ("date", "trip_id") if k in v) if isinstance(v, dict) else ""
        key = lambda i, v: name(v) if name(v) and sum(name(w) == name(v) for w in x) == 1 else i
        return {k2: v2 for i, v in enumerate(x) for k2, v2 in flat(v, f"{at}/{key(i, v)}").items()} or {at: "[]"}
    return {at: x}


def differences(one, two, tol=1e-9):
    a, b = (flat({k: v for k, v in j.items() if k not in SKIP}) for j in (one, two)); rows = []
    for k in list(a) + [k for k in b if k not in a]:
        x, y = a.get(k, "(not in run 1)"), b.get(k, "(not in run 2)")
        num = all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (x, y))
        if (abs(x - y) > tol) if num else x != y:
            rows.append({"figure": k.lstrip("/"), "run_1": x, "run_2": y, "cause": ""})
    return rows


def main():
    one, two, out = sys.argv[1:4]; os.makedirs(out, exist_ok=True)
    for arm in ("A", "B"):
        j1, j2 = (json.load(open(os.path.join(d, n), encoding="utf-8")) for d, n in ((one, f"BELL02_check_{arm}.json"), (two, f"BELL02_run2_{arm}.json")))
        rows = differences(j1, j2)
        with open(os.path.join(out, f"run1_vs_run2_{arm}.csv"), "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, ["figure", "run_1", "run_2", "cause"]); w.writeheader(); w.writerows(rows)
        print(f"Arm {arm}: {len(rows)} differences written")


if __name__ == "__main__":
    main()
