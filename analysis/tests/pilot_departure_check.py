"""pilot_departure_check.py -- does the amended departure rule (midpoint) agree with the agency record? PILOT DAYS ONLY.

Pass limit, stated in amendment R2 and written before this was run: on 2026-10-08 to 2026-10-19, at the crossings section 3.3 scores
for arrival (agency checkpoints, each trip's first and last stop left out), departure bias within +/-0.5 min AND SD under 0.5 min,
on matches within 5 minutes. A "match" is section 3.3's: our ARRIVAL within 5 min of the agency's. That reading decides. The other
reading (DEPARTURE within 5 min) is printed beside it. Instrument metrics only: no delay, on-time, wait or probability figures.

Run (set BELL_PROJECT_DIR, BELL_RAW_DIR, BELL_EVENTS_DIR, BELL_LAMP_DIR):  python -P analysis/tests/pilot_departure_check.py <folder for output> [--only YYYY-MM-DD]
"""
import contextlib, glob, io, json, os, sys
import numpy as np
import pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(HERE)); sys.path.insert(0, ROOT)
import pilot_instrument_check as P
import reconstruct_stop_events as R

OUT = sys.argv[1]; DAYS = [f"2026-10-{d:02d}" for d in range(8, 20)]
if "--only" in sys.argv: DAYS = [sys.argv[sys.argv.index("--only") + 1]]
assert all("2026-10-08" <= d <= "2026-10-19" for d in DAYS), "pilot days only"
if "--only" not in sys.argv and os.path.isdir(OUT) and os.listdir(OUT): sys.exit("give an empty folder: every day is read again with the current code")
PROJ = os.environ["BELL_PROJECT_DIR"]; RAW, OLD = os.environ["BELL_RAW_DIR"], os.environ["BELL_EVENTS_DIR"]
for d in DAYS:
    todo = [(lab, am) for lab, am in (("registered", False), ("amended", True)) if not os.path.exists(os.path.join(OUT, lab, f"stop_events_{d}.csv"))]
    if not todo: continue
    ver = json.load(open(os.path.join(PROJ, "trackB_pilot_metrics", f"{d}.json"), encoding="utf-8"))["gtfs"]      # the version each day used
    if "feeds" not in globals() or feeds[0].path != os.path.join(PROJ, ver): feeds = [R.Feed(os.path.join(PROJ, ver))]
    for lab, am in todo:
        with contextlib.redirect_stdout(io.StringIO()):
            R.run_day(os.path.join(RAW, f"gps_{d}.csv"), feeds, os.path.join(OUT, lab), os.path.join(OUT, lab, "metrics"), amended=am)
    print(d, ver, "read again", flush=True)
feeds = None; lamp = P.load_lamp(os.environ["BELL_LAMP_DIR"], DAYS); key = ["service_date", "trip_id", "stop_id"]
lamp["seq"] = pd.to_numeric(lamp.stop_sequence, errors="coerce"); e = lamp.groupby(["service_date", "trip_id"]).seq.agg(["min", "max"])
L = lamp[lamp.tm_actual_arrival_dt.notna() & lamp.checkpoint_id.notna()].join(e, on=["service_date", "trip_id"])
L = L[(L.seq != L["min"]) & (L.seq != L["max"])]; L["ta"] = P.lamp_epoch(L.tm_actual_arrival_dt)
span = {d: (lambda t: (t.min() + 120, t.max() - 120))(P.to_epoch(pd.read_csv(os.path.join(RAW, f"gps_{d}.csv"), usecols=["updated_at"], dtype=str).updated_at)) for d in DAYS}
L = L[[span[d][0] <= t <= span[d][1] for d, t in zip(L.service_date, L.ta)]]
stat = lambda x: {"n": int(len(x)), "bias_min": round(float(x.mean()), 3), "sd_min": round(float(x.std(ddof=1)), 3), "median_min": round(float(x.median()), 3), "within_1_min": round(float((x.abs() <= 1).mean()), 4)} if len(x) > 1 else {"n": int(len(x))}
import hashlib; res = {"days": DAYS, "reconstruct_stop_events_md5": hashlib.md5(open(R.__file__, "rb").read()).hexdigest()}
for lab, folder in (("production files (before the fix)", OLD), ("registered rule, fixed", os.path.join(OUT, "registered")), ("amended rule", os.path.join(OUT, "amended"))):
    ev = pd.concat([pd.read_csv(os.path.join(folder, f"stop_events_{d}.csv"), dtype=str) for d in DAYS])
    ev = ev[ev.method.isin(["stopped_at", "interpolated"])]
    M = L.merge(ev[key + ["event_arrival", "event_departure", "method", "departure_method"]], on=key); M = M[M.tm_actual_departure_dt.notna() & M.event_departure.notna()]
    M["da"] = (P.to_epoch(M.event_arrival) - M.ta) / 60; M["dd"] = (P.to_epoch(M.event_departure) - P.lamp_epoch(M.tm_actual_departure_dt)) / 60
    M = M[M.dd.notna()]; A = M[M.da.abs() <= 5]; r = {"decides": stat(A.dd), "other reading (departure within 5 min)": stat(M[M.dd.abs() <= 5].dd),
        "departures more than 5 min off, kept in 'decides'": int((A.dd.abs() > 5).sum()), "by_departure_method": {k: stat(g.dd) for k, g in A.groupby("departure_method")},
        "stop 72": stat(A[A.stop_id == "72"].dd)}
    res[lab] = r
    if lab == "amended rule":
        ok = lambda s: abs(s["bias_min"]) <= 0.5 and s["sd_min"] < 0.5
        res["VERDICT"] = "PASS" if ok(r["decides"]) else "FAIL"; res["verdict on the other reading"] = "PASS" if ok(r["other reading (departure within 5 min)"]) else "FAIL"
        w = A[A.dd.abs() > 2][key + ["method", "departure_method", "event_arrival", "event_departure", "tm_actual_arrival_dt", "tm_actual_departure_dt", "dd"]]
        w.to_csv(os.path.join(OUT, "amended_more_than_2min_off.csv"), index=False)
json.dump(res, open(os.path.join(OUT, "result.json"), "w"), indent=1); print(json.dumps(res, indent=1))
