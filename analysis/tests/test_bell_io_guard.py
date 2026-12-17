"""test_bell_io_guard.py -- the blind guard, the timetable-version rule and the 50% trips-seen fallback (no real outcome data)."""
import os, subprocess, sys, types
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__)); AN = os.path.dirname(HERE)
sys.path.insert(0, AN)
import bell_io as IO

FAIL = []
def check(name, cond, info=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{info}]" if info else ""))
    if not cond: FAIL.append(name)


def run(*args):
    r = subprocess.run([sys.executable, os.path.join(AN, "bell_run.py"), *args], capture_output=True, text=True)
    return r.returncode, (r.stdout + r.stderr).strip()


# guard (in-process, against a temporary timestamp path, so the test still passes once the real file is committed)
import tempfile, types as _t
import bell_run as R
R.SHORT_AT_DEADLINE, R.GAP_BASIS = "miss", "positions"      # the readings have their own test (test_run2.py)
def refuses(**kw):
    a = _t.SimpleNamespace(synthetic=False, scored_run=False, code_tag=None); a.__dict__.update(kw)
    try:
        R.guard(a); return None
    except SystemExit as e:
        return str(e)
code, msg = run()
check("guard: no mode -> refuses, reads nothing", code != 0 and "No data read" in msg, msg[:90])
code, msg = run("--synthetic", "--scored-run")
check("guard: both modes -> refuses", code != 0 and "No data read" in msg)
real_ts = R.TS_PATH; tmp = tempfile.mkdtemp()
R.TS_PATH = os.path.join(tmp, "none.txt")
m = refuses(scored_run=True, code_tag="x")
check("guard: no timestamp file -> refuses", m is not None and "OSF_TIMESTAMP" in m, (m or "")[:80])
R.TS_PATH = os.path.join(tmp, "b4only.txt"); open(R.TS_PATH, "w").write("B4 filed 2026-12-14 16:00 CT")
m = refuses(scored_run=True, code_tag="x")
check("guard: timestamp naming B4 only -> refuses", m is not None and "OSF_TIMESTAMP" in m)
R.TS_PATH = os.path.join(tmp, "full.txt")
open(R.TS_PATH, "w").write("OSF https://osf.io/wst5p: B4, R1, the pre-outcome note 2026-12-14T21:47:15Z\nAmendment R2: filed 2026-12-15T23:00:00Z, OSF update 0123456789abcdef01234567\n")
check("timestamp_ok: B4, R1, the pre-outcome note and amendment R2's own filing line", R.timestamp_ok(R.TS_PATH))
m = refuses(scored_run=True)
check("guard: full timestamp but no code tag -> refuses", m is not None and "--code-tag" in m)
m = refuses(scored_run=True, code_tag="no-such-tag-xyz")
check("guard: full timestamp, tree not clean / not at the tag -> refuses", m is not None and "No data read" in m, (m or "")[:90])
R.TS_PATH = real_ts
r = subprocess.run([sys.executable, os.path.join(AN, "bell_scored.py"), "--synthetic", "--archive-index", "x", "--code-tag", "x"],
                   capture_output=True, text=True)
check("bell_scored.py has no synthetic mode (refuses --synthetic before reading anything)", r.returncode != 0 and "usage" in (r.stderr or "").lower())
r = subprocess.run([sys.executable, os.path.join(AN, "bell_scored.py"), "--scored-run", "--archive-index", "x", "--code-tag", "x", "--noaa", "x", "--lamp", "x"],
                   capture_output=True, text=True)
check("bell_scored.py --scored-run without the timestamp/tag -> guard refuses", r.returncode != 0 and "No data read" in (r.stdout + r.stderr))

