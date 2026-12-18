#!/usr/bin/env python3
"""bell_daily_chart.py -- The Bell Study: Route 52's daily chart for monitoring, as set by amendment R3 (filed on OSF 2026-12-17).

It replaces, for Route 52 only, the registered daily chart of section 5.8 (2), whose limits (-10.7% and 107.2%) no day could cross.
Route 1 keeps the registered chart, and both routes keep their CUSUM. No baseline result uses this file.

The rule (amendment R3, section 3):
  x       = 100 * on-time visits / (recorded visits + scheduled visits of confirmed-absent trips), scheduled 06:15 to 09:15
  level   = 0.8 * yesterday's level + 0.2 * x, starting at 48.26
  signal  : level at or below 30.0, on falls only; the level then restarts at 48.26
  no point: the morning window is excluded (section 3.4), or recorded + confirmed-absent visits are under 75% of the scheduled ones.
            The level stays where it was and the day is listed
  new timetable: the level restarts; the limit carries over only if the same nine trips run within 2 minutes of their baseline times.
            If not, the chart stops until a new dated amendment

The choices the amendment leaves open are tagged [IC-22] to [IC-24] and listed in IMPLEMENTATION_NOTES.md.

USAGE: python -P analysis/bell_daily_chart.py --project <folder> --raw-dir <folder> --archive-index <archived_feeds snapshot> --to 2027-01-15 --out <new folder>
"""
import argparse, json, os, re, sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bell_core as C
from bell_config import ARMS, ONTIME, POOL_MOVE_MIN

ARM = ARMS["B"]
START, WEIGHT, SIGNAL, MIN_SHARE = 48.26, 0.2, 30.0, 0.75
MONITORING_FROM = "2026-12-21"          # the first school day after BELL_02 (section 5.8)
TIMETABLES = [("winter 2026-27", "2026-12-13", "2027-04-03")]      # first and last day; add the next one before its first school day
R3_LINE = re.compile(r"^Amendment R3: filed \d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?Z, OSF update [0-9a-f]{24}\s*$", re.M)


def window_trips(sched, date, arm=ARM):
    """Every trip of the route with a visit scheduled in the morning window, as (direction, [(stop, minute of day), ...]) over the
    whole trip, in order of direction and first time."""
    w0, w1 = C.clock(date, arm["am_window"][0]), C.clock(date, arm["am_window"][1])
    s = sched[(sched.date == date) & (sched.route_id == arm["route"])]
    ids = s[(s.sched_arr >= w0) & (s.sched_arr < w1)].trip_id.unique()
    out = []
    for _, g in s[s.trip_id.isin(ids)].sort_values("stop_seq").groupby("trip_id"):
        out.append((str(g.direction_id.iloc[0]), [(p, C.minutes_of_day(t)) for p, t in zip(g.stop_id, g.sched_arr)]))
    return sorted(out, key=lambda x: (x[0], x[1][0][1]))


def same_trips(now, base, tol=POOL_MOVE_MIN):
    """The same trips, each within `tol` minutes of its baseline time at every stop [IC-22]."""
    return len(now) == len(base) and all(
        a[0] == b[0] and [p for p, _ in a[1]] == [p for p, _ in b[1]] and all(abs(x - y) <= tol + 1e-9 for (_, x), (_, y) in zip(a[1], b[1]))
        for a, b in zip(now, base))


def day_point(date, sched, trips, events, pres, times, arm=ARM):
    """One school day: the counts, the share x, and the registered share beside it. times = the day's sorted position-report times."""
    w0, w1 = C.clock(date, arm["am_window"][0]), C.clock(date, arm["am_window"][1])
    S = sched[(sched.date == date) & (sched.route_id == arm["route"]) & (sched.sched_arr >= w0) & (sched.sched_arr < w1)]
    M = S.merge(events[events.method.isin(["stopped_at", "interpolated"])], on=["date", "trip_id", "stop_id"])
    dev = (M.arr - M.sched_arr) / 60.0
    on, early, late = int(((dev >= ONTIME[0]) & (dev <= ONTIME[1])).sum()), int((dev < ONTIME[0]).sum()), int((dev > ONTIME[1]).sum())
    T = trips[(trips.date == date) & trips.trip_id.isin(S.trip_id.unique())]
    absent = sorted(t.trip_id for t in T.itertuples(index=False) if pres.status(date, t.trip_id, t.span0, t.span1) == "absent")
    gone, n, sch = int(S.trip_id.isin(absent).sum()), int(len(M)), int(len(S))
    counted = n + gone
    excluded, gap = C.window_gap(times, w0, w1)
    status = "window excluded" if excluded else "too few visits" if not sch or counted < MIN_SHARE * sch else "point"
    pct = lambda k, d: 100.0 * k / d if d else None
    return {"date": date, "weekday": pd.Timestamp(date).day_name()[:3], "status": status, "longest_gap_min": round(gap / 60.0, 1) if np.isfinite(gap) else None,
            "scheduled_visits": sch, "recorded_visits": n, "absent_visits": gone, "left_out_visits": sch - counted, "absent_trips": absent,
            "on_time": on, "early": early, "late": late, "x": pct(on, counted) if status == "point" else None,
            "registered_share": pct(on, n) if not excluded else None,
            "early_share": pct(early, counted), "late_share": pct(late, counted), "absent_share": pct(gone, counted)}


