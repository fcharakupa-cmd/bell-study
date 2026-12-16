"""test_s5_fit.py -- the PyMC fit for S5, on generated data only (known truth, baseline-sized: 30 days x 7 trips).

Run:  python -P analysis/tests/test_s5_fit.py   (needs PyMC and ArviZ)
"""
import datetime as dt, os, sys, time
import numpy as np
import pandas as pd
from scipy.stats import t as student_t
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bell_s5 as S5

bad = 0
def check(name, ok, note=""):
    global bad
    bad += not ok; print(("PASS  " if ok else "FAIL  ") + name + (f"   [{note}]" if note else ""))

rng = np.random.default_rng(20261216)
slots = [f"07:{m:02d}" for m in (4, 12, 20, 28, 36, 44, 52)]; trip = np.array([1.0, 2.0, 0.0, 3.0, 1.5, 2.5, 4.0])
slack = dict(zip(slots, [40.0, 32.0, 24.0, 16.0, 8.0, 5.0, 2.0])); SD, SIG, NU = 1.5, 1.2, 8.0
days = [d.isoformat() for d in (dt.date(2030, 1, 7) + dt.timedelta(days=i) for i in range(60)) if d.weekday() < 5][:30]
def data(slots_, trip_):
    u = rng.normal(0, SD, len(days))
    return pd.DataFrame([(d, s, trip_[j] + u[i] + SIG * rng.standard_t(NU)) for i, d in enumerate(days) for j, s in enumerate(slots_)], columns=["date", "slot", "delay"])

df = data(slots, trip); t0 = time.time(); f = S5.fit(df); c = f["check"]; D = f["draws"]
print("check:", c, f"{time.time() - t0:.0f}s")
check("Arm A size: 4 chains, 2,000 or doubled draws, arrays the right shape", D["trip"].shape == (4 * c["draws_per_chain"], 7) and c["draws_per_chain"] in (2000, 4000))
check("R-hat <= 1.01 and bulk ESS >= 400 for every parameter", c["passes"], f"{c['rhat_max']:.4f}, {c['ess_bulk_min']:.0f}")
within = lambda v, truth: abs(v.mean() - truth) < 3 * v.std()
check("trip effects within 3 posterior SDs of truth", all(within(D["trip"][:, i], trip[i]) for i in range(7)))
check("day SD and residual scale within 3 posterior SDs of truth", within(D["sd_day"], SD) and within(D["sigma"], SIG), f"{D['sd_day'].mean():.2f}, {D['sigma'].mean():.2f}")
p = S5.success(D, f["slots"], slack)
for s in ("07:44", "07:52"):
    i = slots.index(s)
    for lab, z in (("median_day", 0.0), ("bad_day_p90", S5.Z90_DAY)):
        truth = student_t.cdf((slack[s] - trip[i] - z * SD) / SIG, NU); r = p[s][lab]; half = (r["ci95"][1] - r["ci95"][0]) / 2
        check(f"{s} {lab}: estimate close to truth", abs(r["p"] - truth) < 1.6 * half, f"{r['p']:.3f} vs {truth:.3f}, {r['ci95'][0]:.3f}-{r['ci95'][1]:.3f}")
f10 = S5.fit(df, scale=10.0); check("Half-Normal(10) sensitivity also fits", f10["check"]["passes"], str(f10["check"]))
for trial in range(2):
    one = data(["07:22"], [2.0]); f1 = S5.fit(one); print("one-trip arm:", f1["check"])
    check(f"Arm B size, data set {trial + 1}: the registered check passes", f1["check"]["passes"], f"{f1['check']['rhat_max']:.4f}, {f1['check']['ess_bulk_min']:.0f}")
    total = np.sqrt(f1["draws"]["sd_day"] ** 2 + f1["draws"]["sigma"] ** 2); check("   trip effect and total spread within 3 posterior SDs of truth", within(f1["draws"]["trip"][:, 0], 2.0) and within(total, np.hypot(SD, SIG)), f"{f1['draws']['trip'].mean():.2f}, {total.mean():.2f}")
check("Arm B size (one trip a day): the check is reported as it fell", f1["draws"]["trip"].shape[1] == 1 and f1["check"]["passes"] == (f1["check"]["rhat_max"] <= 1.01 and f1["check"]["ess_bulk_min"] >= 400))
print("ALL PASS" if not bad else f"{bad} FAILED"); sys.exit(1 if bad else 0)
