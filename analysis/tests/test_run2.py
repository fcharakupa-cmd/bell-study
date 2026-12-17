"""test_run2.py -- everything added or fixed for run 2, against hand-made inputs with known answers (no real outcome data).

Run:  python -P analysis/tests/test_run2.py        (BELL_PROJECT_DIR = the folder with the two school calendars)
"""
import csv, datetime as dt, math, os, sys, tempfile, types
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__)); AN = os.path.dirname(HERE)
sys.path.insert(0, AN); sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(AN))
import bell_config as CFG
import bell_core as C
import bell_io as IO
import bell_monthly as MO
import bell_run as R
import bell_s5 as S5
import bell_secondary as X
import reconstruct_stop_events as rse

FAIL = []
def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))
    if not cond: FAIL.append(name)
near = lambda a, b, tol=1e-9: a is not None and b is not None and abs(a - b) <= tol


# ================================================================================ stop events: one straight route, three stops
D = "2026-12-04"; T0 = dt.datetime.fromisoformat(f"{D}T07:20:00-05:00")
LAT = {"S1": 42.302, "72": 42.310, "S3": 42.318}; M_PER = 110540.0
def feed(order=("S1", "72", "S3")):
    ft = rse.Feed.__new__(rse.Feed); ft.path = "hand-made"; ft._geom = {}; ft.lo, ft.hi = "20261101", "20261231"
    ft.trips = pd.DataFrame({"route_id": ["1"], "service_id": ["W"], "direction_id": ["0"], "shape_id": ["S"]}, index=pd.Index(["T"], name="trip_id"))
    ft.st = pd.DataFrame({"trip_id": "T", "arrival_time": ["07:25:00", "07:30:00", "07:35:00"], "departure_time": ["07:25:00", "07:30:00", "07:35:00"],
                          "stop_id": list(order), "stop_sequence": ["1", "2", "3"], "checkpoint_id": ["a", "", "b"], "seq": [1, 2, 3]})
    ft.stops = pd.DataFrame({"stop_lat": LAT, "stop_lon": {k: -71.10 for k in LAT}}); ft.shapes = {"S": np.array([[42.300, -71.10], [42.320, -71.10]])}
    ft.active = lambda ymd: {"W"}
    return ft

def run(rows, amended=False):
    """rows: (seconds after 07:20, stop tag, sequence, status, metres north of the stop named in `at`, at)."""
    d = tempfile.mkdtemp(); p = os.path.join(d, f"gps_{D}.csv"); out = []
    for s, tag, sq, st, off, at in rows:
        t = T0 + dt.timedelta(seconds=s)
        out.append({"poll_utc": t.isoformat(), "service_date": D, "vehicle_id": "v", "route_id": "1", "trip_id": "T", "stop_id": tag, "current_stop_sequence": sq,
                    "current_status": st, "latitude": f"{LAT[at] + off / M_PER:.7f}", "longitude": "-71.1000000", "updated_at": t.isoformat()})
    pd.DataFrame(out).to_csv(p, index=False)
    m = rse.run_day(p, [feed()], os.path.join(d, "e"), os.path.join(d, "m"), amended=amended)
    E = pd.read_csv(os.path.join(d, "e", f"stop_events_{D}.csv"), dtype=str).fillna("").set_index("stop_id")
    return E, m
sec = lambda iso: (dt.datetime.fromisoformat(iso) - T0).total_seconds()

I, A = "IN_TRANSIT_TO", "STOPPED_AT"
ordinary = [(0, "S1", 1, A, 0, "S1"), (20, "S1", 1, A, 0, "S1"), (40, "72", 2, I, 200, "S1"), (60, "72", 2, I, -60, "72"), (80, "72", 2, A, 0, "72"),
            (100, "72", 2, A, 0, "72"), (120, "S3", 3, I, 100, "72"), (140, "S3", 3, I, -200, "S3"), (160, "S3", 3, A, 0, "S3")]
E, m = run(ordinary)
check("events: an ordinary trip -> arrival 60 s (last report before 'stopped'), departure 103 s (15 m past the stop)",
      sec(E.event_arrival["72"]) == 60 and sec(E.event_departure["72"]) == 103, f"{E.event_arrival['72']} {E.event_departure['72']}")

# "beyond" means ahead: after the stop, a report tagged to the FIRST stop again, with no position that can be placed on the route
back = [r for r in ordinary if r[0] < 120] + [(115, "S1", 1, I, 0, "72"), (130, "", "", I, 0, "72"), (400, "S3", 3, I, 100, "72"), (420, "S3", 3, A, 0, "S3")]
E, m = run(back)
check("beyond: an earlier stop, or a blank one, is never a departure; the first report ahead is", sec(E.event_departure["72"]) == 400 and E.departure_method["72"] == "coarse", E.event_departure["72"])
skip = [r for r in ordinary if r[0] < 115] + [(400, "S3", 3, A, 0, "S3")]
E, m = run(skip)
check("beyond: a later stop is a departure", sec(E.event_departure["72"]) == 400 and E.departure_method["72"] == "coarse")
E, m = run(ordinary[:6])
check("beyond: no later report -> no departure, not an invented one", E.event_departure["72"] == "" and E.departure_method["72"] == "none")

# a bus passes the school stop tagged to it before the trip starts (seen on 2026-11-06), then runs the trip
ghost = [(0, "72", 2, I, 100, "72"), (20, "72", 2, A, 0, "72"), (40, "72", 2, A, -150, "72"), (60, "S1", 1, I, -400, "72"), (100, "S1", 1, A, 0, "S1")] + \
        [(s + 600, *r) for s, *r in ordinary]
