"""test_daily_chart.py -- Route 52's daily chart (amendment R3), against hand-made days with known answers, and against the
28 published fall mornings (the shares are in the dataset, results/BELL02_run2_B.json, IMR). It reads no recording.

Run:  python -P analysis/tests/test_daily_chart.py
"""
import os, sys, tempfile
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE))
import bell_core as C
import bell_daily_chart as K

FAIL = []
def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))
    if not cond: FAIL.append(name)
near = lambda a, b, tol=1e-9: a is not None and abs(a - b) <= tol

# one school morning: 4 trips of 5 stops each, 06:30, 07:00, 07:30 and 08:50 (the last one has 3 visits before 09:15 and 2 from 09:15 on)
D = "2027-01-12"
def day(devs, seen_trips, step=10, date=D, times=None, how={}, at=("06:30", "07:00", "07:30", "08:50")):
    rows, ev, seen = [], [], []
    for k, hm in enumerate(at):
        for j in range(5):
            t = C.clock(date, hm, j * step); tid, st = f"T{k}", f"S{j}"
            rows.append((date, tid, "52", "0", st, j, t, t))
            if k in seen_trips:
                seen.append((date, tid, t))
                if devs[k][j] is not None: ev.append((date, tid, st, how.get((k, j), "stopped_at"), t + 60 * devs[k][j]))
    sched = pd.DataFrame(rows, columns=["date", "trip_id", "route_id", "direction_id", "stop_id", "stop_seq", "sched_arr", "sched_dep"])
    trips = sched.groupby(["date", "trip_id", "route_id"], as_index=False).agg(span0=("sched_dep", "min"), span1=("sched_arr", "max"))
    events = pd.DataFrame(ev, columns=["date", "trip_id", "stop_id", "method", "arr"]); seen = pd.DataFrame(seen, columns=["date", "trip_id", "t"])
    times = np.arange(C.clock(date, "05:00"), C.clock(date, "11:00"), 60.0) if times is None else times
    return K.day_point(date, sched, trips, events, C.Presence(seen, {date: times}), times), sched, times

ok = [0] * 5
p, sched, times = day([ok, ok, ok, ok], {0, 1, 2, 3})
check("a visit scheduled at 09:15 or later is outside the window", p["scheduled_visits"] == 18, p["scheduled_visits"])
check("every bus on time: x = 100 = the registered share", p["x"] == 100.0 and p["registered_share"] == 100.0)
p, *_ = day([[-1, 5, -1.01, 5.01, 0], ok, ok, ok], {0, 1, 2, 3})
check("on time is 1 minute early to 5 late, both ends included", (p["on_time"], p["early"], p["late"]) == (16, 1, 1))
p, *_ = day([ok, ok, ok, ok], {0, 1, 2})
check("an absent trip counts as not on time, and only its visits inside the window", p["absent_visits"] == 3 and near(p["x"], 100 * 15 / 18), p["x"])
check("the registered share beside it leaves the absent trip out", p["registered_share"] == 100.0)
check("on-time, early, late and absent shares add up to 100", near(p["x"] + p["early_share"] + p["late_share"] + p["absent_share"], 100))
p, *_ = day([ok, [None, None, 0, 0, 0], ok, ok], {0, 1, 2, 3})
check("a visit missing but not absent is left out of x", p["left_out_visits"] == 2 and p["x"] == 100.0)
p, *_ = day([[None] * 5, ok, ok, ok], {0, 1, 2, 3})
check("under 75% of the scheduled visits: no point", p["status"] == "too few visits" and p["x"] is None, (p["recorded_visits"], p["scheduled_visits"]))
p, *_ = day([ok, [None, None, None, None, 0], ok, ok], {0, 1, 2, 3})
check("14 of 18 visits is 77.8%: a point", p["status"] == "point")
hole = times[(times < C.clock(D, "07:00")) | (times > C.clock(D, "07:11"))]
p, *_ = day([ok, ok, ok, ok], {0, 1, 2, 3}, times=hole)
check("a recording gap over 10 minutes excludes the morning", p["status"] == "window excluded" and p["x"] is None)
p, *_ = day([ok, ok, ok, ok], {0, 1, 2}, times=np.array([]))
check("no recording at all: excluded, and no trip is called absent", p["status"] == "window excluded" and p["absent_trips"] == [])

