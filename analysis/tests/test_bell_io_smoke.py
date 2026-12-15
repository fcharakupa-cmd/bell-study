"""test_bell_io_smoke.py -- the scored run's data-loading path on HAND-MADE files in the collector's and MBTA's formats.

Checks schema, counts and the date rules only; computes no estimand. No real raw, event or timetable file is read.
Formats copied from the frozen code: collector columns (gps_allday_collector.COLS), GTFS tables read by
reconstruct_stop_events.Feed, run_day's stop_events CSV, the instrument check's C3 and C1_anchor blocks.
"""
import datetime as dt, io, json, os, sys, tempfile, zipfile
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__)); AN = os.path.dirname(HERE)
sys.path.insert(0, AN)
import bell_io as IO

FAIL = []
def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))
    if not cond: FAIL.append(name)


T = tempfile.mkdtemp(); RAW = os.path.join(T, "raw"); os.makedirs(RAW)
D, D1 = "2026-12-04", "2026-12-05"          # a Friday and the Saturday after it

# --- a tiny GTFS: one straight shape, three stops; WKD active, WKX expired (the "wrong timetable" trip), SAT Saturdays
def csv_text(rows, cols):
    return pd.DataFrame(rows, columns=cols).to_csv(index=False)
lat = lambda i: 42.300 + 0.020 * i / 60
z = os.path.join(T, "20261204.zip")
with zipfile.ZipFile(z, "w") as f:
    f.writestr("calendar.txt", csv_text([
        ["WKD", 1, 1, 1, 1, 1, 0, 0, "20261101", "20261231"], ["WKX", 1, 1, 1, 1, 1, 0, 0, "20261001", "20261031"],
        ["SAT", 0, 0, 0, 0, 0, 1, 0, "20261101", "20261231"]],
        ["service_id", "monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday", "start_date", "end_date"]))
    f.writestr("calendar_dates.txt", "service_id,date,exception_type\n")
    f.writestr("trips.txt", csv_text([["1", "WKD", "T1", "0", "S1"], ["1", "WKX", "T9", "0", "S1"], ["1", "SAT", "T2", "0", "S1"],
                                      ["99", "WKD", "Z1", "0", "S1"]], ["route_id", "service_id", "trip_id", "direction_id", "shape_id"]))
    st = []
    for t in ("T1", "T9", "T2", "Z1"):
        for seq, (sid, hm) in enumerate([("X1", "07:25:00"), ("102", "07:30:00"), ("X3", "07:35:00")], start=1):
            st.append([t, hm, hm, sid, seq, ""])
    f.writestr("stop_times.txt", csv_text(st, ["trip_id", "arrival_time", "departure_time", "stop_id", "stop_sequence", "checkpoint_id"]))
    f.writestr("stops.txt", csv_text([["X1", 42.302, -71.10], ["102", 42.310, -71.10], ["X3", 42.318, -71.10]], ["stop_id", "stop_lat", "stop_lon"]))
    f.writestr("shapes.txt", csv_text([["S1", 42.300, -71.10, 1], ["S1", 42.320, -71.10, 2]], ["shape_id", "shape_pt_lat", "shape_pt_lon", "shape_pt_sequence"]))

# --- collector files: T9 runs on D (07:20-07:40 ET, a report every 20 s, STOPPED_AT 102 at 07:30); T2 runs on D+1
COLS = ["poll_utc", "service_date", "vehicle_id", "route_id", "trip_id", "stop_id", "current_stop_sequence", "current_status",
        "latitude", "longitude", "bearing", "speed", "direction_id", "updated_at"]
def raw_file(date, trip):
    rows = []
    t0 = dt.datetime.fromisoformat(f"{date}T07:20:00-05:00")
    for i in range(61):
        t = t0 + dt.timedelta(seconds=20 * i); la = lat(i)
        at102 = abs(la - 42.310) < 1e-9
        rows.append([(t + dt.timedelta(seconds=3)).astimezone(dt.timezone.utc).isoformat(), date, "v1", "1", trip,
                     "102" if la <= 42.310 else "X3", "", "STOPPED_AT" if at102 else "IN_TRANSIT_TO", f"{la:.6f}", "-71.100000",
                     "0", "8", "0", t.isoformat()])
    pd.DataFrame(rows, columns=COLS).to_csv(os.path.join(RAW, f"gps_{date}.csv"), index=False)
raw_file(D, "T9"); raw_file(D1, "T2")

# --- raw_frames: own trip IDs from the date's file only; files listed with md5
seen, polls, own, files = IO.raw_frames(RAW, D)
check("raw_frames: own trip IDs = the date's file only (T9, not the next day's T2)", own == ["T9"], str(own))
check("raw_frames: seen holds both files' reports, labelled with the service date", set(seen.trip_id) == {"T9", "T2"} and set(seen.date) == {D})
check("raw_frames: both files listed with an md5", set(files) == {f"gps_{D}.csv", f"gps_{D1}.csv"} and all(len(v) == 32 for v in files.values()))
check("raw_frames: poll times parsed from poll_utc (UTC) and sorted", len(polls) == 122 and np.all(np.diff(polls) >= 0)
      and polls[0] == dt.datetime.fromisoformat(f"{D}T12:20:03+00:00").timestamp())