E, m = run(ghost)
check("registered rules: the false record stands (the text says the FIRST 'stopped' report)", sec(E.event_arrival["72"]) == 0)
check("registered run lists nothing as restarted", m["restarted_at_trip_start"] == [] and m["rules"] == "registered")
E, m = run(ghost, amended=True)
check("amended (a): false record discarded, the real stop found", sec(E.event_arrival["72"]) == 660 and E.method["72"] == "stopped_at", E.event_arrival["72"])
r = m["restarted_at_trip_start"]
check("amended (a): the case is listed with old and new times", len(r) == 1 and any(x["stop_id"] == "72" and sec(x["arrival_was"]) == 0 and sec(x["arrival_now"]) == 660 for x in r[0]["discarded"]), str(r)[:200])
check("amended (a): the first stop's own event is kept as first read", sec(E.event_arrival["S1"]) == 60, E.event_arrival["S1"])
check("amended (a): reports are counted once", m["trips_observed"] == 1)
E0, _ = run(ordinary); E1, m1 = run(ordinary, amended=True)
check("amended (a): an ordinary trip is never restarted; arrivals identical", m1["restarted_at_trip_start"] == [] and (E0.event_arrival == E1.event_arrival).all())
only = [(0, "72", 2, I, 100, "72"), (20, "72", 2, A, 0, "72"), (100, "S1", 1, A, 0, "S1"), (120, "S1", 1, A, 0, "S1"), (140, "S1", 1, A, 1, "S1")]
E, m = run(only, amended=True)
check("amended (a): nothing found after the start -> no event at the stop (missing, never absent)", "72" not in E.index or E.method["72"] == "missing")

# the second stop is 30 m after the first: the bus passes it while still reporting its first stop, inside the 150 m circle
keep = LAT["72"]; LAT["72"] = LAT["S1"] + 30 / M_PER
close = [(0, "S1", 1, A, 0, "S1"), (20, "S1", 1, A, 10, "S1"), (40, "S1", 1, A, 83, "S1"), (60, "S3", 3, I, 300, "S1"), (80, "S3", 3, I, -200, "S3"), (100, "S3", 3, A, 0, "S3")]
E0, _ = run(close); E1, m1 = run(close, amended=True); LAT["72"] = keep
check("amended (a): a real event at a stop within 150 m of the first stop is kept", m1["restarted_at_trip_start"] == [] and E1.event_arrival["72"] == E0.event_arrival["72"] != "" and 20 <= sec(E1.event_arrival["72"]) < 40, E1.event_arrival["72"])

# the same close stop on a trip that IS read again because of a false record further on: the close stop keeps its first reading
LAT["72"] = LAT["S1"] + 30 / M_PER
both = [(0, "S3", 3, I, -60, "S3"), (20, "S3", 3, A, 0, "S3"), (40, "S3", 3, I, -300, "S3")] + [(s + 100, *r) for s, *r in close]
both[4] = (120, "72", 2, A, 30, "S1")                                       # "stopped" at the close stop, then tagged to the first stop once more
E0, _ = run(both); E1, m1 = run(both, amended=True); LAT["72"] = keep
check("amended (a): a trip read again keeps the first reading of a stop within 150 m of its first stop", len(m1["restarted_at_trip_start"]) == 1 and sec(E1.event_arrival["S3"]) == 180 and E1.event_arrival["72"] != ""
      and E1.loc["72", ["method", "event_arrival"]].tolist() == E0.loc["72", ["method", "event_arrival"]].tolist(), str((E0.loc["72"].tolist(), E1.loc["72"].tolist())))

# a bus that stands 17 m past the mapped stop: the registered 15 m rule calls it gone on arrival; the amended rule waits for it to leave
stand = [(0, "S1", 1, A, 0, "S1"), (20, "72", 2, I, 200, "S1"), (60, "72", 2, I, -60, "72")] + [(s, "72", 2, A, 17, "72") for s in range(80, 261, 20)] + \
        [(280, "S3", 3, I, 90, "72"), (300, "S3", 3, I, -100, "S3"), (320, "S3", 3, A, 0, "S3")]
E, _ = run(stand); Ea, _ = run(stand, amended=True)
check("registered rules: departure read while the bus still stands there", sec(E.event_departure["72"]) <= 80, E.event_departure["72"])
check("amended (b): departure = midpoint of last at stop (260) and first ahead (280) = 270", sec(Ea.event_departure["72"]) == 270 and Ea.departure_method["72"] == "midpoint"
      and (sec(Ea.departure_low["72"]), sec(Ea.departure_high["72"])) == (260, 280), Ea.event_departure["72"])
