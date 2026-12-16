#!/usr/bin/env python3
"""bell_run.py -- The Bell Study: BELL_02 analysis runner (first answer cards, both arms).

BLIND GUARD. Two modes only:
  --synthetic            run every estimand on generated data (tests/synthetic.py). Never touches real files.
  --scored-run           the ONE scored run on the baseline (data assembly in bell_scored.py, which calls guard()). Refuses to
                         start unless analysis/OSF_TIMESTAMP.txt names B4, R1, the pre-outcome note and the run-2 amendment with an ISO time, the
                         code tag is given (--code-tag), the working tree is clean at that tag, and the tag is on the remote.
Any other invocation exits without reading data.

Outputs (scored run): <out>/BELL02_check_<arm>.json (the check file) and per-day ledgers (CSV).
"""
import argparse, datetime as dt, json, os, re, subprocess, sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import bell_core as C
import bell_s5
import bell_secondary as X
from bell_config import ARMS, ARMS_MIRROR, BASELINE, DEP_BIAS_S, GAP_BASIS, SEED, SHORT_AT_DEADLINE

TS_PATH = os.path.join(HERE, "OSF_TIMESTAMP.txt")


def run_arm(key, days_all, sched, trips, events, seen, polls, capture, dep_bias_s=DEP_BIAS_S, anchor=None, short=None, short_is="missing", arm=None):
    """E1-E5, M1, sensitivities and monitoring set-up. short = {(date, trip, stop): last report time} (bell_io.short_of_stop)."""
    arm = arm or ARMS[key]; rng = np.random.default_rng(SEED)
    days = C.school_days(days_all, *BASELINE[key])
    sched_r = sched[sched.route_id == arm["route"]]
    pres = C.Presence(seen, polls)
    ev = C.event_lookup(events)
    sh = {"short": {(d, t): v for (d, t, s), v in (short or {}).items() if s == arm["stop_am"]}, "short_is": short_is}
    out = {"arm": key, "name": arm["name"], "baseline": BASELINE[key], "school_days": int(len(days))}

    slots, outc = C.e1_outcomes(arm, days, sched_r, trips, ev, pres, polls, **sh)
    est = C.e1_estimates(outc, slots, rng)
    out["E1"] = est
    out["E1_days_by_reason"] = {s: {str(w): int(n) for w, n in g.why.value_counts().items()} for s, g in outc.groupby("slot")}
    out["E1_slots"] = [{k: v for k, v in s.items() if k != "members"} for s in slots]
    out["E2"] = C.e2(est)
    out["S_gap"] = C.sgap_verdict(est)
    reg = arm.get("registered_trip")
    trip, why = C.monitored_trip(est, key, int(reg[:2]) * 60 + int(reg[3:]) if reg else None)
    out["monitored_trip"] = {"slot": trip, "why": why}
    out["M1"] = C.m1(arm, days, sched_r, ev, outc, trip, rng=np.random.default_rng(SEED)) if trip else None

    e3 = C.e3(arm, days, sched_r, trips, ev, pres, polls, rng)
    out["E3"] = {k: v for k, v in e3.items() if k != "rows"}
    out["E3_context"] = C.e3_context(arm, days, sched_r, events, polls)
    e4 = C.e4(arm, days, sched_r, trips, ev, pres, polls, rng)
    out["E4"] = {k: v for k, v in e4.items() if k != "rows"}
    out["E5"] = C.e5(arm, days, trips, pres, rng)
    out["not_registered"] = {"label": "exploratory", "lines": ["E1_days_by_reason", "E5.share_if_every_unconfirmed_trip_were_absent", "E5.note", "IMR_first_stops_by_departure"]}

    # capture bound beside every share, over exactly that estimate's included days (pre-outcome note 2): one day set per
    # candidate trip, never the union across trips (review 2026-12-14)
    by_slot = {s["slot"]: C.capture_bound(capture, sorted(set(outc[(outc.slot == s["slot"]) & outc.outcome.isin([0, 1])].date)))
               for s in slots}
    r3, r4 = e3["rows"], e4["rows"]
    out["capture_bound"] = {
        "E1_by_slot": by_slot,
        "E2": {line: (by_slot.get(sl) if sl else None) for line, sl in out["E2"].items()},
        "M1": by_slot.get(trip) if trip else None,
        "E3": C.capture_bound(capture, sorted(set(r3[r3.status.isin(["early", "not_early"])].date)) if len(r3) else []),
        "E4": {t: C.capture_bound(capture, sorted(set(r4[(r4.type == t) & (r4.status == "measured")].date)) if len(r4) else [])
               for t in ("regular", "wednesday", "early_release")},
        "E5": C.capture_bound(capture, list(days.date)),
    }
    # baseline coverage at the arm's school stops, as context on the card (pre-outcome note 3; acceptance is not re-opened)
    if anchor is not None:
        cov = {}
        for st in sorted({arm["stop_am"], arm["stop_pm"]}):
            x = sum(anchor.get(d, {}).get(st, (0, 0))[0] for d in days.date); c = sum(anchor.get(d, {}).get(st, (0, 0))[1] for d in days.date)
            cov[st] = {"crossings": int(x), "captured": int(c), "coverage": c / x if x else None,
                       "days_without_record": [d for d in days.date if st not in anchor.get(d, {})]}
        out["anchor_coverage_context"] = cov

    # sensitivities (section 5.2)
    sens = {}
    _, o2 = C.e1_outcomes(arm, days, sched_r, trips, ev, pres, polls, arrival="first_sa", **sh)
    e_fs = C.e1_estimates(o2, slots, np.random.default_rng(SEED))
    sens["arrival_first_stopped_at"] = {"E1": [{"slot": e["slot"], "p_hat": e["p_hat"], "wilson95": e["wilson95"]} for e in e_fs],
                                        "E2": C.e2(e_fs), "M1": C.m1(arm, days, sched_r, ev, o2, trip, arrival="first_sa", rng=np.random.default_rng(SEED)) if trip else None,
                                        "E3_context": C.e3_context(arm, days, sched_r, events, polls, arrival="first_sa"),
                                        "note": "E3, E4 and E5 use departures and presence only, so the arrival rule doesn't move them; E3's early-share line does move"}
    for w in arm["walk_sens"]:
        _, ow = C.e1_outcomes(arm, days, sched_r, trips, ev, pres, polls, walk=w, **sh)
        ew = C.e1_estimates(ow, slots, np.random.default_rng(SEED))
        e3w = C.e3(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), walk=w)
        e4w = C.e4(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), walk=w)
        sens[f"walk_{w:g}"] = {"E1": [{"slot": e["slot"], "p_hat": e["p_hat"], "wilson95": e["wilson95"]} for e in ew], "E2": C.e2(ew),
                               "M1": C.m1(arm, days, sched_r, ev, ow, trip, walk=w, rng=np.random.default_rng(SEED)) if trip else None,
                               "E3": {k: v for k, v in e3w.items() if k != "rows"}, "E4": {k: v for k, v in e4w.items() if k != "rows"}}
    for p in arm["ready_sens"]:
        e3p = C.e3(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), plus=p)
        e4p = C.e4(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), plus=p)
        sens[f"ready_plus_{p:g}"] = {"E3": {k: v for k, v in e3p.items() if k != "rows"}, "E4": {k: v for k, v in e4p.items() if k != "rows"}}
    e3d = C.e3(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), dep_shift_s=dep_bias_s)
    e4d = C.e4(arm, days, sched_r, trips, ev, pres, polls, np.random.default_rng(SEED), dep_shift_s=dep_bias_s)
    sens["departure_bias_shift"] = {"bias_s": dep_bias_s, "E3": {k: v for k, v in e3d.items() if k != "rows"},
                                    "E4": {k: v for k, v in e4d.items() if k != "rows"}}
    out["sensitivities"] = sens

    # monitoring set-up (section 5.8; pre-outcome note 4)
    mt = next((e for e in est if e["slot"] == trip), None)
    out["CUSUM"] = C.cusum_h(mt["p_hat"]) if mt and mt["p_hat"] is not None else {"defined": False, "why": "no monitored trip"}
    out["IMR"] = C.imr_limits(arm, days, sched_r, events, polls)
    if "pos" in sched_r.columns:
        out["IMR_first_stops_by_departure"] = {"label": "exploratory", **C.imr_limits(arm, days, sched_r, events, polls, first_stop="dep")}

    ledgers = {"E1_outcomes": outc, "E3_rows": e3["rows"], "E4_rows": e4["rows"]}
    return out, ledgers


