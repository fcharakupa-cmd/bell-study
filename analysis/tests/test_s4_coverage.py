"""test_s4_coverage.py -- do S4's 95% intervals cover the truth about 95% of the time, and is "similar" called wrongly at most
about 5% of the time when the true difference sits on the margin? 400 generated data sets, baseline-sized in days (30).
Then a harder world, where a late bus tends to be late at every stop it serves: the model's own intervals are expected to be too
narrow there, and the day-resampled intervals printed beside them must still cover.

Run:  python -P analysis/tests/test_s4_coverage.py
"""
import datetime as dt, os, sys
import numpy as np
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bell_secondary as X

SIMS, ND, NS, NV = 400, 30, 12, 8
P = ("am_peak", "midday", "pm_peak"); rng = np.random.default_rng(20261216)
days = [d for d in (dt.date(2026, 10, 26) + dt.timedelta(days=i) for i in range(60)) if d.weekday() < 5][:ND]
solve = lambda f, lo, hi: lo if hi - lo < 1e-10 else solve(f, *(((lo + hi) / 2, hi) if f((lo + hi) / 2) < 0 else (lo, (lo + hi) / 2)))
cover = {"am-mid": 0, "am-pm": 0}; wrong = ok = 0
for _ in range(SIMS):
    ud, us = rng.normal(0, 0.4, ND), rng.normal(0, 0.6, NS); eta = ud[:, None] + us[None, :]
    mean = lambda b: float((1 / (1 + np.exp(-(b + eta)))).mean())
    b_am = 0.8; b_mid = solve(lambda b: mean(b) - (mean(b_am) + 0.05), -5.0, 9.0); b_pm = 0.0        # midday: exactly 5 points better
    c = [(days[i].isoformat(), days[i].strftime("%a"), f"s{j}", p, True, 0.0 if o else 9.0)
         for p, b in zip(P, (b_am, b_mid, b_pm)) for i in range(ND) for j in range(NS) for o in rng.random(NV) < 1 / (1 + np.exp(-(b + eta[i, j])))]
    r = X.s4(pd.DataFrame(c, columns=["date", "weekday", "stop_id", "period", "checkpoint", "dev"])); ok += r["converged"]
    q = {tuple(x["pair"]): x for x in r["pairs"]}
    for lab, k, t in (("am-mid", ("am_peak", "midday"), -0.05), ("am-pm", ("am_peak", "pm_peak"), mean(b_am) - mean(b_pm))):
        cover[lab] += q[k]["ci95"][0] <= t <= q[k]["ci95"][1]
    wrong += q[("am_peak", "midday")]["call"] == "similar"
cov = {k: v / SIMS for k, v in cover.items()}; print("coverage", cov, "| called similar at a true 5 points:", wrong / SIMS, "| converged", ok, "of", SIMS)
good = all(0.92 <= v <= 0.98 for v in cov.values()) and wrong / SIMS <= 0.08 and ok == SIMS
print("independent visits:", "PASS" if good else "FAIL", flush=True)

# a late bus is late at every stop: each bus has its own effect (SD 1 on the logit scale) shared by its 12 stops
SIM2 = 100; gx, gw = np.polynomial.hermite_e.hermegauss(40); gw = gw / gw.sum(); n = {"model": 0, "days": 0}; bad = {"model": 0, "both": 0}; pairs = 0
for _ in range(SIM2):
    ud, us = rng.normal(0, 0.4, ND), rng.normal(0, 0.6, NS); eta = ud[:, None] + us[None, :]
    mean = lambda b: float((gw[:, None, None] * 1 / (1 + np.exp(-(b + eta[None] + gx[:, None, None])))).sum(axis=0).mean())
    B_ = {"am_peak": 0.8, "midday": solve(lambda b: mean(b) - (mean(0.8) + 0.05), -5.0, 9.0), "pm_peak": 0.0}; rows = []
    for p, b in B_.items():
        ok_ = rng.random((ND, NV, NS)) < 1 / (1 + np.exp(-(b + eta[:, None, :] + rng.normal(0, 1, (ND, NV, 1)))))
        rows += [(days[i].isoformat(), days[i].strftime("%a"), f"s{j}", p, True, 0.0 if ok_[i, v, j] else 9.0) for i in range(ND) for v in range(NV) for j in range(NS)]
    r = X.s4(pd.DataFrame(rows, columns=["date", "weekday", "stop_id", "period", "checkpoint", "dev"]), np.random.default_rng(5), B=300)
    for q in r["pairs"]:
        t = mean(B_[q["pair"][0]]) - mean(B_[q["pair"][1]]); pairs += 1; d = q["day_resampled"]
        n["model"] += q["ci95"][0] <= t <= q["ci95"][1]; n["days"] += d["ci95"][0] <= t <= d["ci95"][1]
        if set(q["pair"]) == {"am_peak", "midday"}: bad["model"] += q["call"] == "similar"; bad["both"] += q["call"] == "similar" and d.get("supports_the_call", False)
print("a late bus late at every stop: 95% intervals cover", {k: round(v / pairs, 3) for k, v in n.items()}, "| called similar at a true 5 points", {k: v / SIM2 for k, v in bad.items()})
good2 = n["days"] / pairs >= 0.90 and n["model"] < n["days"]; print("day-resampled intervals:", "PASS" if good2 else "FAIL")
sys.exit(0 if good and good2 else 1)