wide = [r for r in stand if r[0] <= 260] + [(400, "S3", 3, I, 90, "72"), (420, "S3", 3, A, 0, "S3")]
Ea, _ = run(wide, amended=True)
check("amended (b): more than 90 s apart -> the first report ahead, marked coarse", sec(Ea.event_departure["72"]) == 400 and Ea.departure_method["72"] == "coarse")
E, m = run(ordinary[:4])
short = lambda m: [(x["stop_id"], x["last_short_epoch"] - T0.timestamp(), None if x["first_ahead_epoch"] is None else x["first_ahead_epoch"] - T0.timestamp()) for x in m["short_of_stop"]]
check("short of the stop: listed with the last time it was seen there", short(m) == [("72", 60, None)], str(m["short_of_stop"]))
E, m = run(ordinary[:4] + [(s, "72", 2, I, 3000, "S3") for s in (80, 200, 2000)])
check("short of the stop: later reports off the mapped route don't count (last seen short stays 60 s)", short(m) == [("72", 60, None)], str(short(m)))
E, m = run(ordinary[:4] + [(160, "S3", 3, I, 200, "72"), (180, "S3", 3, I, -100, "S3"), (200, "S3", 3, A, 0, "S3")])
check("short of the stop: seen short, then past it 100 s later -> no event, both times listed", E.method["72"] == "missing" and short(m) == [("72", 60, 160)], str(short(m)))
E, m = run(ordinary[:3] + [(60, "72", 2, I, -30, "72")])
check("short of the stop: a report within 40 m of the stop is not 'short'", short(m) == [("72", 40, None)], str(short(m)))
E, m = run([(0, "S3", 3, I, -60, "S1"), (20, "S1", 1, A, 0, "S1"), (40, "72", 2, I, 200, "S1"), (60, "72", 2, I, -300, "72"), (200, "72", 2, I, -300, "72")])
check("short of the stop: a stray first report tagged to a later stop doesn't hide what follows", short(m) == [("72", 200, None)], str(short(m)))
E, m = run(ordinary[:4] + [(80, "S3", 3, I, -60, "72"), (200, "S3", 3, I, -60, "72")])
check("short of the stop: a report already tagged to a later stop is never 'short'", short(m) == [("72", 60, 80)], str(short(m)))
check("a trip run by one bus is not listed as two", m["trips_with_two_buses"] == [] and m["short_of_stop"][0]["other_bus"] is False)
E, m = run(ordinary)
check("short of the stop: a trip with an event there is not listed", m["short_of_stop"] == [])
E, m = run([(0, "S1", 1, A, 0, "S1"), (20, "S1", 1, A, 1, "S1"), (40, "S1", 1, A, 2, "S1")])
check("a bus seen only at its first stop is listed", m["seen_only_at_first_stop"] == ["T"])
rev = [(0, "S1", 1, A, 0, "S1")] + [(40 + 20 * i, "72", 2, A if i == 4 else I, 400 - 100 * i, "72") for i in range(9)]
E, m = run(rev)
check("a bus moving against its route past a school stop is listed, not changed", len(m["against_route"]) == 1 and m["against_route"][0]["metres"] < -150, str(m["against_route"]))

# ================================================================================ E1: tracked but short of the stop at the deadline
arm = CFG.ARMS["A"]; day = "2026-11-03"
days = pd.DataFrame({"date": [day], "weekday": ["Tue"], "school_day": [1], "dismissal": ["15:19"], "first_bell": ["08:00"]})
sc = pd.DataFrame([{"date": day, "trip_id": "k", "route_id": "1", "direction_id": "0", "stop_id": "102", "stop_seq": 5, "sched_arr": C.clock(day, "07:52"), "sched_dep": C.clock(day, "07:52"), "checkpoint": True, "pos": "mid"}])
tr = pd.DataFrame({"date": [day], "trip_id": ["k"], "route_id": ["1"], "span0": [C.clock(day, "07:30")], "span1": [C.clock(day, "08:10")]})
polls = {day: np.arange(C.clock(day, "04:00"), C.clock(day, "23:00"), 20.0)}
seen = pd.DataFrame({"date": day, "trip_id": "k", "t": np.arange(C.clock(day, "07:30"), C.clock(day, "07:58"), 20.0)}); pres = C.Presence(seen, polls)
out1 = lambda **k: C.e1_outcomes(arm, days, sc, tr, {}, pres, polls, **k)[1].iloc[0]
last = (C.clock(day, "07:57"), None, False)
check("E1 short at the deadline: 'miss' reading -> 0", out1(short={(day, "k"): last}, short_is="miss").outcome == 0)
check("E1 short at the deadline: 'missing' reading -> missing, with its reason", out1(short={(day, "k"): last}, short_is="missing").outcome == "missing" and "short of the stop" in out1(short={(day, "k"): last}).why)
why = lambda lo, hi=None: (lambda r: (r.outcome, r.why))(out1(short={(day, "k"): (C.clock(day, lo), hi and C.clock(day, hi), False)}, short_is="miss"))
check("E1: last seen short before the deadline -> missing under either reading (it may have arrived), with its reason", why("07:53") == ("missing", "last seen more than 40 m short before the deadline; no arrival recorded"), str(why("07:53")))
two_ = out1(short={(day, "k"): (C.clock(day, "08:10"), None, True)}, short_is="miss"); check("E1: short after the deadline, but another bus ran the trip too -> missing, not a miss", two_.outcome == "missing" and "more than one bus" in two_.why)
check("E1: exactly at the deadline counts as still short", why("07:54")[0] == 0)
check("E1: seen short at 07:55 and past it at 07:57 -> a miss, though the exact arrival is unknown", why("07:55", "07:57")[0] == 0)
check("E1: seen past the stop by the deadline without an event -> stays missing, and says so", why("07:50", "07:53") == ("missing", "no event at stop, but seen past it by the deadline"))
check("E1: reports either side of the deadline -> missing", why("07:53", "07:56")[0] == "missing" and "either side" in why("07:53", "07:56")[1])
check("day type: a dismissal time still 'TBD' is unknown, not early release", C.day_type(arm, types.SimpleNamespace(dismissal="TBD", weekday="Fri", date="2027-03-26")) == "unknown")
check("gap basis 'positions': a silent feed is a gap even while requests go on", C.window_gap(IO.position_times(pd.DataFrame({"date": day, "trip_id": "x", "t": np.r_[np.arange(0, 1000, 20.0), np.arange(1701, 3000, 20.0)]}))[day], 500, 2500)[0])