MAIN = ("E1", "E1_days_by_reason", "E2", "S_gap", "monitored_trip", "M1", "E3", "E3_context", "E4", "E5", "capture_bound")
TYPES = ("regular", "wednesday", "early_release")


def buffer_intervals(key, r4):
    """Section 1.4: the E4 buffer's interval, for each day type with enough days for a buffer."""
    enough = lambda t: int(((r4.type == t) & (r4.status == "measured")).sum()) >= C.SMALL_N
    return {t: X.e4_buffer_interval(r4, t, X.rng_for("buffer" + key + t)) if enough(t) else None for t in TYPES}


def secondary(key, days_all, sched, trips, events, seen, polls, led, metrics=None, noaa=None, s5_fitter=None, arm=None):
    """S2-S5 and the registered reporting items, on the same tables as run_arm. led = run_arm's ledgers."""
    arm = arm or ARMS[key]; days = C.school_days(days_all, *BASELINE[key]); sched_r = sched[sched.route_id == arm["route"]]
    pres = C.Presence(seen, polls); ev = C.event_lookup(events); span = trips.set_index(["date", "trip_id"]); cache = {}

    def status(d, t):
        if (d, t) not in cache:
            cache[d, t] = pres.status(d, t, span.loc[(d, t)].span0, span.loc[(d, t)].span1)
        return cache[d, t]

    P = X.passages(arm, days, sched_r, events); H, left = X.headways(P, status)
    o, r3, r4 = led["E1_outcomes"], led["E3_rows"], led["E4_rows"]
    note = "registered secondary estimand (section 1.5); section 5 gives it no method, so it is labelled exploratory (section 7)"
    out = {"S2": {"label": note, **X.s2(arm, P, H, left, X.rng_for("S2" + key), status)},
           "S3": {"label": note, "by_period": X.s3(P, H, left, X.rng_for("S3" + key))}, "S4": X.s4(P, X.rng_for("S4" + key))}
    Q = X.mid_route(P); Hq, lq = X.headways(Q, status)
    out["S2_S3_S4_without_first_and_last_stops"] = {"label": "exploratory", "S2": X.s2(arm, Q, Hq, lq, X.rng_for("S2m" + key), status),
        "S3": X.s3(Q, Hq, lq, X.rng_for("S3m" + key)), "S4": X.s4(Q, X.rng_for("S4m" + key))}
    out["S5"] = bell_s5.s5(arm, days, sched_r, ev, o, **({"fitter": s5_fitter} if s5_fitter else {}))
    out["E4_buffer_boot95"] = buffer_intervals(key, r4)
    out["E3_context_interval"] = X.e3_context_interval(arm, days, sched_r, events, polls, X.rng_for("context" + key))
    out["E3_context_interval"]["without_first_stops"]["label"] = "exploratory"
    out["E3_certainty"] = X.e3_certainty(arm, days, sched_r, events, r3)
    if out["E3_certainty"]: out["E3_certainty"]["label"] = "exploratory"
    inc = {f"E1 {s}": g[g.outcome.isin([0, 1])].date for s, g in o.groupby("slot")}
    inc["E3"] = r3[r3.status.isin(["early", "not_early"])].date; inc["E4"] = r4[r4.status == "measured"].date
    out["weekday_mix"] = X.weekday_mix(days, inc)
    if metrics is not None:
        out["school_stop_quality"] = X.school_stop_quality(events, days, metrics, (arm["stop_am"], arm["stop_pm"]))
        S = set(zip(sched_r.date, sched_r.trip_id))
        only = [(d, t) for d in days.date if d in metrics for t in metrics[d]["seen_only_at_first_stop"] if (d, t) in S]
        out["buses_moving_against_their_route_near_a_school_stop"] = {"label": "exploratory", "list": [{"date": d, **x} for d in days.date if d in metrics
            for x in metrics[d].get("against_route", []) if (d, x["trip_id"]) in S], "note": "listed, never changed"}
        out["E5_seen_only_at_first_stop"] = {"label": "exploratory", "trips": len(only), "list": only, "note": "counted as operated in E5, as registered"}
    out["weather"] = {"label": "exploratory", **X.weather_flags(days, noaa)}
    return out


