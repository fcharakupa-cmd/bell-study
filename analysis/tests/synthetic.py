"""synthetic.py -- generated inputs for the BELL_02 analysis, with outcomes chosen by hand so every estimand has a known answer.

No real outcome data is read. The only real inputs are the two school calendars (dates, bells, dismissal times), which are
not outcome data (pre-registration section 3.6 iii). Stop IDs at the four school stops are reused so the arm configs apply;
every time and every event below is invented.
"""
import os, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import bell_core as C
from bell_config import ARMS, BASELINE

PROJECT = os.environ.get("BELL_PROJECT_DIR", "")   # folder holding the two school calendars

A_AM = ["06:44", "06:52", "07:00", "07:08", "07:16", "07:24", "07:32", "07:43", "07:52", "08:02", "08:12", "08:22"]
A_PM = [f"{h:02d}:{m:02d}" for h in range(12, 18) for m in range(0, 60, 10) if "12:30" <= f"{h:02d}:{m:02d}" <= "17:30"]
B_AM = ["06:20", "07:22", "08:02"]
B_PM = ["10:48", "11:38", "13:27", "14:25", "15:16", "16:15"]


def calendars():
    out = {}
    for k, arm in ARMS.items():
        d = pd.read_csv(os.path.join(PROJECT, arm["calendar"]), dtype=str).fillna("")
        d["school_day"] = d.school_day.astype(int)
        out[k] = d
    return out


def build():
    cal = calendars()
    daysA = C.school_days(cal["A"], *BASELINE["A"]); daysB = C.school_days(cal["B"], *BASELINE["B"])
    gap_date = daysA.date.iloc[20]
    plan = {"gap_date": gap_date, "A_absent_0732": daysA.date.iloc[5], "A_missing_0732": daysA.date.iloc[9],
            "A_late_0743": [daysA.date.iloc[i] for i in (1, 11, 21)], "A_ontime_0752": list(daysA.date.iloc[:10]),
            "B_late_0722": [daysB.date.iloc[i] for i in (2, 12)], "B_absent_0722": daysB.date.iloc[22]}
    reg = daysA[daysA.weekday != "Wed"].date.tolist()
    plan["A_absent_1530"] = reg[3]; plan["A_missing_1530"] = reg[7]
    sched, events, seen = [], [], []
    absent, unconfirmed = set(), set()
    all_dates = sorted(set(daysA.date) | set(daysB.date))

    def add_trip(date, route, tid, stops, t_stop, delay_min, kind, school_stop):
        """stops: list of (stop_id, offset_min from the school stop). kind: ok | absent | missing_at_school | no_positions."""
        rows = []
        for seq, (sid, off) in enumerate(stops, start=1):
            tt = C.clock(date, t_stop, off)
            rows.append({"date": date, "trip_id": tid, "route_id": route, "direction_id": "0", "stop_id": sid, "stop_seq": seq,
                         "sched_arr": tt, "sched_dep": tt})
        sched.extend(rows)
        if kind in ("absent", "no_positions"):
            (absent if kind == "absent" else unconfirmed).add((date, tid)); return
        s0, s1 = rows[0]["sched_dep"] + delay_min * 60, rows[-1]["sched_arr"] + delay_min * 60
        for t in np.arange(s0 - 60, s1 + 60, 30.0):
            seen.append({"date": date, "trip_id": tid, "t": float(t)})
        for r in rows:
            if kind == "missing_at_school" and r["stop_id"] == school_stop:
                events.append({"date": date, "trip_id": tid, "stop_id": r["stop_id"], "method": "missing", "arr": np.nan, "dep": np.nan, "first_sa": np.nan})
                continue
            if r["stop_id"] == school_stop and school_stop in ("72", "84921"):     # boarding stop: delay applies to the departure
                dep = r["sched_dep"] + delay_min * 60; arr = dep - 20
            else:
                arr = r["sched_arr"] + delay_min * 60; dep = arr + 20
            events.append({"date": date, "trip_id": tid, "stop_id": r["stop_id"], "method": "stopped_at", "arr": arr, "dep": dep, "first_sa": arr + 20})

    for date in daysA.date:
        wd = daysA[daysA.date == date].weekday.iloc[0]
        for t in A_AM:
            tid = f"A_AM_{t.replace(':', '')}_{date}"; delay = 3.0; kind = "ok"
            if t == "07:32":
                delay = 2.0
                if date == plan["A_absent_0732"]: kind = "absent"
                if date == plan["A_missing_0732"]: kind = "missing_at_school"
            if t == "07:43":
                delay = 13.0 if date in plan["A_late_0743"] else 5.0
            if t == "07:52":
                delay = 0.0 if date in plan["A_ontime_0752"] else 4.0
            if t >= "08:02": delay = 2.0
            if t == "07:00" and date == gap_date: kind = "no_positions"
            add_trip(date, "1", tid, [("A_up", -10), ("102", 0), ("A_dn", 10)], t, delay, kind, "102")
        for t in A_PM:
            tid = f"A_PM_{t.replace(':', '')}_{date}"; delay = 1.0; kind = "ok"
            if t == "15:40" or (wd == "Wed" and t == "13:20"): delay = -2.0
            if t == "15:30" and date == plan["A_absent_1530"]: kind = "absent"
            if t == "15:30" and date == plan["A_missing_1530"]: kind = "missing_at_school"
            add_trip(date, "1", tid, [("P_up", -8), ("72", 0), ("P_dn", 8)], t, delay, kind, "72")
    for date in daysB.date:
        for t in B_AM:
            tid = f"B_AM_{t.replace(':', '')}_{date}"; delay = 3.0 if t == "07:22" else 1.0; kind = "ok"
            if t == "07:22" and date in plan["B_late_0722"]: delay = 30.0
            if t == "07:22" and date == plan["B_absent_0722"]: kind = "absent"
            add_trip(date, "52", tid, [("B_up1", -20), ("B_up2", -12), ("85371", 0), ("B_dn", 10)], t, delay, kind, "85371")
        for t in B_PM:
            tid = f"B_PM_{t.replace(':', '')}_{date}"; delay = -2.0 if t == "15:16" else 2.0
            add_trip(date, "52", tid, [("Q_up", -6), ("84921", 0), ("Q_dn", 9)], t, delay, "ok", "84921")

    polls = {}
    for date in all_dates:
        p = np.arange(C.clock(date, "04:00"), C.clock(date, "23:59") + 5400, 20.0)
        if date == gap_date:
            p = p[(p < C.clock(date, "06:50")) | (p > C.clock(date, "07:05"))]
        polls[date] = p
    sched = pd.DataFrame(sched)
    trips = sched.groupby(["date", "trip_id", "route_id"], as_index=False).agg(span0=("sched_dep", "min"), span1=("sched_arr", "max"))
    return {"days": {"A": cal["A"], "B": cal["B"]}, "sched": sched, "trips": trips, "events": pd.DataFrame(events),
            "seen": pd.DataFrame(seen), "polls": polls, "capture": {d: (1000, 6) for d in all_dates}, "plan": plan,
            "daysA": daysA, "daysB": daysB}
