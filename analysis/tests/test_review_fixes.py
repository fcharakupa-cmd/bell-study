"""test_review_fixes.py -- checks for the fixes made after the 2026-12-14 review (synthetic and hand-set data only).

Run:  python analysis/tests/test_review_fixes.py   (set BELL_PROJECT_DIR to the folder holding the school calendars)
"""
import math, os, sys, types
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
import bell_core as C
import bell_run as R
import synthetic
from bell_config import ARMS, BASELINE, DEP_BIAS_S

FAIL = []
def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))
    if not cond: FAIL.append(name)


D = synthetic.build(); P = D["plan"]; A = ARMS["A"]; B = ARMS["B"]
daysA, daysB = D["daysA"], D["daysB"]
schedA = D["sched"][D["sched"].route_id == "1"]
pres = C.Presence(D["seen"], D["polls"])

# 1 · first-STOPPED_AT sensitivity keeps interpolated passages (rule 2 still applies)
ev_df = D["events"].copy()
d0 = daysA.date.iloc[0]; tid = f"A_AM_0743_{d0}"
m = (ev_df.trip_id == tid) & (ev_df.stop_id == "102")
ev_df.loc[m, "method"] = "interpolated"; ev_df.loc[m, "first_sa"] = np.nan
ev = C.event_lookup(ev_df)
_, o_arr = C.e1_outcomes(A, daysA, schedA, D["trips"], ev, pres, D["polls"])
_, o_fs = C.e1_outcomes(A, daysA, schedA, D["trips"], ev, pres, D["polls"], arrival="first_sa")
r_arr = o_arr[(o_arr.date == d0) & (o_arr.trip_id == tid)].iloc[0]; r_fs = o_fs[(o_fs.date == d0) & (o_fs.trip_id == tid)].iloc[0]
check("first-STOPPED_AT: an interpolated passage keeps its interpolated time (outcome, not 'missing')",
      r_fs.outcome == r_arr.outcome and r_fs.outcome in (0, 1), f"arr {r_arr.outcome} / first_sa {r_fs.outcome}")
check("arrival_of: stopped_at event uses first_sa (20 s later than arr)",
      C.arrival_of(ev[(daysA.date.iloc[1], f"A_AM_0743_{daysA.date.iloc[1]}", "102")], "first_sa")
      - C.arrival_of(ev[(daysA.date.iloc[1], f"A_AM_0743_{daysA.date.iloc[1]}", "102")], "arr") == 20)

# 2 · M1's 20-miss switch counts misses, and gives intervals from 20 misses
def fake_outc(n_miss, n_ok, unknown):
    rows = []; dates = list(daysA.date)
    for i in range(n_miss + n_ok):
        rows.append({"slot": "07:32", "date": dates[i], "trip_id": f"A_AM_0732_{dates[i]}", "outcome": 0 if i < n_miss else 1})
    return pd.DataFrame(rows), set(dates[:unknown])
o, unk = fake_outc(20, 5, 1)
# make the first miss day have no later arrival at the stop: drop every AM event at 102 that day
ev2 = {k: v for k, v in ev.items() if not (k[0] in unk and k[2] == "102")}
r = C.m1(A, daysA, schedA, ev2, o, "07:32", rng=np.random.default_rng(1))
check("M1: 20 misses with 1 unknown -> mean and p95 (counts misses, not misses with a later arrival)",
      r["misses"] == 20 and len(r["misses_without_later_arrival"]) == 1 and r["report"] == "mean and 95th percentile", r["report"])
check("M1: mean and p95 come with 95% intervals", r["mean_boot95"][0] is not None and r["p95_boot95"][0] is not None
      and r["mean_boot95"][0] <= r["mean"] <= r["mean_boot95"][1], str(r["mean_boot95"]))
o, _ = fake_outc(19, 5, 0)
check("M1: 19 misses -> listed with median and range", C.m1(A, daysA, schedA, ev, o, "07:32")["report"].startswith("listed"))