# ================================================================================ S2 and headways
def grid(actual_min, sched_min, period_start="10:00", dates=("2026-11-03", "2026-11-05"), missing=()):
    s, e = [], []
    for d in dates:
        for i, (a, b) in enumerate(zip(actual_min, sched_min)):
            base = C.clock(d, period_start); t = f"t{i}"
            s.append({"date": d, "trip_id": t, "route_id": "1", "direction_id": "0", "stop_id": "M", "stop_seq": 3, "sched_arr": base + b * 60, "sched_dep": base + b * 60, "checkpoint": True, "pos": "mid"})
            if i in missing: continue
            e.append({"date": d, "trip_id": t, "stop_id": "M", "method": "stopped_at", "arr": base + a * 60, "dep": base + a * 60 + 20, "first_sa": base + a * 60})
    return pd.DataFrame(s), pd.DataFrame(e)
dd = pd.DataFrame({"date": ["2026-11-03", "2026-11-05"], "weekday": ["Tue", "Thu"], "school_day": 1, "dismissal": "15:19", "first_bell": "08:00"})
s, e = grid([0, 5, 20, 25, 40], [0, 10, 20, 30, 40]); P = X.passages(arm, dd, s, e); H, left = X.headways(P, lambda d, t: "operated")
op = lambda d, t: "operated"; r = X.s2(arm, P, H, left, X.rng_for("t"), op)["by_period"]["midday"]
check("S2: headways 5, 15, 5, 15 against 10 -> 6.25 actual, 5.0 scheduled, 1.25 excess", near(r["actual_expected_wait_min"], 6.25) and near(r["scheduled_expected_wait_min"], 5.0) and near(r["excess_wait_min"], 1.25), str(r))
check("S2: identical days -> an interval with no width", near(r["day_cluster_boot95"][0], 1.25) and near(r["day_cluster_boot95"][1], 1.25))
check("S2: not computed for Route 52", X.s2(CFG.ARMS["B"], P, H, left, X.rng_for("t"), op)["applies"] is False)
for lab, sch, gone in (("0, 10, 20, 50, 80", [0, 10, 20, 50, 80], 3), ("0, 10, 20, 30, 60, 90", [0, 10, 20, 30, 60, 90], 4), ("0, 10, 20", [0, 10, 20], 2), ("0, 10, 20, 30", [0, 10, 20, 30], 0)):
    s, e = grid(sch, sch, missing=(gone,)); Pm = X.passages(arm, dd, s, e); Hm, lm = X.headways(Pm, op)
    check(f"S2: buses exactly on time at {lab} with one event missing -> no excess wait", near(X.s2(arm, Pm, Hm, lm, X.rng_for("t"), op)["by_period"]["midday"]["excess_wait_min"], 0.0))
s, e = grid([0, 10, 20, 30, 40], [0, 10, 20, 30, 40], missing=(2,)); Pm = X.passages(arm, dd, s, e); Hm, lm = X.headways(Pm, lambda d, t: "absent")
r = X.s2(arm, Pm, Hm, lm, X.rng_for("t"), lambda d, t: "absent")["by_period"]["midday"]
check("S2: a confirmed-absent bus counts as real excess wait (7.5 against 5.0)", near(r["actual_expected_wait_min"], 7.5) and near(r["scheduled_expected_wait_min"], 5.0), str(r))
for sch, ab, un in (([0, 10, 20, 50, 60, 70, 80], 3, 4), ([0, 10, 20, 30, 45], 1, 2), ([0, 30, 40, 50, 60], 1, 2)):      # an absent bus next to one with no event
    st_ = lambda d, t, ab=ab: "absent" if t == f"t{ab}" else "operated"; s, e = grid(sch, sch, missing=(ab, un)); Pm = X.passages(arm, dd, s, e); Hm, lm = X.headways(Pm, st_)
    z = X.s2(arm, Pm, Hm, lm, X.rng_for("t"), st_)["by_period"]["midday"]["excess_wait_min"]; check(f"S2: {sch}, one absent beside one with no event, the rest on time -> no excess wait", near(z, 0.0), str(z))
s, e = grid([0, 10], [0, 10]); s2_ = pd.concat([s, s.assign(stop_id="END", pos="last")]); Pm = X.passages(arm, dd, s2_, pd.concat([e, e.assign(stop_id="END")]))
check("S2-S4 without first and last stops: the end stop is gone, the middle stop stays", set(X.mid_route(Pm).stop_id) == {"M"} and set(Pm.stop_id) == {"M", "END"})
s, e = grid([0, 10, 20, 30, 40], [0, 10, 20, 30, 40], missing=(2,)); P = X.passages(arm, dd, s, e)
H, left = X.headways(P, lambda d, t: "operated"); H2, left2 = X.headways(P, lambda d, t: "absent")
check("headways: a missing event in between -> left out and counted; a confirmed-absent bus -> a real 20-min headway", len(H) == 4 and left == {"midday": 2} and sorted(H2.headway) == [10.0] * 4 + [20.0] * 2 and left2 == {}, f"{len(H)} {left} {sorted(H2.headway)}")
s, e = grid([0, 25, 20, 30], [0, 10, 20, 30]); P = X.passages(arm, dd, s, e); H, _ = X.headways(P, lambda d, t: "operated")
check("headways: an overtaken bus is ordered by when it came", sorted(H[H.date == "2026-11-03"].headway) == [5.0, 5.0, 20.0])

