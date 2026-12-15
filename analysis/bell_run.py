#!/usr/bin/env python3
"""bell_run.py -- The Bell Study: BELL_02 analysis runner (first answer cards, both arms).

BLIND GUARD. Two modes only:
  --synthetic            run every estimand on generated data (tests/synthetic.py). Never touches real files.
  --scored-run           the ONE scored run on the baseline (data assembly in bell_scored.py, which calls guard()). Refuses to
                         start unless analysis/OSF_TIMESTAMP.txt names B4, R1 and the pre-outcome note with an ISO time, the
                         code tag is given (--code-tag), the working tree is clean at that tag, and the tag is on the remote.
Any other invocation exits without reading data.

Outputs (scored run): <out>/BELL02_check_<arm>.json (the check file) and per-day ledgers (CSV).
"""
import argparse, datetime as dt, json, os, re, subprocess, sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bell_core as C
from bell_config import ARMS, BASELINE, DEP_BIAS_S, SEED

TS_PATH = os.path.join(HERE, "OSF_TIMESTAMP.txt")


def run_arm(key, days_all, sched, trips, events, seen, polls, capture, dep_bias_s=DEP_BIAS_S, anchor=None):
    arm = ARMS[key]; rng = np.random.default_rng(SEED)
    days = C.school_days(days_all, *BASELINE[key])
    sched_r = sched[sched.route_id == arm["route"]]
    pres = C.Presence(seen, polls)
    ev = C.event_lookup(events)
    out = {"arm": key, "name": arm["name"], "baseline": BASELINE[key], "school_days": int(len(days))}

    slots, outc = C.e1_outcomes(arm, days, sched_r, trips, ev, pres, polls)
    est = C.e1_estimates(outc, slots, rng)
    out["E1"] = est
    out["E1_slots"] = [{k: v for k, v in s.items() if k != "members"} for s in slots]
    out["E2"] = C.e2(est)
    out["S_gap"] = C.sgap_verdict(est)
    reg = arm.get("registered_trip")
    trip, why = C.monitored_trip(est, key, int(reg[:2]) * 60 + int(reg[3:]) if reg else None)
    out["monitored_trip"] = {"slot": trip, "why": why}
    out["M1"] = C.m1(arm, days, sched_r, ev, outc, trip, rng=np.random.default_rng(SEED)) if trip else None

    e3 = C.e3(arm, days, sched_r, trips, ev, pres, polls, rng)
    out["E3"] = {k: v for k, v in e3.items() if k != "rows"}
    out["E3_context"] = C.e3_context(arm, days, sched_r, events, polls)
    e4 = C.e4(arm, days, sched_r, trips, ev, pres, polls, rng)
    out["E4"] = {k: v for k, v in e4.items() if k != "rows"}
    out["E5"] = C.e5(arm, days, trips, pres, rng)

    # capture bound beside every share, over exactly that estimate's included days (pre-outcome note 2): one day set per
    # candidate trip, never the union across trips (review 2026-12-14)
    by_slot = {s["slot"]: C.capture_bound(capture, sorted(set(outc[(outc.slot == s["slot"]) & outc.outcome.isin([0, 1])].date)))
               for s in slots}
    r3, r4 = e3["rows"], e4["rows"]
    out["capture_bound"] = {
        "E1_by_slot": by_slot,
        "E2": {line: (by_slot.get(sl) if sl else None) for line, sl in out["E2"].items()},
        "M1": by_slot.get(trip) if trip else None,
        "E3": C.capture_bound(capture, sorted(set(r3[r3.status.isin(["early", "not_early"])].date)) if len(r3) else []),
        "E4": {t: C.capture_bound(capture, sorted(set(r4[(r4.type == t) & (r4.status == "measured")].date)) if len(r4) else [])
               for t in ("regular", "wednesday", "early_release")},
        "E5": C.capture_bound(capture, list(days.date)),
    }
    # baseline coverage at the arm's school stops, as context on the card (pre-outcome note 3; acceptance is not re-opened)
    if anchor is not None:
        cov = {}
        for st in sorted({arm["stop_am"], arm["stop_pm"]}):
            x = sum(anchor.get(d, {}).get(st, (0, 0))[0] for d in days.date); c = sum(anchor.get(d, {}).get(st, (0, 0))[1] for d in days.date)
            cov[st] = {"crossings": int(x), "captured": int(c), "coverage": c / x if x else None,
                       "days_without_record": [d for d in days.date if st not in anchor.get(d, {})]}
        out["anchor_coverage_context"] = cov

    # sensitivities (section 5.2)
    sens = {}
    _, o2 = C.e1_outcomes(arm, days, sched_r, trips, ev, pres, polls, arrival="first_sa")
    e_fs = C.e1_estimates(o2, slots, np.random.default_rng(SEED))
    sens["arrival_first_stopped_at"] = {"E1": [{"slot": e["slot"], "p_hat": e["p_hat"], "wilson95": e["wilson95"]} for e in e_fs],
                                        "E2": C.e2(e_fs), "M1": C.m1(arm, days, sched_r, ev, o2, trip, arrival="first_sa", rng=np.random.default_rng(SEED)) if trip else None,
                                        "note": "E3-E5 use departures and presence only; unchanged by the arrival rule"}
    for w in arm["walk_sens"]:
        _, ow = C.e1_outcomes(arm, days, sched_r, trips, ev, pres, polls, walk=w)
        ew = C.e1_estimates(ow, slots, np.random.default_rng(SEED))
        e3w = C.e3(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), walk=w)
        e4w = C.e4(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), walk=w)
        sens[f"walk_{w:g}"] = {"E1": [{"slot": e["slot"], "p_hat": e["p_hat"], "wilson95": e["wilson95"]} for e in ew], "E2": C.e2(ew),
                               "M1": C.m1(arm, days, sched_r, ev, ow, trip, walk=w, rng=np.random.default_rng(SEED)) if trip else None,
                               "E3": {k: v for k, v in e3w.items() if k != "rows"}, "E4": {k: v for k, v in e4w.items() if k != "rows"}}
    for p in arm["ready_sens"]:
        e3p = C.e3(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), plus=p)
        e4p = C.e4(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), plus=p)
        sens[f"ready_plus_{p:g}"] = {"E3": {k: v for k, v in e3p.items() if k != "rows"}, "E4": {k: v for k, v in e4p.items() if k != "rows"}}
    e3d = C.e3(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), dep_shift_s=dep_bias_s)
    e4d = C.e4(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), dep_shift_s=dep_bias_s)
    sens["departure_bias_shift"] = {"bias_s": dep_bias_s, "E3": {k: v for k, v in e3d.items() if k != "rows"},
                                    "E4": {k: v for k, v in e4d.items() if k != "rows"}}
    out["sensitivities"] = sens

    # monitoring set-up (section 5.8; pre-outcome note 4)
    mt = next((e for e in est if e["slot"] == trip), None)
    out["CUSUM"] = C.cusum_h(mt["p_hat"]) if mt and mt["p_hat"] is not None else {"defined": False, "why": "no monitored trip"}
    out["IMR"] = C.imr_limits(arm, days, sched_r, events, polls)

    ledgers = {"E1_outcomes": outc, "E3_rows": e3["rows"], "E4_rows": e4["rows"]}
    return out, ledgers


