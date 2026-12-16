"""bell_io.py -- The Bell Study: load the real inputs into bell_core's tables (scored run only; see bell_run.py's guard).

- Timetable version per service date: pre-outcome note 1 (MBTA archive index; latest feed_start_date on or before the date;
  ties: the later feed_version), with the 50% trips-seen fallback.
- Stop events: rebuilt with reconstruct_stop_events.run_day() against that date's version, into a separate folder so the daily
  files are never overwritten. For run 2 that script carries the dated changes described in amendment R2.
- Raw positions and poll times: the date's collector file plus the next one (trips after midnight).
- Capture bound inputs: section 3.3 route (b) crossings per day, from the instrument check run on the rebuilt events.
"""
import csv, datetime as dt, glob, hashlib, io, json, os, sys, zipfile

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
import reconstruct_stop_events as rse          # tag bell-prereg-v1.0-B4 plus the dated changes of amendment R2

ROUTES = ("1", "52")


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def load_calendar(path):
    d = pd.read_csv(path, dtype=str).fillna("")
    d["school_day"] = d.school_day.astype(int)
    return d


# ------------------------------------------------------------------------------------------------ versions
def read_archive_index(path):
    """MBTA archived_feeds.txt (columns include feed_start_date, feed_end_date, feed_version, archive_url)."""
    # Some archive_note fields hold unquoted line breaks, so the file isn't read as one CSV: each data row starts with two
    # YYYYMMDD dates, and only its first four fields are used.
    import re
    rows = []
    for line in open(path, encoding="utf-8-sig", newline=""):
        if re.match(r"^\d{8},\d{8},", line):
            f = next(csv.reader([line.rstrip("\r\n")]))
            rows.append(f[:4])
    a = pd.DataFrame(rows, columns=["feed_start_date", "feed_end_date", "feed_version", "archive_url"])
    a["name"] = a.archive_url.str.rsplit("/", n=1).str[-1].str.replace(".zip", "", regex=False)
    return a


def version_for(date, index):
    ymd = date.replace("-", "")
    c = index[(index.feed_start_date <= ymd) & (index.feed_end_date >= ymd)]
    if c.empty:
        return None
    # ties on feed_start_date: the later feed_version = the later publication time inside it (e.g. "Fall 2026, 2026-11-13T21:35:28+00:00, version D")
    c = c.assign(_pub=c.feed_version.str.extract(r"(\d{4}-\d{2}-\d{2}T[\d:]+)", expand=False).fillna(c.feed_version))
    c = c.sort_values(["feed_start_date", "_pub", "feed_version"])
    return c.iloc[-1]


def local_zip(name, archive_root, project_gtfs=None):
    p = os.path.join(archive_root, name, f"{name}.zip")
    return p if os.path.exists(p) else None


def read_manifest(path):
    """{name: md5} pinned after download; the scored run refuses an archive whose md5 differs (review 2026-12-14)."""
    if not os.path.exists(path):
        return None
    m = pd.read_csv(path, dtype=str)
    return dict(zip(m.name, m.md5))


def version_map(dates, index, archive_root, manifest=None):
    """{date: {'name', 'path', 'md5'}} and the list of archives still needed (not on disk, or md5 not as pinned)."""
    out, need, cache = {}, set(), {}
    for d in dates:
        v = version_for(d, index)
        if v is None:
            need.add(f"(no archive covers {d})"); continue
        p = local_zip(v["name"], archive_root)
        if p is None:
            need.add(v["name"]); continue
        if p not in cache:
            cache[p] = md5(p)
        if manifest is not None and manifest.get(v["name"]) != cache[p]:
            need.add(f"{v['name']} (md5 {cache[p]} not as pinned in the manifest)"); continue
        out[d] = {"name": v["name"], "feed_version": v["feed_version"], "path": p, "md5": cache[p]}
    return out, sorted(need)


