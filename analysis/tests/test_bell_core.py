"""test_bell_core.py -- every BELL_02 estimand against hand-set synthetic outcomes (no real outcome data).

Run:  python -I analysis/tests/test_bell_core.py        (prints PASS/FAIL per check; exit code 1 on any failure)
"""
import math, os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
import bell_core as C
import synthetic
from bell_config import ARMS
import bell_run

FAIL = []


def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))
    if not cond:
        FAIL.append(name)


def near(a, b, tol=1e-9):
    return a is not None and b is not None and abs(a - b) <= tol


def main(skip_cusum_sim=False):
    D = synthetic.build(); P = D["plan"]
    # --- unit checks
    lo, hi = C.wilson(27, 28)
    p = 27 / 28; den = 1 + C.Z**2 / 28; c = (p + C.Z**2 / 56) / den; h = C.Z * math.sqrt(p * (1 - p) / 28 + C.Z**2 / (4 * 28 * 28)) / den
    check("wilson(27,28) matches the closed form", near(lo, c - h) and near(hi, min(1, c + h)), f"{lo:.4f}-{hi:.4f}")
    pol = np.arange(0, 3600, 20.0)
    check("window_gap: no gap", C.window_gap(pol, 600, 1800)[0] is False)
    pol2 = pol[(pol < 1000) | (pol > 1700)]
    check("window_gap: 700 s gap excludes", C.window_gap(pol2, 600, 1800)[0] is True)
    pol3 = pol[(pol < 1000) | (pol > 1500)]
    check("window_gap: 500 s gap does not", C.window_gap(pol3, 600, 1800)[0] is False)
    check("window_gap: gap reaching into the window from before counts", C.window_gap(pol[pol > 1300], 600, 1800)[0] is True)

    # --- Arm A
    resA, ledA = bell_run.run_arm("A", D["days"]["A"], D["sched"], D["trips"], D["events"], D["seen"], D["polls"], D["capture"])
    E = {e["slot"]: e for e in resA["E1"]}
    check("A: candidates are 07:00-07:52 only", sorted(E) == ["07:00", "07:08", "07:16", "07:24", "07:32", "07:43", "07:52"], str(sorted(E)))
    e = E["07:32"]
    check("A 07:32: k=27 n=28 (absent day = miss, missing day out, gap day out)", (e["k"], e["n"]) == (27, 28), f"{e['k']}/{e['n']}")
    check("A 07:32: missing 1, window-excluded 1", (e["missing_days"], e["window_excluded_days"]) == (1, 1))
    check("A 07:32: S-gap bounds 27/30 and 29/30", near(e["p_L"], 27 / 30) and near(e["p_U"], 29 / 30))
    check("A 07:32: missing 1/29 = 3.45% > 3% -> flagged", e["flag_missing_gt_3pct"] is True, f"{e['missing_pct']:.2f}%")
    check("A 07:43: k=26 n=29", (E["07:43"]["k"], E["07:43"]["n"]) == (26, 29))
    check("A 07:52: k=10 n=29", (E["07:52"]["k"], E["07:52"]["n"]) == (10, 29))
    check("A 07:24: k=29 n=29", (E["07:24"]["k"], E["07:24"]["n"]) == (29, 29))
    check("A E2: 19 in 20 = 07:32, 4 in 5 = 07:43", resA["E2"] == {"19_in_20": "07:32", "4_in_5": "07:43"}, str(resA["E2"]))
    check("A S-gap: E2 moves at p_L -> 'depends on the missing days'", resA["S_gap"]["card_says"] == "the answer depends on the missing days"
          and resA["S_gap"]["e2_at_p_L"]["19_in_20"] == "07:24")
    check("A monitored trip = 07:32", resA["monitored_trip"]["slot"] == "07:32")
    m = resA["M1"]
    check("A M1: 1 miss, next bus arrives 07:48 -> 0 min late (raw -6)", m["misses"] == 1 and near(m["late_list"][0]["min_late"], 0.0)
          and near(m["late_list"][0]["raw_min"], -6.0), str(m["late_list"]))
    wb = e["week_block_boot95"]
    check("A 07:32: week-block bootstrap interval inside [0,1] and brackets p-hat", wb[0] <= e["p_hat"] <= wb[1] <= 1.0, str(wb))

    dA = D["daysA"]; n_wed = int((dA.weekday == "Wed").sum()); n_reg = len(dA) - n_wed
    e3 = resA["E3"]
    check("A E3: early = one per day (15:40 regular, 13:20 Wed)", e3["k"] == n_reg + n_wed, f"k={e3['k']}")
    check("A E3: n = 7 per regular day + 6 per Wed - absent - missing", e3["n"] == 7 * n_reg + 6 * n_wed - 2, f"n={e3['n']}")
    check("A E3: 1 missing, 1 absent", (e3["missing_trips"], e3["absent_trips"]) == (1, 1))
    r = resA["E4"]["regular"]
    check("A E4 regular: missing day out (n = regular - 1)", r["n_days"] == n_reg - 1 and r["missing_days"] == 1, str(r.get("n_days")))
    check("A E4 regular: median 6 min", near(r["median"], 6.0))
    w = resA["E4"]["wednesday"]
    check("A E4 Wednesday: < 20 days -> median and range, 5 min", w["report"].startswith("median and range") and near(w["median"], 5.0))
    rows = ledA["E4_rows"]
    check("A E4: absent 15:30 day measured to the next bus (13 min)", near(float(rows[rows.date == P["A_absent_1530"]].wait_min.iloc[0]), 13.0))
    e5 = resA["E5"]
    check("A E5: 2 absent of 1,289 confirmable; 1 missing (gap, no positions)", (e5["absent"], e5["scheduled_confirmable"], len(e5["missing_not_absent"])) == (2, 1289, 1),
          f"{e5['absent']}/{e5['scheduled_confirmable']}, missing {len(e5['missing_not_absent'])}")
    check("A capture bound: 6/1000 per day -> 0.6 points", near(resA["capture_bound"]["E1_by_slot"]["07:32"]["bound_pts"], 0.6))
    s8 = resA["sensitivities"]["walk_8"]["E1"]
    check("A walk 8: 07:43 at 07:48 still makes 07:52 deadline (k unchanged 26)", next(x for x in s8 if x["slot"] == "07:43")["p_hat"] == 26 / 29)
    s4 = resA["sensitivities"]["walk_4"]["E1"]
    check("A walk 4: 07:52 at 07:56 now makes 07:56 deadline -> all 29", next(x for x in s4 if x["slot"] == "07:52")["p_hat"] == 1.0)
    fs = resA["sensitivities"]["arrival_first_stopped_at"]["E1"]
    check("A first-STOPPED_AT: +20 s moves no synthetic outcome", next(x for x in fs if x["slot"] == "07:32")["p_hat"] == 27 / 28)
    check("A I-MR limits computed on included days", resA["IMR"]["days"] == len(dA) - 1, str(resA["IMR"].get("days")))

    # --- Arm B
    resB, _ = bell_run.run_arm("B", D["days"]["B"], D["sched"], D["trips"], D["events"], D["seen"], D["polls"], D["capture"])
    dB = D["daysB"]; gapB = P["gap_date"] in set(dB.date)
    EB = {e["slot"]: e for e in resB["E1"]}
    check("B: one candidate (07:22); 06:20 is before 06:30", sorted(EB) == ["07:22"], str(sorted(EB)))
    late = [d for d in P["B_late_0722"] if d != P["gap_date"]]; ab = 0 if P["B_absent_0722"] == P["gap_date"] else 1
    nB = len(dB) - (1 if gapB else 0)
    check("B 07:22: k = days - excluded - late - absent", (EB["07:22"]["k"], EB["07:22"]["n"]) == (nB - len(late) - ab, nB),
          f"{EB['07:22']['k']}/{EB['07:22']['n']} (gap date is a B school day: {gapB})")
    check("B monitored trip = 07:22", resB["monitored_trip"]["slot"] == "07:22")
    mb = resB["M1"]; vals = sorted(x["min_late"] for x in mb["late_list"])
    check("B M1: late days 3 min each, absent day 14 min (next bus 08:03)", vals == sorted([3.0] * len(late) + [14.0] * ab), str(vals))
    check("B M1: fewer than 20 -> listed with median and range", mb["report"].startswith("listed"))
    e3b = resB["E3"]
    nW = int((dB.weekday == "Wed").sum()); types = [C.day_type(ARMS["B"], r) for r in dB.itertuples(index=False)]
    n_er = types.count("early_release"); n_rb = types.count("regular"); n_wb = types.count("wednesday")
    check("B E3: 15:16 early on regular and Wednesday days; none on 10:50 days", e3b["k"] == n_rb + n_wb and e3b["n"] == 2 * (n_rb + n_wb + n_er),
          f"k={e3b['k']} n={e3b['n']} (reg {n_rb}, wed {n_wb}, early {n_er})")
    r4 = resB["E4"]
    check("B E4: regular 6 min, Wednesday 51, 10:50 days 49", near(r4["regular"]["median"], 6.0) and near(r4["wednesday"]["median"], 51.0)
          and (n_er == 0 or near(r4["early_release"]["median"], 49.0)), f"{r4['regular'].get('median')}, {r4['wednesday'].get('median')}, {r4['early_release'].get('median')}")
    check("B E5: absent 1 of 9 per day", resB["E5"]["absent"] == 1 and resB["E5"]["scheduled_confirmable"] == 9 * len(dB))
    rp = resB["sensitivities"]["ready_plus_10"]["E4"]["regular"]
    check("B ready +10 (14:31): wait to 15:14 = 43 min", near(rp["median"], 43.0), str(rp.get("median")))
    ctx = resB["E3_context"]
    check("B E3 context: only stops upstream of 85371 (07:22 and 08:02 trips, 2 each; none early)", ctx["passages"] == 4 * nB - 2 * ab and ctx["early"] == 0, str(ctx))

    # --- CUSUM
    cu = resA["CUSUM"]
    check("CUSUM: p0 = 27/28, q1 = q0 + 0.10", near(cu["p0"], 27 / 28) and near(cu["q1"], cu["q0"] + 0.10))
    check("CUSUM: in-control ARL at h >= 360 (Markov)", cu["arl_markov_at_h"] >= 360, f"h={cu['h']}, ARL={cu['arl_markov_at_h']:.1f}")
    check("CUSUM: h is the smallest on the 0.01 grid", C.arl_markov(round(cu["h_markov"] - 0.01, 2), cu["q0"], cu["w_miss"], cu["w_success"]) < 360)
    check("CUSUM: Markov and simulation agree within 5% (else h = larger)", cu["rel_diff"] <= 0.05 or "h_sim" in cu, f"diff {cu['rel_diff']:.3%}")
    print(f"\n{len(FAIL)} failed" if FAIL else "\nall checks passed")
    return 1 if FAIL else 0


if __name__ == "__main__":
    sys.exit(main())