p, *_ = day([ok, ok, ok, ok], {0, 1, 2, 3}, how={(0, 0): "interpolated", (0, 1): "missing"})
check("a visit read between two reports counts; one marked missing doesn't", (p["recorded_visits"], p["on_time"], p["left_out_visits"]) == (17, 17, 1))
p, *_ = day([ok, [0, 0, None, None, None], ok, ok], {0, 1, 2, 3})
check("a bus that stops partway is not absent: its other visits are left out", p["absent_trips"] == [] and p["left_out_visits"] == 3 and p["x"] == 100.0)
late = times[(times < C.clock(D, "09:35")) | (times > C.clock(D, "09:50"))]
p, *_ = day([ok, ok, ok, ok], {0, 1, 2}, times=late)
check("an unseen trip with a recording gap near its time is left out, not called absent", p["status"] == "point" and p["absent_trips"] == [] and p["left_out_visits"] == 3 and p["x"] == 100.0)
p, *_ = day([ok, ok, ok, ok], {0, 1, 2, 3}, at=("06:15", "07:00", "07:30", "08:50"))
check("a visit scheduled at exactly 06:15 is inside the window", p["scheduled_visits"] == 18)
p, *_ = day([ok, ok, ok, ok], {0, 1, 2, 3}, at=("06:14", "07:00", "07:30", "08:50"))
check("one scheduled at 06:14 is not", p["scheduled_visits"] == 17)
p, *_ = day([[None] * 5, ok, ok, ok], {0, 1, 2, 3}, step=5)
check("exactly 75% of the scheduled visits is a point", (p["recorded_visits"], p["scheduled_visits"], p["status"]) == (15, 20, "point"))
p, *_ = day([[None] * 5, [None, 0, 0, 0, 0], ok, ok], {0, 1, 2, 3}, step=5)
check("one visit fewer is not", p["recorded_visits"] == 14 and p["status"] == "too few visits")
p, *_ = day([ok, ok, ok, ok], {0, 1}, step=5)
check("absent visits count toward the 75%", (p["recorded_visits"], p["absent_visits"], p["status"], p["x"]) == (10, 10, "point", 50.0))

# the level and the signal
def pts(xs, **k): return [{"date": f"2027-{1 + i // 28:02d}-{1 + i % 28:02d}", "status": "point" if x is not None else "window excluded", "x": x, **k} for i, x in enumerate(xs)]
r = K.run_chart(pts([60.0]))
check("first level = 0.8 x 48.26 + 0.2 x x", near(r[0]["level"], 0.8 * 48.26 + 0.2 * 60))
r = K.run_chart(pts([0.0] * 4))
check("from the start it takes three mornings at 0% to signal", [x["signal"] for x in r] == [False, False, True, False])
check("after a signal the level restarts at 48.26", near(r[3]["level"], 0.8 * 48.26))
check("a level of exactly 30.0 signals", K.run_chart(pts([30.0]), start=30.0)[0]["signal"])
check("a lasting rise gives no signal", not any(x["signal"] for x in K.run_chart(pts([100.0] * 60))))
r = K.run_chart(pts([0.0, None, 0.0]))
check("a day with no point keeps the level and is listed", r[1]["level"] == r[0]["level"] and r[1]["status"] == "window excluded" and near(r[2]["level"], 0.64 * 48.26))
two = pts([0.0, 0.0, 0.0]); [x.update(rating="Winter 2027", version="w1", same_trips=True) for x in two[:2]]; two[2].update(rating="Spring 2027", version="s1", same_trips=True)
r = K.run_chart(two)
check("a new timetable restarts the level", r[2]["restarted"] and not r[2]["signal"] and near(r[2]["level"], 0.8 * 48.26))
two[2]["same_trips"] = False; more = two + [{"date": "2027-02-01", "status": "point", "x": 50.0, "rating": "Spring 2027", "version": "s2", "same_trips": True}]
r = K.run_chart(more)
check("a new timetable with other trips stops the chart, and it stays stopped", [x["level"] is None for x in r] == [False, False, True, True])
one = pts([50.0, 50.0]); [x.update(rating="Winter 2027", version="w2", same_trips=True) for x in one]; one[0]["version"] = "w1"
check("a corrected file of the same timetable doesn't restart the level", not any(x["restarted"] for x in K.run_chart(one)))