# ------------------------------------------------------------------------------------------------ schedule
def schedule_for(feed, date, raw_trip_ids):
    """(sched, trips, note) for one date under one feed, with the pre-outcome note's 50% trips-seen fallback.
    raw_trip_ids must come from the date's OWN collector file only (as the instrument check's trips-seen count does), never
    the next day's file, so another day's service can't enter the schedule (review 2026-12-14)."""
    ymd = date.replace("-", "")
    active = feed.active(ymd)
    T = feed.trips[feed.trips.service_id.isin(active)]
    seen = set(raw_trip_ids)
    share = len(seen & set(T.index)) / max(1, len(T))
    note = {"trips_scheduled": int(len(T)), "trips_seen": int(len(seen & set(T.index))), "share_seen": share, "fallback": False}
    if share < 0.5:
        sids = set(feed.trips.loc[feed.trips.index.isin(seen), "service_id"])
        T = feed.trips[feed.trips.service_id.isin(sids)]
        note.update({"fallback": True, "service_ids": sorted(sids), "trips_after_fallback": int(len(T))})
    st = feed.st[feed.st.trip_id.isin(T.index)].copy()
    st["sched_arr"] = [rse.sched_epoch(date, x) for x in st.arrival_time]
    st["sched_dep"] = [rse.sched_epoch(date, x) for x in st.departure_time]
    st = st.join(T[["route_id", "direction_id"]], on="trip_id")
    sched = pd.DataFrame({"date": date, "trip_id": st.trip_id, "route_id": st.route_id, "direction_id": st.direction_id,
                          "stop_id": st.stop_id, "stop_seq": st.seq, "sched_arr": st.sched_arr, "sched_dep": st.sched_dep,
                          "checkpoint": st.checkpoint_id.fillna("").astype(str).str.strip() != ""})
    lo, hi = sched.groupby("trip_id").stop_seq.transform("min"), sched.groupby("trip_id").stop_seq.transform("max")
    if sched.duplicated(["trip_id", "stop_id"]).any():      # events are matched by trip and stop: a second visit would be counted twice
        raise ValueError(f"{date}: a trip serves the same stop twice; matching by stop alone would double-count it")
    sched["pos"] = np.where(sched.stop_seq == lo, "first", np.where(sched.stop_seq == hi, "last", "mid"))
    trips = sched.groupby(["date", "trip_id", "route_id"], as_index=False).agg(span0=("sched_dep", "min"), span1=("sched_arr", "max"))
    return sched, trips, note


# ------------------------------------------------------------------------------------------------ raw, events
def raw_frames(raw_dir, date):
    """(seen, polls, own_trip_ids, files) for the service date. seen and polls use the date's collector file plus the next
    day's (trips running after midnight); own_trip_ids come from the date's own file only (for the 50% check and the
    fallback); files lists each file read with its md5, or 'MISSING'."""
    nxt = (dt.date.fromisoformat(date) + dt.timedelta(days=1)).isoformat()
    parts, polls, own, files = [], [], [], {}
    for d in (date, nxt):
        p = os.path.join(raw_dir, f"gps_{d}.csv")
        if not os.path.exists(p):
            files[f"gps_{d}.csv"] = "MISSING"; continue
        files[f"gps_{d}.csv"] = md5(p)
        r = pd.read_csv(p, dtype=str, usecols=lambda c: c in ("poll_utc", "updated_at", "trip_id", "route_id"))
        polls.append(rse_epoch(r.poll_utc.dropna().unique()))
        r = r[r.route_id.isin(ROUTES) & r.trip_id.notna()]
        if d == date:
            own = sorted(set(r.trip_id))
        parts.append(pd.DataFrame({"date": date, "trip_id": r.trip_id.values, "t": rse_epoch(r.updated_at.values)}))
    seen = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame(columns=["date", "trip_id", "t"])
    polls = np.sort(np.concatenate(polls)) if polls else np.array([])
    return seen, polls, own, files


def rse_epoch(values):
    s = pd.to_datetime(pd.Series(values), utc=True, format="ISO8601")
    return ((s - pd.Timestamp("1970-01-01", tz="UTC")) / pd.Timedelta(seconds=1)).values.astype(float)