# 3 · capture bound: one day set per slot, with day-varying capture
cap = {d: (1000, i % 7) for i, d in enumerate(sorted(set(daysA.date) | set(daysB.date)))}
resA, _ = R.run_arm("A", D["days"]["A"], D["sched"], D["trips"], D["events"], D["seen"], D["polls"], cap)
cb = resA["capture_bound"]["E1_by_slot"]
_, outc = C.e1_outcomes(A, daysA, schedA, D["trips"], C.event_lookup(D["events"]), pres, D["polls"])
for sl in ("07:32", "07:00"):
    inc = sorted(set(outc[(outc.slot == sl) & outc.outcome.isin([0, 1])].date))
    exp = 100.0 * sum(cap[d][1] for d in inc) / sum(cap[d][0] for d in inc)
    check(f"capture bound {sl}: over that slot's own included days ({len(inc)})", abs(cb[sl]["bound_pts"] - exp) < 1e-9, f"{cb[sl]['bound_pts']:.4f}")
check("capture bound: 07:32 and 07:00 use different day sets (absent/missing vs no-positions days differ)",
      cb["07:32"]["bound_pts"] != cb["07:00"]["bound_pts"])
check("capture bound: E2 lines point to their slot's bound", resA["capture_bound"]["E2"]["19_in_20"] == cb[resA["E2"]["19_in_20"]])

# 4 · departure bias: sign and size (Track B - agency = -0.371 min -> read departures 22.3 s later)
check("DEP_BIAS_S pinned at -22.26 s", DEP_BIAS_S == -22.26)
e = types.SimpleNamespace(dep=1000.0 - 70.0)
check("bias sign: 70 s early is 'early' at base, 47.7 s early after the shift (not early)",
      (e.dep - 0.0) < 1000.0 + C.EARLY_MIN * 60 and not ((e.dep - DEP_BIAS_S) < 1000.0 + C.EARLY_MIN * 60))

# 5 · ties
check("E3 tie: exactly 1.0 min early is not early (strict)", not ((1000.0 - 60.0) < 1000.0 + C.EARLY_MIN * 60))
est = [{"slot": "07:32", "ref_min": 452, "p_hat": 0.95}, {"slot": "07:43", "ref_min": 463, "p_hat": 0.80}, {"slot": "07:52", "ref_min": 472, "p_hat": 0.7999}]
check("E2 ties: p-hat exactly 0.95 and 0.80 meet their lines", C.e2(est) == {"19_in_20": "07:32", "4_in_5": "07:43"})
est2 = [{"slot": "07:00", "ref_min": 420, "p_hat": 0.7}, {"slot": "07:08", "ref_min": 428, "p_hat": 0.7}]
check("monitored trip tie on highest p-hat -> the earlier trip", C.monitored_trip(est2, "A")[0] == "07:00")
check("3% rule: exactly 3.0% is not flagged", not (3.0 > C.FLAG_PCT))
rowB = daysB[daysB.dismissal == B["regular_dismissal"]].iloc[0]
Rb = C.ready_time(B, rowB, B["walk"])
sb = pd.DataFrame({"date": rowB.date, "trip_id": ["x1", "x2", "x3"], "stop_id": B["stop_pm"], "sched_dep": [Rb, Rb + 600, Rb + 1200],
                   "sched_arr": [Rb, Rb + 600, Rb + 1200], "route_id": "52"})
check("IC-2 tie: a departure exactly at the ready time counts (first of the two)", list(C.dismissal_trips(B, rowB, sb).trip_id) == ["x1", "x2"])

# 6 · slot labels
cands = pd.DataFrame({"date": ["2026-11-02", "2026-11-03"], "trip_id": ["a", "b"], "t_min": [419.6, 419.7]})
check("slot label from the rounded minute: 419.6 -> 07:00", C.assign_slots(cands)[0]["slot"] == "07:00")
cands = pd.DataFrame({"date": ["2026-11-02", "2026-11-02"], "trip_id": ["a", "b"], "t_min": [420.0, 420.4]})
labs = [s["slot"] for s in C.assign_slots(cands)]
check("two slots on one day never share a label", len(set(labs)) == 2, str(labs))

