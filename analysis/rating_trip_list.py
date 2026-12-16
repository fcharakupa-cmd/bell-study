#!/usr/bin/env python3
"""rating_trip_list.py -- The Bell Study: the trip lists for a new timetable (pre-registration section 1.4, "Rating changes").

Re-derives, by the registered rule, the candidate trips (E1, E2, M1) and the dismissal trips (E3) from one timetable file and the
school calendars. Schedules only: no position, event or outcome is read.

USAGE: python -P analysis/rating_trip_list.py --project <folder> --gtfs <zip> --from 2026-12-14 --to 2027-04-02
"""
import argparse, json, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bell_core as C
import bell_io as IO
from bell_config import ARMS


def lists(feed, cal, start, end):
    out = {}
    for key, arm in ARMS.items():
        groups = {}
        for d in C.school_days(cal[key], start, end).itertuples(index=False):
            T = feed.trips[feed.trips.service_id.isin(feed.active(d.date.replace("-", "")))]
            sched, _, _ = IO.schedule_for(feed, d.date, list(T.index))
            sched = sched[sched.route_id == arm["route"]]
            lo, hi = C.clock(d.date, arm["cand_from"]), C.deadline(arm, d, arm["walk"])
            am = sched[(sched.stop_id == arm["stop_am"]) & (sched.sched_arr >= lo) & (sched.sched_arr <= hi)].sort_values("sched_arr")
            typ = C.day_type(arm, d)
            pm = [] if typ == "unknown" else [C.hm_of(x) for x in C.dismissal_trips(arm, d, sched, arm["walk"], 0.0).sched_dep]
            k = (tuple(C.hm_of(x) for x in am.sched_arr), typ, d.dismissal, tuple(pm))
            groups.setdefault(k, []).append(d.date)
        out[key] = [{"morning_candidates": list(a), "day_type": t, "dismissal": dis, "dismissal_trips": list(p), "school_days": len(ds), "dates": ds}
                    for (a, t, dis, p), ds in sorted(groups.items(), key=lambda kv: -len(kv[1]))]
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True); ap.add_argument("--gtfs", required=True)
    ap.add_argument("--from", dest="start", required=True); ap.add_argument("--to", dest="end", required=True); ap.add_argument("--out")
    a = ap.parse_args()
    cal = {k: IO.load_calendar(os.path.join(a.project, ARMS[k]["calendar"])) for k in ARMS}
    txt = json.dumps({"gtfs": os.path.basename(a.gtfs), "md5": IO.md5(a.gtfs), "lists": lists(IO.rse.Feed(a.gtfs), cal, a.start, a.end)}, indent=1)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(txt)
    print(txt)


if __name__ == "__main__":
    main()
