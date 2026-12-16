#!/usr/bin/env python3
"""bell_scored.py -- assemble the real baseline inputs and make the scored BELL_02 run (both arms). This version is run 2: the
complete registered analysis. Run 1 (tag bell-analysis-v1.0, 2026-12-15) lacked registered items and is kept unchanged.

Written per arm: the registered result (E1-E5, M1, S2-S5, sensitivities, monitoring), the mirror pair, the same result under the
two amended stop-event rules (beside the registered one, never instead), the result under the other reading of each of the
two readings amendment R2 fixes, and the monthly instrument re-checks.

Scored run only: there is no synthetic mode here (review 2026-12-14). Refuses to run unless bell_run.guard() passes: OSF
timestamp recorded for B4, R1, the pre-outcome note and the run-2 amendment; code tag given; clean tree at the tag; tag on the remote.
It reads every baseline day's raw positions and rebuilds its stop events, so it takes a while.

If the run stops before both arms are written, nothing in its folder is read or quoted: the folder is renamed "<name>_stopped_<time>",
kept, and logged with the reason, and the run is started again from the beginning at the same tag.

USAGE: python -P analysis/bell_scored.py --scored-run --code-tag <tag> --archive-index <archived_feeds snapshot> --noaa <csv> --lamp <folder>
       (Python with PyMC and ArviZ installed: see requirements.txt)
"""
import argparse, datetime as dt, json, os, platform, shutil, sys