# amendment R3's own figures, from the 28 published fall mornings
FALL = [("10-26", 80.9639), ("10-27", 25.4808), ("10-28", 46.3592), ("10-29", 55.7178), ("10-30", 34.2233), ("11-02", 43.4783), ("11-04", 25.5422),
        ("11-05", 27.4038), ("11-09", 43.3735), ("11-12", 52.2892), ("11-13", 26.6827), ("11-16", 50.8393), ("11-17", 55.9322), ("11-18", 45.4106),
        ("11-19", 47.5728), ("11-20", 19.7590), ("11-23", 81.6425), ("11-24", 66.2921), ("11-25", 86.5707), ("11-30", 53.8462), ("12-01", 31.1436),
        ("12-02", 68.1928), ("12-03", 38.5542), ("12-04", 63.4383), ("12-07", 41.4458), ("12-08", 43.9614), ("12-09", 21.9807), ("12-10", 73.1884)]
check("the published shares average 48.26, the level's start", len(FALL) == 28 and near(np.mean([v for _, v in FALL]), K.START, 0.005), np.mean([v for _, v in FALL]))
check("November 24: 118 on-time visits of 178 recorded is the published 66.3", near(dict(FALL)["11-24"], 100 * 118 / 178, 1e-4))
new = [(d, 100 * 118 / (178 + 241) if d == "11-24" else v) for d, v in FALL]                 # and 241 visits of five absent buses
check("counted with the absent buses, November 24 is 28.2 and the mean is 46.9", round(dict(new)["11-24"], 1) == 28.2 and round(np.mean([v for _, v in new]), 1) == 46.9)
r = K.run_chart([{"date": "2026-" + d, "status": "point", "x": v} for d, v in new])
check("over the fall the level never signals, and its lowest value is 39.1", not any(x["signal"] for x in r) and round(min(x["level"] for x in r), 1) == 39.1, min(x["level"] for x in r))

# the nine-trips check
base = K.window_trips(sched, D); D2 = "2027-03-29"                      # after the clocks change
def moved(minutes, drop=False):
    s = day([ok] * 4, {0}, date=D2)[1]; s = s[s.trip_id != "T3"] if drop else s
    return K.window_trips(s.assign(sched_arr=s.sched_arr + 60 * minutes * (s.trip_id == "T1")), D2)
check("the same trips on another date, across a clock change", K.same_trips(moved(0), base))
check("a trip moved by 2 minutes is the same; by 3 minutes it isn't", K.same_trips(moved(2), base) and not K.same_trips(moved(3), base))
check("a missing trip isn't the same timetable", not K.same_trips(moved(0, drop=True), base))
turned = [("1" if i == 1 else a, b) for i, (a, b) in enumerate(base)]
check("a trip in the other direction isn't the same", not K.same_trips(turned, base))
check("the timetable is known by its dates, and an unlisted date has none", K.rating_of("2026-12-21") == K.rating_of("2027-04-02") == "winter 2026-27" and K.rating_of("2027-04-05") is None)

# the program's own stops: each comes before any recording is read
def stops(*args, here=None):
    old = sys.argv, K.HERE
    sys.argv, K.HERE = ["bell_daily_chart.py", "--raw-dir", "none", "--archive-index", "none", *args], here or K.HERE
    try:
        K.main(); return ""
    except SystemExit as e:
        return str(e)
    finally:
        sys.argv, K.HERE = old
with tempfile.TemporaryDirectory() as tmp:
    full, proj, bare = (os.path.join(tmp, n) for n in ("full", "project", "bare")); [os.makedirs(x) for x in (full, proj, bare)]
    open(os.path.join(full, "x"), "w").close(); open(os.path.join(bare, "OSF_TIMESTAMP.txt"), "w").close()
    cal = os.path.join(proj, K.ARM["calendar"]); os.makedirs(os.path.dirname(cal), exist_ok=True)
    with open(cal, "w", encoding="utf-8") as f:
        f.write("date,weekday,school_day,day_number,first_bell,dismissal,note\n2027-04-02,Fri,1,1,07:50,14:20,\n2027-04-05,Mon,1,2,07:50,14:20,\n")
    check("without amendment R3's filing line it stops", "filing line" in stops("--project", proj, "--to", "2027-04-02", "--out", os.path.join(tmp, "o"), here=bare))
    check("the repository's own file holds that line; a folder with files in it stops the run", "is not empty" in stops("--project", proj, "--to", "2027-04-02", "--out", full))
    check("a date with no timetable listed stops it", "no timetable listed for 2027-04-05" in stops("--project", proj, "--to", "2027-04-05", "--out", os.path.join(tmp, "o")))

print(f"\n{len(FAIL)} failed" if FAIL else "\nall passed"); sys.exit(bool(FAIL))