# ================================================================================ S3
s, e = grid([-2, 10, 19, 36, 45], [0, 10, 20, 30, 40]); P = X.passages(arm, dd, s, e)      # deviations -2, 0, -1, 6, 5
r = X.s3(P, X.headways(P, lambda d, t: "operated")[0], {}, X.rng_for("t"))["midday"]
check("S3: early 1, on time 3 (-1 and +5 are on time), late 1 of 5", (r["early"]["n"], r["on_time"]["n"], r["late"]["n"], r["visits"]) == (2, 6, 2, 10), str({k: r[k]["n"] for k in ("early", "on_time", "late")}))
check("S3: median deviation 0; shares sum to 1", near(r["deviation_min"]["p50"]["value"], 0.0) and near(sum(r[k]["share"] for k in ("early", "on_time", "late")), 1.0))
s, e = grid([3], [0]); s["pos"] = "first"; e["dep"] = e.arr + 600; P = X.passages(arm, dd, s, e)
check("S3: at a trip's first stop the departure is used, not the layover arrival", near(P.dev.iloc[0], 13.0))
check("periods: start inclusive, end exclusive, after midnight = evening", [X.period_of(C.clock(day, h)) for h in ("06:29", "06:30", "09:00", "15:00", "18:30", "00:30")] == ["early", "am_peak", "midday", "pm_peak", "evening", "evening"])

# ================================================================================ S4
check("BH: textbook case (q = 0.10)", list(X.bh([0.01, 0.04, 0.03, 0.9])) == [True, True, True, False] and not X.bh([0.2, 0.5]).any())
v = X.pair_verdicts([{"pair": ["a", "b"], "diff": 0.00, "se": 0.01}, {"pair": ["a", "c"], "diff": 0.12, "se": 0.02}, {"pair": ["b", "c"], "diff": 0.04, "se": 0.02}, {"pair": ["b", "d"], "diff": -0.12, "se": 0.02}])
check("S4 calls: similar / materially different (both signs) / not settled", [x["call"] for x in v] == ["similar", "materially different", "not settled", "materially different"], str([x["call"] for x in v]))
check("S4: equivalence p at diff 0, se 1 pt = 1 - Phi(5)", near(v[0]["p_equivalence"], 2.866515719e-7, 1e-12))
check("S4: materiality p < 0.05 exactly when the 95% interval clears the margin", X.pair_verdicts([{"diff": 0.05 + 1.9600 * 0.02, "se": 0.02}])[0]["p_materiality"] < 0.05 < X.pair_verdicts([{"diff": 0.05 + 1.9599 * 0.02, "se": 0.02}])[0]["p_materiality"])
# no random effects in the data and one observation pattern: the fitted probabilities must equal the raw shares
rng = np.random.default_rng(1); y = np.array([70.0, 80.0, 70.0, 80.0]); n = np.full(4, 100.0); XX = np.array([[1, 0], [0, 1], [1, 0], [0, 1]], float)
f = X.glmm_binomial(y, n, XX, [np.array([0, 0, 1, 1]), np.array([0, 1, 1, 0])])
check("S4 model: no day or stop spread -> fixed effects = logits of the raw shares", near(1 / (1 + math.exp(-f["beta"][0])), 0.7, 1e-3) and near(1 / (1 + math.exp(-f["beta"][1])), 0.8, 1e-3) and (f["sd"] < 0.02).all(), f"{f['beta']} sd {f['sd']}")
# recovery: 60 days x 20 stops, known effects; truth must lie inside the 95% interval and the spreads be near their true values
nd, ns = 60, 20; ud, us = rng.normal(0, 0.5, nd), rng.normal(0, 0.8, ns); rows = []
dts = [(dt.date(2026, 9, 7) + dt.timedelta(days=i)) for i in range(120)]; dts = [x for x in dts if x.weekday() < 5][:nd]
bp = {"am_peak": 0.8, "midday": 0.8, "pm_peak": 0.0}
for i, x in enumerate(dts):
    for j in range(ns):
        for p, b in bp.items():
            pr = 1 / (1 + math.exp(-(b + ud[i] + us[j]))); ok = rng.random(12) < pr
            rows += [(x.isoformat(), x.strftime("%a"), f"s{j}", p, True, 0.0 if o else 9.0) for o in ok]
PP = pd.DataFrame(rows, columns=["date", "weekday", "stop_id", "period", "checkpoint", "dev"]); r = X.s4(PP)
eta = ud[:, None] + us[None, :]; tp = {p: float((1 / (1 + np.exp(-(b + eta)))).mean()) for p, b in bp.items()}
g = {tuple(q["pair"]): q for q in r["pairs"]}
check("S4 recovery: day and stop spreads near 0.5 and 0.8", r["converged"] and abs(r["sd_day"] - ud.std(ddof=1)) < 0.12 and abs(r["sd_stop"] - us.std(ddof=1)) < 0.15, f"{r['sd_day']:.2f} {r['sd_stop']:.2f}")
check("S4 recovery: every difference within 3 standard errors of the truth (coverage itself: test_s4_coverage.py)", all(abs(g[k]["diff"] - (tp[k[0]] - tp[k[1]])) < 3 * g[k]["se"] for k in g), str({k: (round(g[k]['diff'], 3), round(tp[k[0]] - tp[k[1]], 3), round(g[k]['se'], 4)) for k in g}))
check("S4 recovery: equal periods similar; the weaker one materially different", g[("am_peak", "midday")]["call"] == "similar" and g[("am_peak", "pm_peak")]["call"] == "materially different")
check("S4: only checkpoint stops enter", X.s4(PP.assign(checkpoint=False))["fitted"] is False)
few = PP[PP.period == "midday"].head(5).assign(period="evening", dev=0.0); r = X.s4(pd.concat([PP, few]))
check("S4: a period with 5 visits, all on time, makes no call; its counts of visits and days are shown", (r["raw_by_period"]["evening"]["visits"], r["raw_by_period"]["evening"]["days"]) == (5, 1) and len(r["pairs"]) == 3 and len(r["pairs_not_fitted"]) == 3 and all(q["call"] == "not settled" for q in r["pairs_not_fitted"]))
keep_min = X.minimize; X.minimize = lambda *a, **k: (lambda o: (setattr(o, "success", False), o)[1])(keep_min(*a, **k)); r = X.s4(PP); X.minimize = keep_min
def lone(un, se=0.05 / 2.17009, n=5): return [x["survives_bh_equivalence"] for x in X.pair_verdicts([{"diff": 0.0, "se": se}] + [{"diff": 0.2, "se": 0.01} for _ in range(n)], unfitted=un)][0]
check("S4: a lone p-value of 0.015 survives among 6 pairs but not among 10; pairs left out of the fit still count", lone(0) and not lone(4) and near(X.pair_verdicts([{"diff": 0.0, "se": 0.05 / 2.17009}])[0]["p_equivalence"], 0.015, 1e-5))
check("S4: a fit that did not converge makes no call", not r["usable"] and not any("day_resampled" in x for x in r["pairs"]) and {q["call"] for q in r["pairs"]} == {"not settled"})
r = X.s4(PP, X.rng_for("t"), B=40); q = r["pairs"][1]["day_resampled"]
check("S4: day-resampled intervals are beside every pair", all("day_resampled" in x for x in r["pairs"]) and q["ci95"][0] < r["pairs"][1]["diff"] < q["ci95"][1], str(q))