import numpy as np
import pandas as pd
import scipy

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bell_core as C
import bell_io as IO
import bell_monthly as MO
import bell_run as R
from bell_config import ARCHIVE_MANIFEST, ARMS, BASELINE, DEP_BIAS_S, GAP_BASIS, SHORT_AT_DEADLINE


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scored-run", action="store_true", required=True)
    ap.add_argument("--code-tag", required=True); ap.add_argument("--archive-index", required=True)
    ap.add_argument("--project", default=os.environ.get("BELL_PROJECT_DIR"), help="folder holding the calendars, archives and instrument-check files (or set BELL_PROJECT_DIR)")
    ap.add_argument("--archives", default=None, help="default: <project>/gtfs_archive_downloads")
    ap.add_argument("--raw-dir", default=os.environ.get("BELL_RAW_DIR"), help="folder of the collector's gps_<date>.csv files (or set BELL_RAW_DIR)")
    ap.add_argument("--metrics", default=None, help="folder of instrument_check_<date>.json (default: <project>/trackB_pilot_metrics)")
    ap.add_argument("--out", default=os.path.join(HERE, "out_scored_run2"))
    ap.add_argument("--noaa", required=True, help="NOAA daily summaries CSV, station USW00014739, metric units (section 3.1)")
    ap.add_argument("--lamp", required=True, help="folder of the agency-record files (monthly re-checks)")
    a = ap.parse_args()
    a.synthetic = False
    R.guard(a)                                     # exits before any data is read unless every condition holds
    if not a.project or not a.raw_dir:
        sys.exit("set --project and --raw-dir (or BELL_PROJECT_DIR and BELL_RAW_DIR). Nothing scored.")
    try:
        import arviz, pymc                         # section 5.6 names PyMC: checked first, so the run can't stop half-way
    except ImportError:
        sys.exit("PyMC and ArviZ are needed for S5 (pre-registration section 5.6). Nothing scored.")
    want = R.pins(); have = {"pymc": pymc.__version__, "arviz": arviz.__version__}
    if any(want.get(k) != v for k, v in have.items()):
        sys.exit(f"PyMC/ArviZ {have} are not the pinned versions {want} (section 5.6). Nothing scored.")
    if os.path.exists(a.out) and os.listdir(a.out):
        sys.exit(f"{a.out} is not empty: a scored run never overwrites another. Nothing scored.")
    noaa = IO.load_noaa(a.noaa)
    a.metrics = a.metrics or os.path.join(a.project, "trackB_pilot_metrics")
    archives = a.archives or os.path.join(a.project, "gtfs_archive_downloads")
    manifest = IO.read_manifest(os.path.join(HERE, ARCHIVE_MANIFEST))
    if manifest is None:
        sys.exit(f"{ARCHIVE_MANIFEST} missing: the archived timetables' md5s must be pinned before the run. Nothing scored.")
    os.makedirs(a.out, exist_ok=True)
    cal_paths = {k: os.path.join(a.project, ARMS[k]["calendar"]) for k in ARMS}
    cal = {k: IO.load_calendar(p) for k, p in cal_paths.items()}
    dates = sorted(set(C.school_days(cal["A"], *BASELINE["A"]).date) | set(C.school_days(cal["B"], *BASELINE["B"]).date))
    first, last = min(b[0] for b in BASELINE.values()), max(b[1] for b in BASELINE.values())      # every service day, for the instrument checks
    every = [(dt.date.fromisoformat(first) + dt.timedelta(days=i)).isoformat() for i in range((dt.date.fromisoformat(last) - dt.date.fromisoformat(first)).days + 1)]
    index = IO.read_archive_index(a.archive_index)
    vmap, need = IO.version_map(every, index, archives, manifest)
    if need:
        sys.exit(f"timetable versions not usable: {need}. Nothing scored.")
    feeds, S, T, E, SEEN, POLLS, notes, raw_files = {}, [], [], [], [], {}, {}, {}
    ev_dir = os.path.join(a.out, "events"); mt_dir = os.path.join(a.out, "events_metrics")
    ev_am, mt_am, E_am, RM, RM_am = os.path.join(a.out, "events_amended"), os.path.join(a.out, "events_amended_metrics"), [], {}, {}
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
        if m is None:
            sys.exit(f"{d}: the stop events could not be rebuilt. Nothing scored.")
        note["run_day_trips_scheduled_seen"] = m.get("trips_scheduled_seen"); RM[d] = m
        RM_am[d] = IO.rebuild_events(a.raw_dir, d, f, ev_am, mt_am, amended=True); E_am.append(IO.load_events(ev_am, d))
        S.append(sched); T.append(trips); E.append(IO.load_events(ev_dir, d)); SEEN.append(seen); POLLS[d] = polls
        notes[d] = {**note, "version": v["name"], "feed_version": v["feed_version"], "md5": v["md5"]}
        print(f"[{d}] {v['name']} md5 {v['md5'][:8]} | scheduled {note['trips_scheduled']} seen {note['trips_seen']}"
              + (" | FALLBACK" if note["fallback"] else ""), flush=True)
    ic_ev, ic_mt, no_raw = os.path.join(a.out, "events_other_days"), os.path.join(a.out, "events_other_days_metrics"), []; notes_other = {}
    for d in [x for x in every if x not in set(dates)]:                # weekends and days off: for the monthly instrument checks only, never scored
        v = vmap[d]
        if v["path"] not in feeds:
            feeds[v["path"]] = IO.rse.Feed(v["path"])
        p = os.path.join(a.raw_dir, f"gps_{d}.csv"); have_raw = os.path.exists(p)
        raw_files[f"gps_{d}.csv"] = IO.md5(p) if have_raw else "MISSING"; notes_other[d] = {"version": v["name"], "md5": v["md5"]}
        if not have_raw or IO.rebuild_events(a.raw_dir, d, feeds[v["path"]], ic_ev, ic_mt) is None:
            no_raw.append(d)
    sched = pd.concat(S, ignore_index=True); trips = pd.concat(T, ignore_index=True)
    events = pd.concat(E, ignore_index=True); seen = pd.concat(SEEN, ignore_index=True)
    stored, _, cap_files = IO.load_capture(a.metrics, dates)           # the daily files: listed beside, not used
    monthly, checks = {}, {}; ic_all = os.path.join(a.out, "events_all_days"); os.makedirs(ic_all)
    for d in every:
        for folder in (ev_dir, ic_ev):
            p = os.path.join(folder, f"stop_events_{d}.csv")
            if os.path.exists(p): shutil.copyfile(p, os.path.join(ic_all, f"stop_events_{d}.csv"))
    for month in sorted({d[:7] for d in every}):
        ds = [d for d in every if d[:7] == month]; lamp = MO.PIC.load_lamp(a.lamp, ds)
        monthly[month] = MO.recheck(ds, lamp, ic_all, a.raw_dir, daily=checks)
        if not monthly[month]["days_checked"]:
            sys.exit(f"{month}: no day could be checked against the agency record. Nothing scored.")
        if len(ds) < len(MO.month_days(month)): monthly[month]["label"] = f"part of the month: {ds[0]} to {ds[-1]}, the baseline's days"
    json.dump(checks, open(os.path.join(a.out, "instrument_checks.json"), "w", encoding="utf-8"), indent=1, default=R.jdefault)
    got = {d: IO.capture_of(checks[d]) for d in dates if d in checks}
    capture = {d: c for d, (c, _) in got.items() if c}; anchor = {d: x for d, (_, x) in got.items()}
    rse_path = os.path.join(os.path.dirname(HERE), "reconstruct_stop_events.py")
    run = {"started": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "code_tag": a.code_tag,
           "commit": R.git("rev-parse", "HEAD"), "osf_timestamp": open(R.TS_PATH, encoding="utf-8").read().strip(),
           "dep_bias_s": DEP_BIAS_S, "versions": notes, "archive_index": {"path": a.archive_index, "md5": IO.md5(a.archive_index)},
           "archive_manifest_md5": IO.md5(os.path.join(HERE, ARCHIVE_MANIFEST)),
           "calendars": {k: {"path": p, "md5": IO.md5(p)} for k, p in cal_paths.items()},
           "raw_files": raw_files, "capture_source": "the instrument check run on this run's own rebuilt events (instrument_checks.json)",
           "capture_by_day": {d: {"this_run": capture.get(d), "daily_file": stored.get(d)} for d in dates}, "daily_check_files": cap_files,
           "other_days_without_raw_positions": no_raw, "versions_of_other_days": notes_other,
           "agency_files": {d: IO.md5(p) for d in every for p in [os.path.join(a.lamp, f"lamp_bus_events_{d}.parquet")] if os.path.exists(p)}, "reconstruct_stop_events_md5": IO.md5(rse_path),
           "run": 2, "readings": {"SHORT_AT_DEADLINE": SHORT_AT_DEADLINE, "GAP_BASIS": GAP_BASIS}, "noaa_md5": IO.md5(a.noaa),
           "pymc": pymc.__version__, "arviz": arviz.__version__,
           "python": sys.version.split()[0], "platform": platform.platform(), "numpy": np.__version__, "pandas": pd.__version__, "scipy": scipy.__version__}
    events_am = pd.concat(E_am, ignore_index=True); short, short_am = IO.short_of_stop(RM), IO.short_of_stop(RM_am)
    basis = {"polls": POLLS, "positions": IO.position_times(seen)}; other = {"polls": "positions", "positions": "polls", "miss": "missing", "missing": "miss"}
    main_of = lambda r: {k: r[k] for k in R.MAIN}
    for key in ("A", "B"):
        args = (key, cal[key], sched, trips); rest = (capture, DEP_BIAS_S, anchor); P = basis[GAP_BASIS]
        res, led = R.run_arm(*args, events, seen, P, *rest, short=short, short_is=SHORT_AT_DEADLINE)
        res["secondary"] = R.secondary(*args, events, seen, P, led, metrics=RM, noaa=noaa)
        res["mirror"], led_m = R.mirror(*args, events, seen, P, *rest, short=short, short_is=SHORT_AT_DEADLINE)
        am, led_am = R.run_arm(*args, events_am, seen, P, *rest, short=short_am, short_is=SHORT_AT_DEADLINE)
        res["amended_rules"] = {"label": "dated amendment, made after the first run's results were seen; shown beside the registered result",
                                "capture_bound_note": "the bound is the registered events'; a real stop that amended rule (a) loses is not counted in it",
                                **main_of(am), "secondary": R.secondary(*args, events_am, seen, P, led_am, metrics=RM_am, noaa=noaa)}
        o1, _ = R.run_arm(*args, events, seen, P, *rest, short=short, short_is=other[SHORT_AT_DEADLINE])
        o2, _ = R.run_arm(*args, events, seen, basis[other[GAP_BASIS]], *rest, short=short, short_is=SHORT_AT_DEADLINE)
        res["other_readings"] = {"SHORT_AT_DEADLINE=" + other[SHORT_AT_DEADLINE]: main_of(o1), "GAP_BASIS=" + other[GAP_BASIS]: main_of(o2)}
        res["monthly_instrument_rechecks"] = monthly; res["run"] = run
        json.dump(res, open(os.path.join(a.out, f"BELL02_run2_{key}.json"), "w", encoding="utf-8"), indent=1, default=R.jdefault)
        for tag, L in (("", led), ("_mirror", led_m), ("_amended", led_am)):
            for name, df in L.items():
                df.to_csv(os.path.join(a.out, f"BELL02_run2_{key}{tag}_{name}.csv"), index=False)
    print("scored run written to", a.out)


if __name__ == "__main__":
    main()