def rebuild_events(raw_dir, date, feed, out_dir, metrics_dir, amended=False):
    os.makedirs(out_dir, exist_ok=True); os.makedirs(metrics_dir, exist_ok=True)
    m = rse.run_day(os.path.join(raw_dir, f"gps_{date}.csv"), [feed], out_dir, metrics_dir, amended=amended)
    return m


def load_events(out_dir, date):
    p = os.path.join(out_dir, f"stop_events_{date}.csv")
    e = pd.read_csv(p, dtype=str).fillna("")
    conv = lambda col: [np.nan if not x else v for x, v in zip(e[col], rse_epoch([x if x else "1970-01-01T00:00:00+00:00" for x in e[col]]))]
    out = pd.DataFrame({"date": date, "trip_id": e.trip_id, "stop_id": e.stop_id, "method": e.method,
                        "arr": conv("event_arrival"), "dep": conv("event_departure"), "first_sa": conv("first_stopped_at")})
    if "departure_low" in e.columns:                        # amended rules: the two reports the departure lies between
        out["dep_low"], out["dep_high"] = conv("departure_low"), conv("departure_high")
    return out


def position_times(seen):
    """Section 3.4 under GAP_BASIS = "positions": {date: sorted times of every position report}, in place of the poll times."""
    return {d: np.unique(g.t.values.astype(float)) for d, g in seen.groupby("date")}


def short_of_stop(metrics):
    """{(date, trip, stop): (last time seen short of the stop, first time seen ahead of it or None, whether another bus reported on the
    trip)} for trips with no event there."""
    return {(d, r["trip_id"], r["stop_id"]): (r["last_short_epoch"], r["first_ahead_epoch"], r["other_bus"]) for d, m in metrics.items() for r in m["short_of_stop"]}


def load_noaa(path):
    """NOAA daily summaries for station USW00014739, metric units: DATE, PRCP (mm), SNOW (mm)."""
    if not path:
        return None
    w = pd.read_csv(path, dtype=str)
    if "STATION" in w.columns and set(w.STATION) != {"USW00014739"}:
        raise ValueError("not the registered station (USW00014739)")
    return pd.DataFrame({"date": w.DATE.str[:10], "PRCP": pd.to_numeric(w.PRCP, errors="coerce"), "SNOW": pd.to_numeric(w.SNOW, errors="coerce")})


def capture_of(check):
    """(n, missed), {stop: (crossings, captured)} from one day's instrument-check result. (None, ...) if it has no C3 figures."""
    c3 = check.get("C3") or {}; a = check.get("C1_anchor") or {}
    ok = c3.get("n") and c3.get("miss_rate") is not None
    return ((int(c3["n"]), int(round(c3["n"] * c3["miss_rate"]))) if ok else None,
            {s: (int(v.get("crossings", 0)), int(v.get("captured", 0))) for s, v in a.items() if isinstance(v, dict)})


def load_capture(metrics_dir, dates):
    """(capture, anchor, files) from the stored instrument_check_<date>.json (the daily files). Run 2 uses the instrument check run on
    its own rebuilt events instead, and lists these beside it. Read in the scored run only.
    capture {date: (n, missed)}: C3 block (n and miss_rate; missed = round(n * rate)) for the capture bound (note 2).
    anchor {date: {stop: (crossings, captured)}}: C1_anchor block, for the baseline coverage the card shows as context (note 3).
    files {date: md5 | 'MISSING' | 'NO C3'}: every day is listed, none dropped silently (review 2026-12-14)."""
    out, anchor, files = {}, {}, {}
    for d in dates:
        p = os.path.join(metrics_dir, f"instrument_check_{d}.json")
        if not os.path.exists(p):
            files[d] = "MISSING"; continue
        files[d] = md5(p)
        j = json.load(open(p, encoding="utf-8"))
        c, anchor[d] = capture_of(j)
        if c: out[d] = c
        else: files[d] += " (NO C3)"
    return out, anchor, files