# version rule (pre-outcome note 1)
idx = pd.DataFrame({"feed_start_date": ["20261020", "20261106", "20261106", "20261112"],
                    "feed_end_date":   ["20261212", "20261111", "20261111", "20261212"],
                    "feed_version": ["Fall, 2026-10-20T10:00:00+00:00, version D", "Fall, 2026-11-05T09:00:00+00:00, version D", "Fall, 2026-11-06T08:00:00+00:00, version A", "Fall, 2026-11-12T10:00:00+00:00, version D"],
                    "archive_url": ["x/20261020.zip", "x/20261106.zip", "x/20261106b.zip", "x/20261112.zip"]})
idx["name"] = idx.archive_url.str.rsplit("/", n=1).str[-1].str.replace(".zip", "", regex=False)
check("version: 11-05 -> the only covering version", IO.version_for("2026-11-05", idx)["name"] == "20261020")
check("version: 11-06 -> latest start; tie broken by the later feed_version", IO.version_for("2026-11-06", idx)["name"] == "20261106b")
check("version: 11-12 -> the version starting that day", IO.version_for("2026-11-12", idx)["name"] == "20261112")
check("version: no cover -> None", IO.version_for("2027-01-01", idx) is None)

# archive index with a broken note (unquoted line break) is still read row by row
import tempfile
p = os.path.join(tempfile.mkdtemp(), "archived_feeds.txt")
open(p, "w", encoding="utf-8").write("feed_start_date,feed_end_date,feed_version,archive_url,archive_note\n"
    '20261106,20261111,"Fall 2026, 2026-11-13T21:35:28+00:00, version D",https://cdn.mbtace.com/archive/20261106.zip,\n'
    '20240809,20240810,"Summer 2024, 2024-08-09T00:00:00+00:00, version D",https://cdn.mbtace.com/archive/20240809.zip,note line one\n'
    '* a markdown bullet, with commas, 20261106\n'
    '20261103,20261105,"Fall 2026, 2026-11-10T20:23:51+00:00, version D",https://cdn.mbtace.com/archive/20261103.zip,\n')
ix = IO.read_archive_index(p)
check("archive index: 3 rows, note line ignored, names parsed", list(ix.name) == ["20261106", "20240809", "20261103"], str(list(ix.name)))
check("archive index: 11-04 -> 20261103", IO.version_for("2026-11-04", ix)["name"] == "20261103")

# 50% trips-seen fallback
trips = pd.DataFrame({"trip_id": ["t1", "t2", "t3", "u1", "u2"], "service_id": ["S", "S", "S", "U", "U"],
                      "route_id": "1", "direction_id": "0", "shape_id": "x"}).set_index("trip_id")
st = pd.DataFrame({"trip_id": ["t1", "t2", "t3", "u1", "u2"], "arrival_time": "07:00:00", "departure_time": "07:00:00",
                   "stop_id": "102", "stop_sequence": "1", "checkpoint_id": ""}); st["seq"] = 1
feed = types.SimpleNamespace(trips=trips, st=st, active=lambda ymd: {"S"})
s, t, note = IO.schedule_for(feed, "2026-11-06", ["u1"])
check("fallback: 0 of 3 seen (< 50%) -> schedule = the observed trips' service (U, incl. unobserved u2)",
      note["fallback"] and sorted(t.trip_id) == ["u1", "u2"], str(note))
s, t, note = IO.schedule_for(feed, "2026-11-06", ["t1", "t2"])
check("no fallback: 2 of 3 seen -> the active service", (not note["fallback"]) and sorted(t.trip_id) == ["t1", "t2", "t3"])
twice = types.SimpleNamespace(trips=trips, st=pd.concat([st, st.assign(stop_sequence="9", seq=9)]), active=lambda ymd: {"S"})
try: IO.schedule_for(twice, "2026-11-06", ["t1", "t2"]); stopped = False
except ValueError as e: stopped = "twice" in str(e)
check("a trip that serves the same stop twice stops the run", stopped)
print(f"\n{len(FAIL)} failed" if FAIL else "\nall checks passed")
sys.exit(1 if FAIL else 0)