def mirror(key, *args, **kw):
    """Section 1.3: the same definitions at the mirror stop pair. Secondary; labelled exploratory (section 7). [IC-17]"""
    arm = {k: v for k, v in {**ARMS[key], **ARMS_MIRROR[key]}.items() if k != "registered_trip"}
    res, led = run_arm(key, *args, arm=arm, **kw)
    days_all, sched, _, events, _, polls = args[:6]; days = C.school_days(days_all, *BASELINE[key]); s = sched[sched.route_id == arm["route"]]
    return {"label": "exploratory", "stop_am": arm["stop_am"], "stop_pm": arm["stop_pm"], **{k: res[k] for k in MAIN if k != "E5"},
            "E4_buffer_boot95": buffer_intervals(key + "mirror", led["E4_rows"]),
            "E3_context_interval": X.e3_context_interval(arm, days, s, events, polls, X.rng_for("context mirror" + key))}, led


RUN1_STARTED = "2026-12-15T00:00"          # run 1 was made on this day; amendment R2 can only have been filed after it
R2_LINE = re.compile(r"^Amendment R2: filed (\d{4}-\d{2}-\d{2}T\d{2}:\d{2})(?::\d{2})?Z, OSF update ([0-9a-f]{24})\s*$", re.M)


def timestamp_ok(path, now=None):
    """OSF_TIMESTAMP.txt must name B4, R1 and the pre-outcome note, and hold amendment R2's own line, exactly:
    'Amendment R2: filed 2026-12-18T15:04:05Z, OSF update <24-character id>', dated after run 1 and not in the future. The first
    filing's time, or the words 'run 2' alone, never pass."""
    if not os.path.exists(path):
        return False
    t = open(path, encoding="utf-8").read(); r = R2_LINE.search(t)
    now = now or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M")
    return ("B4" in t and "R1" in t and re.search(r"pre-outcome note", t, re.I) is not None and r is not None
            and RUN1_STARTED < r.group(1) <= now and t.count(r.group(2)) == 1)