def run_chart(points, start=START, weight=WEIGHT, signal=SIGNAL):
    """The level and the signals over school days in date order. Each point may carry `rating` (the timetable's season), `version` (its
    file) and `same_trips`. The trips are checked on the first school day of every timetable file [IC-23]."""
    level, rating, version, stopped, out = float(start), None, None, False, []
    for p in sorted(points, key=lambda p: p["date"]):
        row = {**p, "restarted": False, "signal": False}
        if p.get("rating") != rating:
            row["restarted"] = rating is not None; level, rating = float(start), p.get("rating")
        if p.get("version") != version:
            version = p.get("version"); stopped = stopped or not p.get("same_trips", True)
        if stopped:
            out.append({**row, "status": "chart stopped: new timetable needs a dated amendment", "level": None}); continue
        if p["status"] == "point":
            level = (1 - weight) * level + weight * p["x"]
            row["signal"] = bool(level <= signal)
        row["level"] = level
        out.append(row)
        if row["signal"]:
            level = float(start)
    return out


def rating_of(date):
    """The timetable in service on the date, or None if its dates are not listed yet. MBTA's files can carry the next season's name
    weeks before that timetable starts, so the dates are listed here and the name is not used [IC-24]."""
    return next((name for name, a, b in TIMETABLES if a <= date <= b), None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True, help="folder holding the school calendar"); ap.add_argument("--raw-dir", required=True)
    ap.add_argument("--archive-index", required=True); ap.add_argument("--archives", help="default: <project>/gtfs_archive_downloads")
    ap.add_argument("--baseline-date", default="2026-10-26", help="the baseline school day whose timetable the nine trips are compared with")
    ap.add_argument("--to", required=True); ap.add_argument("--out", required=True); ap.add_argument("--noaa", help="daily weather, shown beside")
    a = ap.parse_args()
    if not R3_LINE.search(open(os.path.join(HERE, "OSF_TIMESTAMP.txt"), encoding="utf-8").read()):
        sys.exit("OSF_TIMESTAMP.txt does not hold amendment R3's filing line. Nothing read.")
    if os.path.exists(a.out) and os.listdir(a.out):
        sys.exit(f"{a.out} is not empty. Nothing written.")
    import bell_io as IO
    days = C.school_days(IO.load_calendar(os.path.join(a.project, ARM["calendar"])), MONITORING_FROM, a.to)
    if days.empty:
        sys.exit(f"no school day from {MONITORING_FROM} to {a.to}.")
    unknown = [d for d in days.date if rating_of(d) is None]
    if unknown:
        sys.exit(f"no timetable listed for {unknown[0]}: add its first and last day to TIMETABLES. Nothing read.")
    vmap, need = IO.version_map([a.baseline_date, *days.date], IO.read_archive_index(a.archive_index), a.archives or os.path.join(a.project, "gtfs_archive_downloads"))
    if need:
        sys.exit(f"timetable versions not usable: {need}.")
    feeds, pts = {}, []

    def feed(d):
        path = vmap[d]["path"]
        if path not in feeds:
            feeds[path] = IO.rse.Feed(path)
        return feeds[path]

    def timetable(d):                                                     # the day's timetable as published, whatever ran
        f = feed(d)
        return IO.schedule_for(f, d, list(f.trips.index[f.trips.service_id.isin(f.active(d.replace("-", "")))]))

    base = window_trips(timetable(a.baseline_date)[0], a.baseline_date)
    for d in days.date:
        f, v = feed(d), vmap[d]
        seen, _, own, files = IO.raw_frames(a.raw_dir, d)
        sched, trips, _ = IO.schedule_for(f, d, own) if own else timetable(d)
        have = files.get(f"gps_{d}.csv") != "MISSING" and IO.rebuild_events(a.raw_dir, d, f, os.path.join(a.out, "events"), os.path.join(a.out, "events_metrics")) is not None
        events = IO.load_events(os.path.join(a.out, "events"), d) if have else pd.DataFrame(columns=["date", "trip_id", "stop_id", "method", "arr"])
        times = IO.position_times(seen).get(d, np.array([])) if have else np.array([])
        p = day_point(d, sched, trips, events, C.Presence(seen, {d: times}), times)
        pts.append({**p, "rating": rating_of(d), "version": v["name"], "md5": v["md5"], "same_trips": same_trips(window_trips(timetable(d)[0], d), base)})
    rows = run_chart(pts)
    if a.noaa:
        w = IO.load_noaa(a.noaa).set_index("date")
        for r in rows:
            r["rain_mm"], r["snow_mm"] = (float(w.PRCP[r["date"]]), float(w.SNOW[r["date"]])) if r["date"] in w.index else (None, None)
    res = {"rule": "amendment R3", "start": START, "weight": WEIGHT, "signal_at_or_below": SIGNAL, "days": rows,
           "signals": [r["date"] for r in rows if r["signal"]], "days_without_a_point": [{"date": r["date"], "why": r["status"]} for r in rows if r["status"] != "point"]}
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, "route52_daily_chart.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1)
    pd.DataFrame(rows).to_csv(os.path.join(a.out, "route52_daily_chart.csv"), index=False)
    for r in rows:
        print(r["date"], r["weekday"], r["status"], "x", None if r["x"] is None else round(r["x"], 1), "level", None if r["level"] is None else round(r["level"], 1), "SIGNAL" if r["signal"] else "")


if __name__ == "__main__":
    main()