check("raw_frames: report times parsed from updated_at (offset -05:00)", seen.t.min() == dt.datetime.fromisoformat(f"{D}T07:20:00-05:00").timestamp())
s2, p2, own2, f2 = IO.raw_frames(RAW, "2026-12-06")
check("raw_frames: a missing day's file is listed MISSING, not skipped silently", f2.get("gps_2026-12-06.csv") == "MISSING" and own2 == [])

# --- schedule_for: the 50% fallback uses the date's own trips only
feed = IO.rse.Feed(z)
sched, trips, note = IO.schedule_for(feed, D, own)
check("fallback: 0 of 1 active trips seen -> fallback to T9's service only (WKX), never Saturday's",
      note["fallback"] and note["service_ids"] == ["WKX"] and sorted(trips.trip_id) == ["T9"], str(note))
_, trips_old, note_old = IO.schedule_for(feed, D, sorted(set(seen.trip_id)))
check("(the first draft's bug, reproduced) with next-day IDs Saturday's service would have entered the schedule", "SAT" in note_old["service_ids"])
check("schedule: routes 1/52 only; 3 stops; times on the service date", set(sched.route_id) == {"1"} and len(sched) == 3
      and sched[sched.stop_id == "102"].sched_arr.iloc[0] == dt.datetime.fromisoformat(f"{D}T07:30:00-05:00").timestamp())

# --- rebuild_events (the frozen run_day) + load_events
ev_dir, mt_dir = os.path.join(T, "events"), os.path.join(T, "metrics")
m = IO.rebuild_events(RAW, D, feed, ev_dir, mt_dir)
check("run_day: ran against the given version; trips-seen count matches ours (0 active trips seen)",
      m is not None and m["trips_scheduled_seen"] == note["trips_seen"] == 0, f"{m and m['trips_scheduled_seen']}")
E = IO.load_events(ev_dir, D)
check("load_events: columns and one row per stop of T9", list(E.columns) == ["date", "trip_id", "stop_id", "method", "arr", "dep", "first_sa"]
      and sorted(E.stop_id) == ["102", "X1", "X3"])
e102 = E[E.stop_id == "102"].iloc[0]
check("load_events: STOPPED_AT at 102 -> arrival 07:29:40 (rule 1: report before, <= 90 s), first_sa 07:30:00",
      e102.method == "stopped_at" and e102.arr == dt.datetime.fromisoformat(f"{D}T07:29:40-05:00").timestamp()
      and e102.first_sa == dt.datetime.fromisoformat(f"{D}T07:30:00-05:00").timestamp())
ex = E[E.stop_id == "X1"].iloc[0]
check("load_events: X1 interpolated (rule 2), first_sa empty -> NaN", ex.method == "interpolated" and np.isnan(ex.first_sa) and not np.isnan(ex.arr))

# --- load_capture: C3 and C1_anchor, every day listed
MD = os.path.join(T, "ic"); os.makedirs(MD)
json.dump({"C3": {"n": 500, "miss_rate": 0.012}, "C1_anchor": {"102": {"crossings": 40, "captured": 39, "coverage": 0.975}}},
          open(os.path.join(MD, f"instrument_check_{D}.json"), "w"))
json.dump({"C1_C3": "pending reference data"}, open(os.path.join(MD, f"instrument_check_{D1}.json"), "w"))
cap, anc, cf = IO.load_capture(MD, [D, D1, "2026-12-07"])
check("load_capture: C3 -> (n, round(n * rate))", cap == {D: (500, 6)})
check("load_capture: C1_anchor -> (crossings, captured)", anc[D] == {"102": (40, 39)})
check("load_capture: a day without C3 and a day without a file are both listed", "NO C3" in cf[D1] and cf["2026-12-07"] == "MISSING")

# --- version_map with the md5 manifest
idx = pd.DataFrame({"feed_start_date": ["20261204"], "feed_end_date": ["20270403"], "feed_version": ["Winter 2027, 2026-12-11T22:30:39+00:00, version D"],
                    "archive_url": ["https://cdn.mbtace.com/archive/20261204.zip"], "name": ["20261204"]})
AR = os.path.join(T, "archives", "20261204"); os.makedirs(AR); import shutil; shutil.copy(z, os.path.join(AR, "20261204.zip"))
good = {"20261204": IO.md5(z)}
vm, need = IO.version_map([D], idx, os.path.join(T, "archives"), good)
check("version_map: archive on disk with the pinned md5 -> used", need == [] and vm[D]["name"] == "20261204")
vm, need = IO.version_map([D], idx, os.path.join(T, "archives"), {"20261204": "0" * 32})
check("version_map: md5 not as pinned -> refused", D not in vm and any("not as pinned" in n for n in need), str(need))
open(os.path.join(T, "man.csv"), "w").write("name,md5\n20261204," + IO.md5(z) + "\n")
check("read_manifest: name,md5 CSV", IO.read_manifest(os.path.join(T, "man.csv")) == good and IO.read_manifest(os.path.join(T, "nope.csv")) is None)

print(f"\n{len(FAIL)} failed" if FAIL else "\nall checks passed")
sys.exit(1 if FAIL else 0)
