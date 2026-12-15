#!/usr/bin/env python3
"""bell_scored.py -- assemble the real baseline inputs and make the ONE scored BELL_02 run (both arms).

Scored run only: there is no synthetic mode here (review 2026-12-14). Refuses to run unless bell_run.guard() passes: OSF
timestamp recorded for B4, R1 and the pre-outcome note; code tag given; clean tree at the tag; tag on the remote.
Heavy job (reads every baseline day's raw positions and rebuilds its stop events): run outside 13:15-15:30 CT on school days.

USAGE: python -I analysis/bell_scored.py --scored-run --code-tag <tag> --archive-index <archived_feeds snapshot>
"""
import argparse, datetime as dt, json, os, platform, sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bell_core as C
import bell_io as IO
import bell_run as R
from bell_config import ARCHIVE_MANIFEST, ARMS, BASELINE, DEP_BIAS_S


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scored-run", action="store_true", required=True)
    ap.add_argument("--code-tag", required=True); ap.add_argument("--archive-index", required=True)
    ap.add_argument("--project", default=os.environ.get("BELL_PROJECT_DIR"), help="folder holding the calendars, archives and instrument-check files (or set BELL_PROJECT_DIR)")
    ap.add_argument("--archives", default=None, help="default: <project>/gtfs_archive_downloads")
    ap.add_argument("--raw-dir", default=os.environ.get("BELL_RAW_DIR"), help="folder of the collector's gps_<date>.csv files (or set BELL_RAW_DIR)")
    ap.add_argument("--metrics", default=None, help="folder of instrument_check_<date>.json (default: <project>/trackB_pilot_metrics)")
    ap.add_argument("--out", default=os.path.join(HERE, "out_scored"))
    a = ap.parse_args()
    a.synthetic = False
    R.guard(a)                                     # exits before any data is read unless every condition holds
    if not a.project or not a.raw_dir:
        sys.exit("set --project and --raw-dir (or BELL_PROJECT_DIR and BELL_RAW_DIR). Nothing scored.")
    a.metrics = a.metrics or os.path.join(a.project, "trackB_pilot_metrics")
    archives = a.archives or os.path.join(a.project, "gtfs_archive_downloads")
    manifest = IO.read_manifest(os.path.join(HERE, ARCHIVE_MANIFEST))
    if manifest is None:
        sys.exit(f"{ARCHIVE_MANIFEST} missing: the archived timetables' md5s must be pinned before the run. Nothing scored.")
    os.makedirs(a.out, exist_ok=True)
    cal_paths = {k: os.path.join(a.project, ARMS[k]["calendar"]) for k in ARMS}
    cal = {k: IO.load_calendar(p) for k, p in cal_paths.items()}
    dates = sorted(set(C.school_days(cal["A"], *BASELINE["A"]).date) | set(C.school_days(cal["B"], *BASELINE["B"]).date))
    index = IO.read_archive_index(a.archive_index)
    vmap, need = IO.version_map(dates, index, archives, manifest)
    if need:
        sys.exit(f"timetable versions not usable: {need}. Nothing scored.")
    feeds, S, T, E, SEEN, POLLS, notes, raw_files = {}, [], [], [], [], {}, {}, {}
    ev_dir = os.path.join(a.out, "events"); mt_dir = os.path.join(a.out, "events_metrics")
    for d in dates:
        v = vmap[d]
        if v["path"] not in feeds:
            feeds[v["path"]] = IO.rse.Feed(v["path"])
        f = feeds[v["path"]]
        seen, polls, own_ids, files = IO.raw_frames(a.raw_dir, d)
        raw_files.update(files)
        if files.get(f"gps_{d}.csv") == "MISSING":
            sys.exit(f"raw positions for {d} missing: nothing scored (a school day's file can't be dropped silently).")
        sched, trips, note = IO.schedule_for(f, d, own_ids)            # date's own file only (pre-outcome note 1)
        m = IO.rebuild_events(a.raw_dir, d, f, ev_dir, mt_dir)
        note["run_day_trips_scheduled_seen"] = None if m is None else m.get("trips_scheduled_seen")
        S.append(sched); T.append(trips); E.append(IO.load_events(ev_dir, d)); SEEN.append(seen); POLLS[d] = polls
        notes[d] = {**note, "version": v["name"], "feed_version": v["feed_version"], "md5": v["md5"]}
        print(f"[{d}] {v['name']} md5 {v['md5'][:8]} | scheduled {note['trips_scheduled']} seen {note['trips_seen']}"
              + (" | FALLBACK" if note["fallback"] else ""), flush=True)
    sched = pd.concat(S, ignore_index=True); trips = pd.concat(T, ignore_index=True)
    events = pd.concat(E, ignore_index=True); seen = pd.concat(SEEN, ignore_index=True)
    capture, anchor, cap_files = IO.load_capture(a.metrics, dates)
    rse_path = os.path.join(os.path.dirname(HERE), "reconstruct_stop_events.py")
    run = {"started": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "code_tag": a.code_tag,
           "commit": R.git("rev-parse", "HEAD"), "osf_timestamp": open(R.TS_PATH, encoding="utf-8").read().strip(),
           "dep_bias_s": DEP_BIAS_S, "versions": notes, "archive_index": {"path": a.archive_index, "md5": IO.md5(a.archive_index)},
           "archive_manifest_md5": IO.md5(os.path.join(HERE, ARCHIVE_MANIFEST)),
           "calendars": {k: {"path": p, "md5": IO.md5(p)} for k, p in cal_paths.items()},
           "raw_files": raw_files, "instrument_check_files": cap_files, "reconstruct_stop_events_md5": IO.md5(rse_path),
           "python": sys.version.split()[0], "platform": platform.platform(), "numpy": np.__version__, "pandas": pd.__version__}
    for key in ("A", "B"):
        res, led = R.run_arm(key, cal[key], sched, trips, events, seen, POLLS, capture, DEP_BIAS_S, anchor)
        res["run"] = run
        json.dump(res, open(os.path.join(a.out, f"BELL02_check_{key}.json"), "w", encoding="utf-8"), indent=1, default=R.jdefault)
        for name, df in led.items():
            df.to_csv(os.path.join(a.out, f"BELL02_{key}_{name}.csv"), index=False)
    print("scored run written to", a.out)


if __name__ == "__main__":
    main()