# ================================================================================ S5 (post-processing; the PyMC fit is tested once PyMC is installed)
dr = {"trip": np.array([[2.0], [2.0]]), "sd_day": np.array([1.0, 1.0]), "sigma": np.array([1.0, 1.0]), "nu": np.array([1e7, 1e7])}
r = S5.success(dr, ["07:43"], {"07:43": 4.0})["07:43"]
check("S5: median day = Phi(2); bad day = Phi(2 - 1.2816)", near(r["median_day"]["p"], 0.9772498681, 1e-6) and near(r["bad_day_p90"]["p"], 0.7637, 1e-3), str(r))
o = pd.DataFrame([{"slot": "07:52", "date": day, "trip_id": "k", "outcome": 1, "why": "arrived", "arr": C.clock(day, "07:53")}, {"slot": "07:52", "date": "2026-11-05", "trip_id": "k", "outcome": 0, "why": "trip absent (confirmed)", "arr": np.nan}])
sc2 = pd.concat([sc, sc.assign(date="2026-11-05")]); df, ab = S5.delays(arm, dd, sc2, {}, o)
late = pd.concat([o, pd.DataFrame([{"slot": "07:52", "date": "2026-11-06", "trip_id": "k", "outcome": 0, "why": "seen short of the stop at or after the deadline", "arr": np.nan}])])
check("S5: a bus known to be late but with no arrival time is counted beside the model", S5.left_out(late) == {"07:52": {"days": 1, "share": 1 / 3}} and S5.left_out(o)["07:52"]["days"] == 0)
check("S5: delay 1 min, slack 2 min; the absent trip stays out and is shown as a share", len(df) == 1 and near(df.delay[0], 1.0) and near(df.slack[0], 2.0) and ab == {"07:52": 0.5})