# 7 · empty arm, every window excluded
empty = schedA.iloc[0:0]
slots, oc = C.e1_outcomes(A, daysA, empty, D["trips"], ev, pres, D["polls"])
check("empty arm: no slots, E2 empty, no monitored trip", slots == [] and C.e2(C.e1_estimates(oc, slots, np.random.default_rng(1))) == {"19_in_20": None, "4_in_5": None}
      and C.monitored_trip([], "A")[0] is None)
nopoll = {d: np.array([]) for d in D["polls"]}
slots, oc = C.e1_outcomes(A, daysA, schedA, D["trips"], ev, pres, nopoll)
est = C.e1_estimates(oc, slots, np.random.default_rng(1))
check("every window excluded: n = 0, p-hat None, Wilson None, S-gap bounds 0 and 1",
      all(e["n"] == 0 and e["p_hat"] is None and list(e["wilson95"]) == [None, None] and e["p_L"] == 0 and e["p_U"] == 1 for e in est))
check("every window excluded: E3 and E4 measure nothing", C.e3(A, daysA, schedA, D["trips"], ev, pres, nopoll, np.random.default_rng(1))["n"] == 0
      and C.e4(A, daysA, schedA, D["trips"], ev, pres, nopoll, np.random.default_rng(1))["regular"]["n_days"] == 0)

# 8 · blank dismissal day is listed, not dropped
dA = daysA.copy(); dA.loc[dA.index[0], "dismissal"] = ""
r3 = C.e3(A, dA, schedA, D["trips"], ev, pres, D["polls"], np.random.default_rng(1))
r4 = C.e4(A, dA, schedA, D["trips"], ev, pres, D["polls"], np.random.default_rng(1))
check("blank dismissal: listed in E3 and E4", r3["days_without_dismissal_time"] == [dA.date.iloc[0]] and r4["days_without_dismissal_time"] == [dA.date.iloc[0]])

# 9 · CUSUM: independent ARL reference, undefined case
# weights +1 / -1, h = 2.5: states S = 0, 1, 2; a miss at S = 2 alarms; a success steps down one (floored at 0).
# By hand with q = 0.1, p = 0.9:  L0 = 1 + q L1 + p L0;  L1 = 1 + q L2 + p L0;  L2 = 1 + p L1
#   -> L0 = 10 + L1;  0.91 L1 = 1.1 + 0.9 L0  ->  0.01 L0 = 10.2  ->  L0 = 1020 exactly.
# (First version of this test said 1110: it wrongly sent a success at S = 2 back to 0. Corrected 2026-12-14.)
a_mc = C.arl_markov(2.5, 0.1, 1.0, -1.0)
check("ARL reference: Markov chain gives 1020 for weights +1/-1, h 2.5, q 0.1", abs(a_mc - 1020) / 1020 < 0.005, f"{a_mc:.1f}")
a_sim = C.arl_sim(2.5, 0.1, 1.0, -1.0, runs=20_000, seed=7)
check("ARL reference: simulation within 3% of 1020", abs(a_sim - 1020) / 1020 < 0.03, f"{a_sim:.1f}")
u = C.cusum_h(0.10)
check("CUSUM: p0 <= 0.10 -> reported undefined, no crash", u["defined"] is False, u.get("why", ""))

# 10 · anchor coverage context (hand-set instrument metrics)
anc = {d: {"102": (10, 9), "72": (8, 8)} for d in daysA.date}
resA2, _ = R.run_arm("A", D["days"]["A"], D["sched"], D["trips"], D["events"], D["seen"], D["polls"], D["capture"], anchor=anc)
ac = resA2["anchor_coverage_context"]
check("anchor coverage: pooled over the arm's baseline school days", ac["102"]["crossings"] == 10 * len(daysA) and abs(ac["102"]["coverage"] - 0.9) < 1e-12
      and ac["72"]["coverage"] == 1.0 and ac["102"]["days_without_record"] == [])

print(f"\n{len(FAIL)} failed" if FAIL else "\nall checks passed")
sys.exit(1 if FAIL else 0)
