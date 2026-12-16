#!/usr/bin/env python3
"""bell_monthly.py -- The Bell Study: the monthly instrument re-checks (pre-registration sections 3.3 and 5.2). Instrument metrics only.

Per calendar month: the capture-vs-lateness odds ratio per 5 minutes with its 95% interval, the miss rate, and the arrival and
departure bias against the agency record. The frozen pilot_instrument_check.py does the matching and the test; this file only sets
the span it pools over, in memory, to the month's days. Its files are never changed or written.

USAGE: python -P analysis/bell_monthly.py --project <folder> --month 2026-11 [--events DIR] [--raw DIR] [--lamp DIR] [--out FILE]
"""
import argparse, calendar, datetime as dt, json, os, sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import pilot_instrument_check as PIC


def month_days(month):
    y, m = (int(x) for x in month.split("-"))
    return [dt.date(y, m, k).isoformat() for k in range(1, calendar.monthrange(y, m)[1] + 1)]


def recheck(days, lamp, events, raw, daily=None):
    """Pooled over `days`. Days with no agency record or no events file are listed, never dropped silently.
    daily: a dict to fill with each day's own instrument-check result (the capture bound and school-stop coverage come from it)."""
    PIC.EVENTS, PIC.RAW = events, raw
    PIC.PILOT_START, PIC.PILOT_END = days[0], days[-1]
    PIC.POOL.clear(); PIC.POOL_ARR.clear(); PIC.POOL_DEP.clear()
    used, lacking, n_match, n_gross = [], [], 0, 0
    for d in days:
        if not os.path.exists(os.path.join(events, f"stop_events_{d}.csv")) or lamp is None or lamp[lamp.service_date == d].empty:
            lacking.append(d); continue
        r = PIC.check_day(d, lamp, lambda sd: set(), lambda sd, trips: {})
        if daily is not None: daily[d] = r
        used.append(d); c2 = r.get("C2") or {}; n_match += c2.get("n", 0); n_gross += c2.get("matching_errors", 0)
    out = {"days_checked": len(used), "first": used[0] if used else None, "last": used[-1] if used else None, "days_without_record": lacking}
    if not used:
        return out
    P = pd.DataFrame(PIC.POOL, columns=["dev", "cap"]); out["capture_vs_lateness"] = PIC.c3_test(P.dev, P.cap)
    for name, v in (("arrival", PIC.POOL_ARR), ("departure", PIC.POOL_DEP)):
        v = np.asarray(v, float)
        out[name] = {"n": int(len(v)), "bias_min": float(v.mean()) if len(v) else None, "sd_min": float(v.std(ddof=1)) if len(v) > 1 else None}
    out["matching_errors"] = {"n": int(n_gross), "of": int(n_match)}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True); ap.add_argument("--month", nargs="+", required=True)
    ap.add_argument("--events", default=PIC.EVENTS); ap.add_argument("--raw", default=PIC.RAW)
    ap.add_argument("--lamp", required=True); ap.add_argument("--out")
    a = ap.parse_args(); res = {}
    for m in a.month:
        days = month_days(m); res[m] = recheck(days, PIC.load_lamp(a.lamp, days), a.events, a.raw)
    txt = json.dumps(res, indent=1)
    if a.out:
        open(a.out, "w", encoding="utf-8").write(txt)
    print(txt)


if __name__ == "__main__":
    main()
