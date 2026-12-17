"""test_scored_rehearsal.py -- the whole run-2 assembly (bell_scored.main) from start to finish on an INVENTED world.

Invented: timetable, buses, calendars, agency record, weather. No real raw, event, timetable, calendar or agency file is read, and
the stop positions are not the real ones. The guard is replaced inside this test only. S5 uses the real PyMC
fit with few draws, so its own check usually fails here; that is expected and is part of what is tested.

Run:  python -P analysis/tests/test_scored_rehearsal.py   (needs PyMC and ArviZ)
"""
import contextlib, datetime as dt, hashlib, io, json, math, os, sys, tempfile, time, zipfile
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

AN = os.path.dirname(os.path.dirname(os.path.abspath(__file__))); sys.path.insert(0, AN)
import bell_s5 as S5
import bell_scored as BS
import bell_io as IO

ET = ZoneInfo("America/New_York"); FAIL = []
def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""), flush=True)
    if not cond: FAIL.append(name)

rng = np.random.default_rng(7); T = tempfile.mkdtemp(prefix="bell_rehearsal_")
P = {k: os.path.join(T, k) for k in ("project", "raw", "lamp", "nightly", "nightly_m", "out")}
for p in P.values(): os.makedirs(p)
DAYS = [d for d in (dt.date(2026, 10, 26) + dt.timedelta(days=i) for i in range(46)) if d.weekday() < 5]      # 10-26 to 12-10
WEEKEND = [dt.date(2026, 11, d) for d in (7, 8, 14, 15)]                     # four weekend days with service and an agency record: instrument checks only
hm = lambda m: f"{int(m) // 60:02d}:{int(m) % 60:02d}:00"

# ------------------------------------------------------------------ timetable: two routes, two directions, straight lines
# Buses run from 05:30, before Route 52's morning window opens at 06:15: with gaps timed by position reports, a quiet start would drop every morning.
LINES = {("1", "0"): (-71.10, 1, ["A1", "A2", "102", "A4"]), ("1", "1"): (-71.1005, -1, ["P1", "72", "P3", "P4"]),
         ("52", "0"): (-71.20, 1, ["B1", "B2", "85371", "B4"]), ("52", "1"): (-71.2005, -1, ["C1", "84921", "C3", "C4"])}
FRAC = [0.05, 0.35, 0.65, 0.95]; RUN = 20.0                       # share of the line, minutes end to end
LAT0, DLAT = 42.30, 0.05
where = lambda sgn, f: LAT0 + DLAT * (f if sgn > 0 else 1 - f)
at102 = lambda t: t - RUN * 0.65                                   # departure from the line's start so that stop 3 is reached at t
starts = {("1", "0"): [at102(x) for x in (424, 432, 440, 448, 456, 464, 472)] + list(range(500, 1110, 30)),
          ("1", "1"): [x - RUN * 0.35 for x in list(range(340, 780, 30)) + [790, 805, 820] + list(range(925, 990, 10)) + list(range(1000, 1110, 30))],
          ("52", "0"): [at102(x) for x in (400, 442, 482)] + list(range(540, 1080, 60)),
          ("52", "1"): [x - RUN * 0.35 for x in (420, 480, 540, 600, 660, 698, 740, 825, 865, 905, 960, 1020)]}