# ================================================================================ reporting items
r4 = pd.DataFrame({"type": "regular", "status": "measured", "wait_min": [5.0] * 30}); z = X.e4_buffer_interval(r4, "regular", X.rng_for("b"))
check("E4 buffer interval: equal waits -> [0, 0]; none measured -> none", z == [0.0, 0.0] and X.e4_buffer_interval(r4.assign(status="missing"), "regular", X.rng_for("b")) == [None, None])
r4["wait_min"] = np.arange(30.0); z = X.e4_buffer_interval(r4, "regular", X.rng_for("b"))
check("E4 buffer interval: brackets the estimate (13.05)", z[0] < np.percentile(r4.wait_min, 95) - 14.5 < z[1], str(z))
w = X.weather_flags(dd, pd.DataFrame({"date": ["2026-11-03"], "PRCP": [2.5], "SNOW": [24.9]}))
check("weather: 2.5 mm rain flagged, 24.9 mm snow not; a day without a record is listed", w["precip_days"] == 1 and w["snow_days"] == 0 and w["days_without_record"] == ["2026-11-05"] and X.weather_flags(dd, None)["loaded"] is False)
check("weather: rain known but snow not -> that day is listed", X.weather_flags(dd, pd.DataFrame({"date": ["2026-11-03", "2026-11-05"], "PRCP": [0.0, 0.0], "SNOW": [0.0, np.nan]}))["days_without_snow_value"] == ["2026-11-05"])
zero = C.e5(arm, days, tr, pres, np.random.default_rng(1)); check("E5: none absent -> [0, 0] comes with a note that it isn't certainty", zero["absent"] == 0 and "not certainty" in zero["note"] and zero["absent_trips"] == [])
gone = C.e5(arm, days, tr, C.Presence(seen[seen.t < 0], polls), np.random.default_rng(1)); check("E5: each absent trip is listed", gone["absent_trips"] == [{"date": day, "trip_id": "k"}] and gone["note"] is None)
fs = pd.DataFrame({"date": day, "trip_id": ["k"], "stop_id": ["102"], "method": ["stopped_at"], "arr": [C.clock(day, "07:50") + 30], "dep": [C.clock(day, "07:53")], "first_sa": [C.clock(day, "07:51") + 30]})
check("E3's early-share line moves with the first-'stopped' arrival rule", C.e3_context(arm, days, sc, fs, polls)["early"] == 1 and C.e3_context(arm, days, sc, fs, polls, arrival="first_sa")["early"] == 0)
two = pd.DataFrame({"date": ["2026-11-03", "2026-11-05"], "weekday": ["Tue", "Thu"], "school_day": 1, "dismissal": "15:19", "first_bell": "08:00"}); pl2 = {d: np.arange(C.clock(d, "04:00"), C.clock(d, "23:00"), 20.0) for d in two.date}
sf = pd.concat([sc.assign(date=d, pos="first", sched_arr=C.clock(d, "07:52"), sched_dep=C.clock(d, "07:52")) for d in two.date]); ef = pd.concat([fs.assign(date=d, arr=C.clock(d, "07:40"), dep=C.clock(d, "07:53")) for d in two.date])
check("I-MR: a bus that waits at its first stop is early by arrival, on time by departure; both limits are shown", C.imr_limits(arm, two, sf, ef, pl2)["centre"] == 0.0 and C.imr_limits(arm, two, sf, ef, pl2, first_stop="dep")["centre"] == 1.0)
check("weekday mix", X.weekday_mix(dd, {"E4": ["2026-11-05"]})["E4"] == {"Mon": 0, "Tue": 0, "Wed": 0, "Thu": 1, "Fri": 0})
ev = pd.DataFrame({"date": day, "trip_id": list("abcd"), "stop_id": "72", "method": ["stopped_at", "interpolated", "stopped_at", "missing"]})
q = X.school_stop_quality(ev, dd, {day: {"offshape_near_school_stop": {"72": {"reports": 50, "offshape": 5}}}}, ("72",))["72"]
check("school stops: interpolated 1 of 3; off-shape 5 of 50", near(q["interpolated_share"], 1 / 3) and near(q["offshape_share"], 0.1) and q["missing"] == 1)
sch = pd.DataFrame({"date": day, "trip_id": list("abcd"), "stop_id": "72", "sched_dep": 1000.0})
ev = pd.DataFrame({"date": day, "trip_id": list("abcd"), "stop_id": "72", "dep_low": [900.0, 930, 950, np.nan], "dep_high": [930.0, 950, 970, np.nan]})
check("E3 certainty: early / can't tell / not early / no bracket", X.e3_certainty(arm, dd, sch, ev, pd.DataFrame({"date": day, "trip_id": list("abcd"), "status": ["early", "not_early", "not_early", "early"]})) == {"early": 1, "not_early": 1, "cant_tell": 1, "no_bracket": 1})

# monthly re-check: the frozen instrument check, pooled over the month's days
tmp = tempfile.mkdtemp(); keep = (MO.PIC.check_day, MO.PIC.PILOT_START, MO.PIC.PILOT_END)
for d in ("2026-11-02", "2026-11-03"): open(os.path.join(tmp, f"stop_events_{d}.csv"), "w").close()
def fake(sd, lamp, a, b):
    if MO.PIC.PILOT_START <= sd <= MO.PIC.PILOT_END:
        MO.PIC.POOL.extend([(x, not (x > 4 and i % 2)) for i, x in enumerate(np.linspace(-5, 10, 60))]); MO.PIC.POOL_ARR.extend([0.1, 0.3]); MO.PIC.POOL_DEP.extend([-0.4, -0.2])
    return {"C2": {"n": 50, "matching_errors": 1}}
MO.PIC.check_day = fake; r = MO.recheck(MO.month_days("2026-11"), pd.DataFrame({"service_date": ["2026-11-02", "2026-11-03"]}), tmp, tmp)
MO.PIC.check_day, MO.PIC.PILOT_START, MO.PIC.PILOT_END = keep; c3 = r["capture_vs_lateness"]
check("monthly re-check: both days pooled, 28 listed without a record, biases and errors", r["days_checked"] == 2 and len(r["days_without_record"]) == 28 and near(r["arrival"]["bias_min"], 0.2) and near(r["departure"]["bias_min"], -0.3) and r["matching_errors"] == {"n": 2, "of": 100})
check("monthly re-check: odds ratio below 1 with its interval", c3["n"] == 120 and c3["odds_ratio_per_5min"] < 1 and c3["or_95ci"][0] < c3["odds_ratio_per_5min"] < c3["or_95ci"][1], str(c3))

# ================================================================================ the whole run on generated data, and the guard
import synthetic
C.cusum_h = lambda p: {"defined": False, "why": "tested in test_bell_core.py"}      # slow, and not changed
G = synthetic.build(); G["sched"]["checkpoint"] = True
lo, hi = (G["sched"].groupby(["date", "trip_id"]).stop_seq.transform(f) for f in ("min", "max"))
G["sched"]["pos"] = np.where(G["sched"].stop_seq == lo, "first", np.where(G["sched"].stop_seq == hi, "last", "mid"))
fake_fit = lambda df, scale=5.0: {"slots": sorted(df.slot.unique()), "draws": {"trip": np.zeros((50, df.slot.nunique())) + 3, "sd_day": np.ones(50), "sigma": np.ones(50), "nu": np.full(50, 20.0)}, "check": {"rhat_max": 1.0, "passes": True}}
met = {d: {"offshape_near_school_stop": {s: {"reports": 10, "offshape": 1} for s in rse.ANCHOR_STOPS}, "seen_only_at_first_stop": []} for d in G["polls"]}
for k in ("A", "B"):
    a = (k, G["days"][k], G["sched"], G["trips"], G["events"], G["seen"], G["polls"])
    base, led = R.run_arm(*a, G["capture"]); sec_ = R.secondary(*a, led, metrics=met, s5_fitter=fake_fit)
    want = {"S2", "S3", "S4", "S5", "E4_buffer_boot95", "E3_context_interval", "E3_certainty", "weekday_mix", "school_stop_quality", "E5_seen_only_at_first_stop", "weather", "S2_S3_S4_without_first_and_last_stops", "buses_moving_against_their_route_near_a_school_stop"}
    check(f"{k}: every added item is produced", set(sec_) == want, str(want ^ set(sec_)))
    check(f"{k}: the context interval sits on the registered context share", near(sec_["E3_context_interval"]["as_registered"]["share"], base["E3_context"]["share"]) and sec_["E3_context_interval"]["as_registered"]["passages"] == base["E3_context"]["passages"])
    mir, _ = R.mirror(*a, G["capture"])
    check(f"{k}: mirror pair runs at the other two stops and is labelled exploratory", mir["label"] == "exploratory" and {"E1", "E2", "E3", "E4", "M1"} <= set(mir) and "E5" not in mir)
    again, _ = R.run_arm(*a, G["capture"], short={("2026-11-03", "nobody", "102"): 1.0}, short_is="miss")
    check(f"{k}: with no trip short of the stop, the new code changes no result", str(again) == str(base))