def pins(path=os.path.join(os.path.dirname(HERE), "requirements.txt")):
    """{package: version} for the packages pinned with '==' (section 5.6: the PyMC version is pinned there)."""
    return dict(re.findall(r"^([A-Za-z0-9_-]+)==([0-9.]+)", open(path, encoding="utf-8").read(), re.M))


def git(*args):
    return subprocess.run(["git", "-C", os.path.dirname(HERE), *args], capture_output=True, text=True).stdout.strip()


def guard(a):
    if bool(getattr(a, "synthetic", False)) == bool(getattr(a, "scored_run", False)):
        sys.exit("bell_run: choose exactly one of --synthetic or --scored-run. No data read.")
    if a.scored_run:
        if SHORT_AT_DEADLINE not in ("miss", "missing") or GAP_BASIS not in ("polls", "positions"):
            sys.exit("bell_run: the two readings in bell_config (SHORT_AT_DEADLINE, GAP_BASIS) are not set. No data read.")
        if not timestamp_ok(TS_PATH):
            sys.exit("bell_run: OSF_TIMESTAMP.txt missing or incomplete (it must name B4, R1, the pre-outcome note and the run-2 "
                     "amendment, with an ISO time). The scored run waits for the OSF registration of all four. No data read.")
        if not a.code_tag:
            sys.exit("bell_run: --code-tag is required for the scored run. No data read.")
        dirty = git("status", "--porcelain"); head = git("describe", "--tags", "--exact-match")
        if dirty or head != a.code_tag:
            sys.exit(f"bell_run: working tree must be clean and at tag {a.code_tag} (HEAD tag: {head or 'none'}). No data read.")
        remote = dict(reversed(x.split("\t")) for x in git("ls-remote", "--tags", "origin", f"refs/tags/{a.code_tag}*").splitlines())
        there = remote.get(f"refs/tags/{a.code_tag}^{{}}", remote.get(f"refs/tags/{a.code_tag}"))      # an annotated tag points on to its commit
        if there is None:
            sys.exit(f"bell_run: tag {a.code_tag} is not on the remote; push it before the run. No data read.")
        if there != git("rev-parse", "HEAD"):
            sys.exit(f"bell_run: tag {a.code_tag} on the remote is a different commit from this one. No data read.")


def jdefault(o):
    if isinstance(o, (np.integer,)): return int(o)
    if isinstance(o, (np.floating,)): return float(o)
    if isinstance(o, (np.bool_,)): return bool(o)
    if isinstance(o, pd.DataFrame): return o.to_dict("records")
    return str(o)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthetic", action="store_true"); ap.add_argument("--scored-run", action="store_true")
    ap.add_argument("--code-tag"); ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--project", default=os.environ.get("BELL_PROJECT_DIR"))   # folder holding the school calendars
    a = ap.parse_args()
    guard(a)
    os.makedirs(a.out, exist_ok=True)
    if a.synthetic:
        sys.path.insert(0, os.path.join(HERE, "tests"))
        import synthetic
        data = synthetic.build()
        for key in ("A", "B"):
            res, led = run_arm(key, data["days"][key], data["sched"], data["trips"], data["events"], data["seen"], data["polls"],
                               data["capture"], DEP_BIAS_S, data.get("anchor"))
            json.dump(res, open(os.path.join(a.out, f"SYNTHETIC_check_{key}.json"), "w", encoding="utf-8"), indent=1, default=jdefault)
        print("synthetic run written to", a.out)
        return
    raise SystemExit("scored-run data assembly lives in bell_scored.py (written and reviewed before the run).")


if __name__ == "__main__":
    main()