trips = {f"r{r}d{d}n{i:02d}": (r, d, s) for (r, d), v in starts.items() for i, s in enumerate(sorted(v))}
sched = {t: [s + RUN * f for f in FRAC] for t, (r, d, s) in trips.items()}
tab = lambda rows, cols: pd.DataFrame(rows, columns=cols).to_csv(index=False)
A = os.path.join(P["project"], "gtfs_archive_downloads", "20261020"); os.makedirs(A); Z = os.path.join(A, "20261020.zip")
with zipfile.ZipFile(Z, "w") as z:
    z.writestr("calendar.txt", tab([["W", 1, 1, 1, 1, 1, 1, 1, "20261020", "20270101"]], ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "start_date", "end_date"]))
    z.writestr("calendar_dates.txt", "service_id,date,exception_type\n")
    z.writestr("trips.txt", tab([[r, "W", t, d, f"S{r}{d}"] for t, (r, d, s) in trips.items()], ["route_id", "service_id", "trip_id", "direction_id", "shape_id"]))
    z.writestr("stop_times.txt", tab([[t, hm(m), hm(m), LINES[trips[t][:2]][2][i], i + 1, "" if LINES[trips[t][:2]][2][i] in ("85371", "84921") else f"c{i}"]
                                      for t, ms in sched.items() for i, m in enumerate(ms)], ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence", "checkpoint_id"]))
    z.writestr("stops.txt", tab([[s, where(g, f), lon] for lon, g, ss in LINES.values() for s, f in zip(ss, FRAC)], ["stop_id", "stop_lat", "stop_lon"]))
    z.writestr("shapes.txt", tab([[f"S{r}{d}", where(g, f), lon, k] for (r, d), (lon, g, ss) in LINES.items() for k, f in enumerate((0.0, 1.0))], ["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"]))
sched = {t: [float(int(m)) for m in ms] for t, ms in sched.items()}                                        # as written: whole minutes
open(os.path.join(T, "index.txt"), "w").write('feed_start_date,feed_end_date,feed_version,archive_url\n20261020,20270101,"Fall, 2026-10-20T00:00:00+00:00, version D",https://example.org/20261020.zip\n')
open(os.path.join(T, "manifest.csv"), "w").write("name,md5\n20261020," + IO.md5(Z) + "\n")
for k, (bell, reg, wed) in {"PHA_HS": ("08:00", "15:19", "13:00"), "NPS_OakHill_MS": ("07:50", "14:20", "13:35")}.items():
    tail = [["2027-03-26", "Fri", 1, 99, bell, "TBD", "early release, time not published"]]
    pd.DataFrame([[d.isoformat(), d.strftime("%a"), int(d.isoformat() not in ("2026-11-11", "2026-11-26", "2026-11-27")), i, bell, wed if d.weekday() == 2 else reg, ""] for i, d in enumerate(DAYS)] + tail,
                 columns=["date", "weekday", "school_day", "day_number", "first_bell", "dismissal", "note"]).to_csv(os.path.join(P["project"], f"school_calendar_{k}_2026-27.csv"), index=False)

# ------------------------------------------------------------------ buses
COLS = ["poll_utc", "service_date", "vehicle_id", "route_id", "trip_id", "stop_id", "current_stop_sequence", "current_status", "latitude", "longitude", "bearing", "speed", "direction_id", "updated_at"]
am7 = sorted(t for t in trips if t.startswith("r1d0"))[:7]; LAST_AM = am7[-1]; PM = next(t for t in trips if t.startswith("r1d1") and sched[t][1] == 925)
b722 = sorted(t for t in trips if t.startswith("r52d0"))[1]
ABSENT = {("2026-11-03", am7[2]), ("2026-11-10", PM), ("2026-11-17", b722)}
SHORT = ("2026-11-05", LAST_AM)            # reports from short of stop 102 until after the deadline, then goes quiet
WRONG = "2026-11-06"                       # the stored daily check file of this day says 90% missed (a wrong timetable): it must not reach the bound
FALSE = ("2026-11-19", PM)                 # "stopped" at stop 72 while passing on the way to its first stop
GAP = "2026-11-12"                         # collector off 07:10-07:25: the morning window is excluded on both routes
truth = []
for d in sorted(DAYS + WEEKEND):
    iso = d.isoformat(); mid = dt.datetime.combine(d, dt.time(12), tzinfo=ET).timestamp() - 43200; rows = []
    stamp = lambda m: dt.datetime.fromtimestamp(mid + 60 * m, tz=ET).isoformat(timespec="seconds")
    poll = lambda m: dt.datetime.fromtimestamp(mid + 60 * m + 3, tz=dt.timezone.utc).isoformat()
    add = lambda m, t, i, st, la: rows.append([poll(m), iso, "v" + t, trips[t][0], t, LINES[trips[t][:2]][2][i], str(i + 1), st, f"{la:.6f}", f"{LINES[trips[t][:2]][0]:.6f}", "0", "8", trips[t][1], stamp(m)])
    rows += [[poll(m), iso, "", "", "", "", "", "", "", "", "", "", "", stamp(m)] for m in np.arange(300, 1260, 1.0)]
    day_effect = rng.normal(1.0, 1.0)
    for t, (r, dr, s) in trips.items():
        if (iso, t) in ABSENT: continue
        lon, g, ss = LINES[(r, dr)]; late = max(-2.0, day_effect + rng.normal(0, 1.2)) if t != PM else 3.0
        arr = [m + late for m in sched[t]]; dep = [a + (0.75 if i else 0.5) for i, a in enumerate(arr)]
        arr[0] -= 3.0                                                # waits at its first stop
        for i in range(4):
            truth.append((iso, t, ss[i], i, arr[i], dep[i]))
        grid = np.arange(arr[0] + rng.uniform(0, 0.4), arr[3] + 1.2, 0.4)
        for m in grid:
            i = next((k for k in range(4) if arr[k] <= m < dep[k]), None)
            if i is not None:
                add(m, t, i, "STOPPED_AT", where(g, FRAC[i])); continue
            if m >= dep[3]: add(m, t, 3, "STOPPED_AT", where(g, FRAC[3])); continue
            k = next(k for k in range(1, 4) if m < arr[k]); f = FRAC[k - 1] + (FRAC[k] - FRAC[k - 1]) * (m - dep[k - 1]) / (arr[k] - dep[k - 1])
            if (iso, t) == SHORT and f > 0.6: add(m, t, 2, "IN_TRANSIT_TO", where(g, 0.6)); continue
            add(m, t, k, "IN_TRANSIT_TO", where(g, f))
        if (iso, t) == SHORT:
            rows[:] = [x for x in rows if not (x[4] == t and float(x[8]) > where(g, 0.6) + 1e-9)]
            rows[:] = [x for x in rows if not (x[4] == t and x[7] == "STOPPED_AT" and x[6] in ("3", "4"))]
            for m in np.arange(grid[-1] + 0.4, 490, 0.4): add(m, t, 2, "IN_TRANSIT_TO", where(g, 0.6))
        if (iso, t) == FALSE:
            for m, f in ((arr[0] - 3.2, 0.5), (arr[0] - 2.8, 0.36), (arr[0] - 2.4, 0.2)): add(m, t, 1, "STOPPED_AT" if f == 0.36 else "IN_TRANSIT_TO", where(g, f))
    R = pd.DataFrame(rows, columns=COLS).sort_values("updated_at")
    if iso == GAP: R = R[~R.updated_at.str[11:16].between("07:10", "07:24")]
    R.to_csv(os.path.join(P["raw"], f"gps_{iso}.csv"), index=False)
TR = pd.DataFrame(truth, columns=["date", "trip", "stop", "i", "arr", "dep"])
# the agency record: our truth plus 6 seconds of noise; times written as LAMP writes them (local; the plan one offset earlier)
for d, g in TR.groupby("date"):
    day = pd.Timestamp(d); off = dt.datetime.combine(day.date(), dt.time(12), tzinfo=ET).utcoffset(); n = len(g); ok = ~g.stop.isin(["85371", "84921"]).values
    ts = lambda m: day + pd.to_timedelta(m, unit="m"); a = ts(g.arr.values + rng.normal(0, 0.1, n)); e = ts(g.dep.values + rng.normal(0, 0.1, n))
    pd.DataFrame({"service_date": day, "trip_id": g.trip.values, "stop_id": g.stop.values, "route_id": [trips[t][0] for t in g.trip], "checkpoint_id": np.where(ok, "c", None),
                  "plan_stop_departure_dt": ts(np.array([sched[t][i] for t, i in zip(g.trip, g.i)])) + off, "tm_actual_arrival_dt": pd.Series(a).where(ok), "tm_actual_departure_dt": pd.Series(e).where(ok),
                  "gtfs_arrival_dt": a, "vehicle_label": "x", "stop_sequence": (g.i + 1).astype(str).values}).to_parquet(os.path.join(P["lamp"], f"lamp_bus_events_{d}.parquet"))
IC = os.path.join(P["project"], "trackB_pilot_metrics"); os.makedirs(IC)
feed = IO.rse.Feed(Z)
for d in DAYS:
    iso = d.isoformat(); n = IO.rse.run_day(os.path.join(P["raw"], f"gps_{iso}.csv"), [feed], P["nightly"], P["nightly_m"])
    json.dump({"C3": {"n": 500, "miss_rate": 0.9 if iso == WRONG else 0.004}, "C1_anchor": {s: {"crossings": 40, "captured": 40} for s in ("102", "72", "85371", "84921")}}, open(os.path.join(IC, f"instrument_check_{iso}.json"), "w"))
NO = os.path.join(T, "noaa.csv"); pd.DataFrame([["USW00014739", d.isoformat(), 3.0 if d.day == 6 else 0.0, 0.0] for d in DAYS[:-4]], columns=["STATION", "DATE", "PRCP", "SNOW"]).to_csv(NO, index=False)
print("invented world ready:", len(trips), "trips a day,", len(DAYS), "days", flush=True)

# ------------------------------------------------------------------ the run itself: the real main(), guard and readings replaced
BS.R.guard = lambda a: None; BS.ARCHIVE_MANIFEST = os.path.join(T, "manifest.csv")      # the two readings are the real ones, from bell_config
S5.s5.__defaults__ = (lambda df, scale=5.0: S5.fit(df, scale=scale, draws=200),)
sys.argv = ["bell_scored.py", "--scored-run", "--code-tag", "rehearsal", "--archive-index", os.path.join(T, "index.txt"), "--project", P["project"], "--raw-dir", P["raw"], "--out", P["out"], "--noaa", NO, "--lamp", P["lamp"]]
t0 = time.time(); buf = io.StringIO()
with contextlib.redirect_stdout(buf): BS.main()
print(f"assembly ran in {time.time() - t0:.0f}s", flush=True)
J = {k: json.load(open(os.path.join(P["out"], f"BELL02_run2_{k}.json"), encoding="utf-8")) for k in "AB"}

# ------------------------------------------------------------------ every output named in RULES.md is there
for k, j in J.items():
    need = ["E1", "E2", "E3", "E3_context", "E4", "E5", "M1", "S_gap", "capture_bound", "sensitivities", "CUSUM", "IMR", "mirror", "amended_rules", "other_readings", "monthly_instrument_rechecks", "run"]
    sec = ["S2", "S3", "S4", "S5", "E4_buffer_boot95", "E3_context_interval", "E3_certainty", "weekday_mix", "school_stop_quality", "weather"]
    gone = [x for x in need if x not in j] + [x for x in sec if x not in j["secondary"]] + ["amended:" + x for x in sec if x not in j["amended_rules"]["secondary"]]
    check(f"Arm {k}: every output in RULES.md is written", not gone, str(gone))
    check(f"Arm {k}: E1-E5, S2, S3, S4 and S5 hold results", bool(j["E1"]) and j["E3"] and j["E4"] and j["secondary"]["S3"] and j["secondary"]["S4"].get("converged") is not None and j["secondary"]["S5"]["fitted"], f"S5 check {j['secondary']['S5'].get('main_half_normal_5', {}).get('check', {}).get('passes')}")
    check(f"Arm {k}: mirror is labelled exploratory; amended result says it came after run 1's results", j["mirror"]["label"] == "exploratory" and "after" in j["amended_rules"]["label"])
    check(f"Arm {k}: the readings used are written in the result, with the other reading of each", j["run"]["readings"] == {"SHORT_AT_DEADLINE": "miss", "GAP_BASIS": "positions"} and set(j["other_readings"]) == {"SHORT_AT_DEADLINE=missing", "GAP_BASIS=polls"})
    have = [("mirror", j["mirror"]), ("amended", j["amended_rules"])] + list(j["other_readings"].items())
    check(f"Arm {k}: the capture bound is beside the main, mirror, amended and other-reading results", "E3" in j["capture_bound"] and all("E3" in x["capture_bound"] for _, x in have))
    check(f"Arm {k}: the mirror has its buffer interval and its early-share interval", "regular" in j["mirror"]["E4_buffer_boot95"] and "as_registered" in j["mirror"]["E3_context_interval"])
    b = j["capture_bound"]["E5"]; check(f"Arm {k}: the bound comes from this run's own events, not the stored daily files", b["bound_pts"] is not None and b["bound_pts"] < 3 and j["run"]["capture_by_day"][WRONG]["daily_file"][1] == 450, f"{b['bound_pts']:.2f} points; stored file for {WRONG}: {j['run']['capture_by_day'][WRONG]}")
    s4 = j["secondary"]["S4"]; check(f"Arm {k}: S4 shows day-resampled intervals beside each pair", all("day_resampled" in q for q in s4["pairs"]) and "S4" in j["secondary"]["S2_S3_S4_without_first_and_last_stops"])
    w = j["secondary"]["weather"]; check(f"Arm {k}: days NOAA has not published are listed, not called dry", len(w["days_without_record"]) == (3 if k == "A" else 4) and w["precip_days"] >= 1, str(w["days_without_record"]))
A_, B_ = J["A"], J["B"]; led = pd.read_csv(os.path.join(P["out"], "BELL02_run2_A_E1_outcomes.csv"), dtype=str)
row = lambda d, t: led[(led.date == d) & (led.trip_id == t)].iloc[0]
check("the absent morning bus is a miss", row("2026-11-03", am7[2]).outcome == "0" and "absent" in row("2026-11-03", am7[2]).why)
check("the bus still short of the stop at the deadline is a miss under the reading chosen here, missing under the other reading", row(*SHORT).outcome == "0" and "short" in row(*SHORT).why, row(*SHORT).why)
p = {x["slot"]: x for x in A_["E1"]}; q = {x["slot"]: x for x in A_["other_readings"]["SHORT_AT_DEADLINE=missing"]["E1"]}; s7 = row(*SHORT).slot
check("...and only that trip's figure moves between the two readings", [s for s in p if p[s]["p_hat"] != q[s]["p_hat"]] in ([s7], []) and p[s7]["n"] == q[s7]["n"] + 1, f"{p[s7]['n']} vs {q[s7]['n']}")
led_b = pd.read_csv(os.path.join(P["out"], "BELL02_run2_B_E1_outcomes.csv"), dtype=str)
for k, l in (("A", led), ("B", led_b)):
    check(f"Arm {k}: the 15-minute collector gap excludes that morning, and no other", set(l[l.outcome == "window_excluded"].date) == {GAP} and all(l[l.date == GAP].outcome == "window_excluded"))
arr72 = {}
for tag in ("events", "events_amended"):
    e = pd.read_csv(os.path.join(P["out"], tag, f"stop_events_{FALSE[0]}.csv"), dtype=str); e = e[(e.trip_id == PM) & (e.stop_id == "72")].iloc[0]
    arr72[tag] = (dt.datetime.fromisoformat(e.event_arrival).timestamp() - dt.datetime.combine(dt.date.fromisoformat(FALSE[0]), dt.time(12), tzinfo=ET).timestamp() + 43200) / 60
real = float(TR[(TR.date == FALSE[0]) & (TR.trip == PM) & (TR.stop == "72")].arr.iloc[0]); m = json.load(open(os.path.join(P["out"], "events_amended_metrics", f"{FALSE[0]}.json")))
check("the false 'stopped' record stands under the registered rules (more than 5 min before the real stop)", real - arr72["events"] > 5, f"{real - arr72['events']:.1f} min")
check("the amended rules list it and find the real stop, within one report", [x["trip_id"] for x in m["restarted_at_trip_start"]] == [PM] and abs(arr72["events_amended"] - real) < 0.9, f"{arr72['events_amended'] - real:+.2f} min")
n_ab = sum(1 for d, t in ABSENT if trips[t][0] == "1"); check("E5 counts exactly the trips that never ran", A_["E5"]["absent"] == n_ab and B_["E5"]["absent"] == 1, f"{A_['E5']['absent']}, {B_['E5']['absent']}")
nov = A_["monthly_instrument_rechecks"]["2026-11"]; check("monthly re-check: November pooled against the agency record", nov["days_checked"] == 21 + len(WEEKEND) and all(x.isoformat() in A_["run"]["versions_of_other_days"] for x in WEEKEND) and not set(led.date) & {x.isoformat() for x in WEEKEND} and abs(nov["arrival"]["bias_min"]) < 0.6 and nov["arrival"]["n"] > 1000, f"{nov['arrival']}, {nov['departure']}")
check("no file holds a bare NaN", not any("NaN" in open(os.path.join(P["out"], f"BELL02_run2_{k}.json"), encoding="utf-8").read() for k in "AB"))
try: BS.main(); again = False
except SystemExit as e: again = "not empty" in str(e)
check("a second run into the same folder is refused", again)
print("folder kept for reading:", T); print(f"\n{len(FAIL)} failed" if FAIL else "\nall checks passed"); sys.exit(1 if FAIL else 0)