a = types.SimpleNamespace(synthetic=False, scored_run=True, code_tag="x"); keep = (R.SHORT_AT_DEADLINE, R.GAP_BASIS)
check("the two readings are set as amendment R2 says: a late bus is a miss, a gap is timed by position reports", keep == ("miss", "positions"), str(keep))
hms = lambda *x: np.array([(int(t[:2]) * 60 + int(t[3:5])) * 60 + int(t[6:]) for t in x], dtype=float); steady = lambda p, q: np.arange(hms(p)[0], hms(q)[0], 20.0)
ends = steady("06:00:00", "08:50:00"), steady("09:03:37", "09:30:00")
sent = np.r_[ends[0], hms("08:50:22", "08:58:36", "09:03:17"), ends[1]]; pos = np.r_[ends[0], hms("08:50:21", "09:02:11", "09:02:59", "09:03:17"), ends[1]]
wins = [tuple(hms(*w)) for w in (("06:45:00", "09:00:00"), ("06:15:00", "09:15:00"))]
check("a retry stamped with its failed first attempt hides a gap from requests (8.2 and 4.7 minutes); positions show 11.8, and it excludes both morning windows",
      [C.window_gap(sent, *w)[0] for w in wins] == [False, False] and [C.window_gap(pos, *w) for w in wins] == [(True, 710.0)] * 2, str([C.window_gap(pos, *w) for w in wins]))
def says():
    try: R.guard(a); return ""
    except SystemExit as e: return str(e)
R.SHORT_AT_DEADLINE, R.GAP_BASIS = None, "polls"; m1 = says(); R.SHORT_AT_DEADLINE = "miss"; m2 = says(); R.SHORT_AT_DEADLINE, R.GAP_BASIS = keep
import compare_runs as CR
dif = CR.differences({"E1": [{"slot": "07:43", "p_hat": 0.9}, {"slot": "07:52", "p_hat": 0.5}], "E2": {"4_in_5": "07:43"}, "run": {"x": 1}}, {"E1": [{"slot": "07:52", "p_hat": 0.4}, {"slot": "07:43", "p_hat": 0.9}], "E2": {"4_in_5": "07:43"}, "new": 3, "run": {"x": 2}})
check("run 1 against run 2: only real differences are listed, rows matched by trip, new items named", [(r["figure"], r["run_1"], r["run_2"]) for r in dif] == [("E1/07:52/p_hat", 0.5, 0.4), ("new", "(not in run 1)", 3)], str(dif))
r1 = {"M1": {"m": [{"date": "2026-11-05", "v": 4}]}}; r2 = {"M1": {"m": [{"date": "2026-11-03", "v": 9}, {"date": "2026-11-05", "v": 4}]}}
check("run 1 against run 2: an extra row in a list is one change, not a shift of every row", {x["figure"] for x in CR.differences(r1, r2)} == {"M1/m/2026-11-03/date", "M1/m/2026-11-03/v"})
ts = os.path.join(tempfile.mkdtemp(), "t.txt"); base = "B4, R1 and the pre-outcome note. date_submitted 2026-12-14T21:47:15Z\n"; nid = "0123456789abcdef01234567"
def passes(extra): open(ts, "w", encoding="utf-8").write(base + extra + "\n"); return R.timestamp_ok(ts, now="2026-12-20T00:00")
check("filing record: amendment R2's own line, dated after run 1 -> accepted", passes(f"Amendment R2: filed 2026-12-18T15:04:05Z, OSF update {nid}"))
check("filing record: the first filing plus 'run 2' in words, a pending note, a date before run 1, a date in the future, or no OSF id -> refused", not any(passes(x) for x in (
    "scored run 2026-12-15", "Run 2 amendment: NOT YET FILED", "run-2 amendment 2026-12-18T15:04", f"Amendment R2: filed 2026-12-14T21:47:15Z, OSF update {nid}", f"Amendment R2: filed 2027-01-18T15:04:05Z, OSF update {nid}", "Amendment R2: filed 2026-12-18T15:04:05Z, OSF update pending")))
check("the PyMC and ArviZ versions are pinned in requirements.txt (section 5.6)", {"pymc", "arviz"} <= set(R.pins()), str(R.pins()))
check("guard: a reading not set -> no run", "readings" in m1 and "No data read" in m1); check("guard: readings set -> the filing check comes next", "readings" not in m2 and "No data read" in m2, m2[:80])
print(f"\n{len(FAIL)} failed: {FAIL}" if FAIL else "\nall checks passed")
sys.exit(1 if FAIL else 0)