def timestamp_ok(path):
    """OSF_TIMESTAMP.txt must name all three registered texts and give an ISO date-time (review 2026-12-14)."""
    if not os.path.exists(path):
        return False
    t = open(path, encoding="utf-8").read()
    return ("B4" in t and "R1" in t and re.search(r"pre-outcome note", t, re.I) is not None
            and re.search(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", t) is not None)


def git(*args):
    return subprocess.run(["git", "-C", os.path.dirname(HERE), *args], capture_output=True, text=True).stdout.strip()


def guard(a):
    if bool(getattr(a, "synthetic", False)) == bool(getattr(a, "scored_run", False)):
        sys.exit("bell_run: choose exactly one of --synthetic or --scored-run. No data read.")
    if a.scored_run:
        if not timestamp_ok(TS_PATH):
            sys.exit("bell_run: OSF_TIMESTAMP.txt missing or incomplete (it must name B4, R1 and the pre-outcome note with an "
                     "ISO time). The scored run waits for the OSF registration of all three. No data read.")
        if not a.code_tag:
            sys.exit("bell_run: --code-tag is required for the scored run. No data read.")
        dirty = git("status", "--porcelain"); head = git("describe", "--tags", "--exact-match")
        if dirty or head != a.code_tag:
            sys.exit(f"bell_run: working tree must be clean and at tag {a.code_tag} (HEAD tag: {head or 'none'}). No data read.")
        if not git("ls-remote", "--tags", "origin", f"refs/tags/{a.code_tag}"):
            sys.exit(f"bell_run: tag {a.code_tag} is not on the remote; push it before the run. No data read.")


def jdefault(o):
    if isinstance(o, (np.integer,)): return int(o)
    if isinstance(o, (np.floating,)): return float(o)
    if isinstance(o, (np.bool_,)): return bool(o)
    if isinstance(o, pd.DataFrame): return o.to_dict("records")
    return str(o)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", action="store_true"); ap.add_argument("--scored-run", action="store_true")
    ap.add_argument("--code-tag"); ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--project", default=os.environ.get("BELL_PROJECT_DIR"))   # folder holding the school calendars
    a = ap.parse_args()
    guard(a)
    os.makedirs(a.out, exist_ok=True)
    if a.synthetic:
        sys.path.insert(0, os.path.join(HERE, "tests"))
        import synthetic
        data = synthetic.build()
        for key in ("A", "B"):
            res, led = run_arm(key, data["days"][key], data["sched"], data["trips"], data["events"], data["seen"], data["polls"],
                               data["capture"], DEP_BIAS_S, data.get("anchor"))
            json.dump(res, open(os.path.join(a.out, f"SYNTHETIC_check_{key}.json"), "w", encoding="utf-8"), indent=1, default=jdefault)
        print("synthetic run written to", a.out)
        return
    raise SystemExit("scored-run data assembly lives in bell_scored.py (written and reviewed before the run).")


if __name__ == "__main__":
    main()
