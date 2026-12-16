"""bell_core.py -- The Bell Study: estimands E1-E5, M1, sensitivities, capture bound and monitoring set-up for BELL_02.

Pure functions on tables. No file I/O here (that is bell_io.py), so every rule can be tested on synthetic data.
Spec: frozen pre-registration (2026-10-21) sections 1.4, 3.4, 4, 5.1-5.3, 5.8; amendment R1; pre-outcome note (2026-12-09).
Implementation choices the registered text leaves open are tagged [IC-n] and listed in IMPLEMENTATION_NOTES.md.

Table contracts (epoch seconds, UTC-based, for every time):
  days    : date, weekday, school_day (int), dismissal ("HH:MM" or ""), first_bell ("HH:MM")
  sched   : date, trip_id, route_id, direction_id, stop_id, stop_seq (int), sched_arr, sched_dep
  trips   : date, trip_id, route_id, span0, span1          (one row per scheduled trip: first scheduled time, last)
  events  : date, trip_id, stop_id, method, arr, dep, first_sa   (method: stopped_at | interpolated | missing)
  seen    : date, trip_id, t                              (raw position report times, one row per report)
  polls   : {date: sorted np.array of poll times covering that service day, incl. after midnight}
  capture : {date: (n_crossings, n_missed)}               (section 3.3 route (b) crossings, both routes pooled)
"""
import datetime as dt
import math
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

from bell_config import (ABSENT_PAD_S, B_BOOT, CUSUM_ARL0, CUSUM_P0_CAP, CUSUM_SHIFT, CUSUM_SIM_RUNS, CUSUM_SIM_TOL,
                         CUSUM_STATES, EARLY_MIN, FLAG_PCT, GAP_EXCLUDE_S, ONTIME, P_LINES, POOL_MOVE_MIN, SEED, SMALL_N)

ET = ZoneInfo("America/New_York")
Z = 1.959963984540054


# ------------------------------------------------------------------------------------------------ time helpers
def clock(date, hm, plus_min=0.0):
    """Epoch seconds of wall-clock time hm ('HH:MM') on date ('YYYY-MM-DD'), Eastern, plus plus_min minutes."""
    h, m = (int(x) for x in hm.split(":"))
    d = dt.datetime.combine(dt.date.fromisoformat(date), dt.time(h, m), tzinfo=ET)
    return d.timestamp() + plus_min * 60.0


def hm_of(ep):
    return dt.datetime.fromtimestamp(ep, tz=ET).strftime("%H:%M")


def minutes_of_day(ep):
    d = dt.datetime.fromtimestamp(ep, tz=ET)
    return d.hour * 60 + d.minute + d.second / 60.0


# ------------------------------------------------------------------------------------------------ collector gaps
def window_gap(polls, w0, w1, limit=GAP_EXCLUDE_S):
    """(excluded, longest gap s) for window [w0, w1]: a gap between consecutive polls longer than `limit` that overlaps the
    window excludes it (section 3.4). No poll before the window start or after its end counts as a gap reaching that edge."""
    p = np.asarray(polls, dtype=float)
    before = p[p <= w0]; after = p[p >= w1]; inside = p[(p > w0) & (p < w1)]
    seq = np.r_[before[-1] if len(before) else -np.inf, inside, after[0] if len(after) else np.inf]
    gaps = np.diff(seq)
    longest = float(np.max(gaps)) if len(gaps) else float("inf")
    return bool(longest > limit), longest


# ------------------------------------------------------------------------------------------------ trip status
class Presence:
    """Answers 'was trip t observed anywhere on the route within [a, b]?' and 'is trip t confirmed absent?'."""

    def __init__(self, seen, polls):
        self.by = {k: np.sort(g.t.values.astype(float)) for k, g in seen.groupby(["date", "trip_id"])}
        self.polls = polls

    def observed(self, date, trip, a, b):
        t = self.by.get((date, trip))
        if t is None:
            return False
        i = np.searchsorted(t, a)
        return i < len(t) and t[i] <= b

    def status(self, date, trip, span0, span1):
        """'operated' | 'absent' (no position within span +/- 30 min and no collector gap > 10 min there) | 'unconfirmed'."""
        a, b = span0 - ABSENT_PAD_S, span1 + ABSENT_PAD_S
        if self.observed(date, trip, a, b):
            return "operated"
        excluded, _ = window_gap(self.polls.get(date, np.array([])), a, b)
        return "unconfirmed" if excluded else "absent"


def event_lookup(events):
    ok = events[events.method.isin(["stopped_at", "interpolated"])]
    return {(r.date, r.trip_id, r.stop_id): r for r in ok.itertuples(index=False)}


def arrival_of(e, arrival="arr"):
    """Arrival time of an event under the chosen rule. The first-STOPPED_AT sensitivity (section 5.2) changes rule 1 only: an
    interpolated passage has no first-STOPPED_AT time, and its interpolated time (rule 2) still applies (review 2026-12-14)."""
    if e is None:
        return None
    v = getattr(e, arrival)
    if pd.isna(v) and arrival != "arr":
        v = e.arr
    return None if pd.isna(v) else float(v)


# ------------------------------------------------------------------------------------------------ intervals
def wilson(k, n):
    if n == 0:
        return (None, None)
    p = k / n; den = 1 + Z * Z / n
    c = (p + Z * Z / (2 * n)) / den; h = Z * math.sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / den
    return (max(0.0, c - h), min(1.0, c + h))


def boot_ratio(groups, rng, B=B_BOOT):
    """Percentile 95% interval of sum(k)/sum(n), resampling the groups (weeks or days) with replacement."""
    g = np.asarray(groups, dtype=float)
    if len(g) == 0 or g[:, 1].sum() == 0:
        return (None, None)
    idx = rng.integers(0, len(g), size=(B, len(g)))
    k = g[idx, 0].sum(axis=1); n = g[idx, 1].sum(axis=1)
    r = np.where(n > 0, k / np.where(n > 0, n, 1), np.nan)
    r = r[~np.isnan(r)]
    return (float(np.percentile(r, 2.5)), float(np.percentile(r, 97.5)))


def boot_quantile(x, q, rng, B=B_BOOT):
    x = np.asarray(x, dtype=float)
    if len(x) == 0:
        return (None, None)
    idx = rng.integers(0, len(x), size=(B, len(x)))
    v = np.percentile(x[idx], q, axis=1)
    return (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5)))


def boot_mean(x, rng, B=B_BOOT):
    x = np.asarray(x, dtype=float)
    if len(x) == 0:
        return (None, None)
    idx = rng.integers(0, len(x), size=(B, len(x)))
    v = x[idx].mean(axis=1)
    return (float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5)))


def iso_week(date):
    y, w, _ = dt.date.fromisoformat(date).isocalendar()
    return f"{y}-W{w:02d}"


# ------------------------------------------------------------------------------------------------ day helpers
def school_days(days, start, end):
    d = days[(days.school_day.astype(int) == 1) & (days.date >= start) & (days.date <= end)]
    return d.sort_values("date").reset_index(drop=True)


def day_type(arm, row):
    """'regular' | 'wednesday' | 'early_release' | 'unknown' (section 1.4 E4: set by the day's dismissal time) [IC-1]."""
    dis = str(row.dismissal or "")
    if len(dis) != 5 or dis[2] != ":" or not (dis[:2] + dis[3:]).isdigit():      # blank, or still "TBD" in the calendar
        return "unknown"
    if dis == arm["regular_dismissal"]:
        return "regular"
    if row.weekday == "Wed" and dis == arm["wed_dismissal"]:
        return "wednesday"
    return "early_release"


def ready_time(arm, row, walk, plus=0.0):
    return clock(row.date, row.dismissal, walk + plus)


def deadline(arm, row, walk):
    return clock(row.date, row.first_bell, -walk)


def pm_departures(sched, date, stop):
    s = sched[(sched.date == date) & (sched.stop_id == stop)].sort_values("sched_dep")
    return s


def pm_window(arm, row, sched, walk=None):
    """Section 3.4 dismissal window [w0, w1] for the day (registered walk)."""
    walk = arm["walk"] if walk is None else walk
    if arm["e3_mode"] == "window":
        typ = day_type(arm, row)
        w = arm["pm_window_regular"] if typ == "regular" else arm["pm_window_early"]
        return clock(row.date, w[0]), clock(row.date, w[1])
    R = ready_time(arm, row, walk)
    deps = pm_departures(sched, row.date, arm["stop_pm"])
    after = deps[deps.sched_dep >= R].sched_dep.values          # [IC-2] "after the ready time" includes a departure at it
    second = after[1] if len(after) >= 2 else (after[-1] if len(after) else R)
    return R - 5 * 60, second + 30 * 60


# ------------------------------------------------------------------------------------------------ E1 slots
def assign_slots(cands):
    """Group candidate trips across dates by scheduled time at the stop: a date's trip joins the slot whose reference time
    is within 2 min (section 1.4 pooling rule, applied across timetable versions) [IC-3]. cands: rows date, trip_id, t_min."""
    slots = []   # list of dicts: ref, members
    for date, g in cands.sort_values(["date", "t_min"]).groupby("date", sort=True):
        used = set()
        for r in g.itertuples(index=False):
            best, bd = None, None
            for i, s in enumerate(slots):
                d = abs(r.t_min - s["ref"])
                if d <= POOL_MOVE_MIN and i not in used and (bd is None or d < bd):
                    best, bd = i, d
            if best is None:
                slots.append({"ref": r.t_min, "members": []}); best = len(slots) - 1
            used.add(best)
            slots[best]["members"].append((date, r.trip_id, r.t_min))
    out = []
    for s in slots:
        ts = [m[2] for m in s["members"]]
        m = int(round(s["ref"]))                                   # label from the rounded reference minute (review 2026-12-14)
        lab = f"{m // 60:02d}:{m % 60:02d}"
        while lab in {o["slot"] for o in out}:                     # two slots never share a label (outcomes are matched by label)
            lab += "+"
        out.append({"slot": lab, "ref_min": s["ref"],
                    "min_min": min(ts), "max_min": max(ts), "members": s["members"]})
    return sorted(out, key=lambda s: s["ref_min"])


def e1_outcomes(arm, days, sched, trips, ev, pres, polls, walk=None, arrival="arr", short=None, short_is="missing"):
    """Per (slot, date): outcome 1 / 0 / 'missing' / 'window_excluded', with the reason. Candidates are fixed by the
    registered deadline (bell - registered walk); a walk sensitivity moves only the success deadline [IC-4].
    short: {(date, trip): (last time seen short of the stop, first time seen ahead of it or None, another bus on the trip)} for trips
    with no event there. One seen short of the stop at or after the success deadline had not reached it by then, and counts as
    short_is says ("miss" or "missing") [IC-16], unless another bus also reported on the trip and may have made it. The other no-event
    cases stay missing; the reason says what was seen."""
    short = short or {}
    walk = arm["walk"] if walk is None else walk
    stop = arm["stop_am"]
    rows = []
    for d in days.itertuples(index=False):
        lo = clock(d.date, arm["cand_from"]); hi = deadline(arm, d, arm["walk"])
        s = sched[(sched.date == d.date) & (sched.stop_id == stop) & (sched.sched_arr >= lo) & (sched.sched_arr <= hi)]
        for r in s.itertuples(index=False):
            rows.append({"date": d.date, "trip_id": r.trip_id, "t_min": minutes_of_day(r.sched_arr), "sched_arr": r.sched_arr})
    cands = pd.DataFrame(rows, columns=["date", "trip_id", "t_min", "sched_arr"])
    slots = assign_slots(cands) if len(cands) else []
    span = trips.set_index(["date", "trip_id"])
    out = []
    for s in slots:
        for date, trip, _ in s["members"]:
            d = days[days.date == date].iloc[0]
            w0, w1 = clock(date, arm["am_window"][0]), clock(date, arm["am_window"][1])
            excl, _ = window_gap(polls.get(date, np.array([])), w0, w1)
            if excl:
                out.append({"slot": s["slot"], "date": date, "trip_id": trip, "outcome": "window_excluded", "why": "collector gap > 10 min in morning window"})
                continue
            a_t = arrival_of(ev.get((date, trip, stop)), arrival)
            if a_t is not None:
                ok = a_t <= deadline(arm, d, walk)
                out.append({"slot": s["slot"], "date": date, "trip_id": trip, "outcome": int(ok), "why": "arrived" if ok else "arrived after deadline",
                            "arr": a_t})
                continue
            sp = span.loc[(date, trip)]
            st = pres.status(date, trip, sp.span0, sp.span1)
            if st == "absent":
                out.append({"slot": s["slot"], "date": date, "trip_id": trip, "outcome": 0, "why": "trip absent (confirmed)"})
            elif (date, trip) in short and short[date, trip][2]:
                out.append({"slot": s["slot"], "date": date, "trip_id": trip, "outcome": "missing", "why": "no event at stop; more than one bus reported on the trip"})
            elif (date, trip) in short and short[date, trip][0] >= deadline(arm, d, walk):
                out.append({"slot": s["slot"], "date": date, "trip_id": trip, "outcome": 0 if short_is == "miss" else "missing",
                            "why": "seen short of the stop at or after the deadline"})
            elif (date, trip) in short:
                ahead = short[date, trip][1]
                out.append({"slot": s["slot"], "date": date, "trip_id": trip, "outcome": "missing", "why":
                            "last seen more than 40 m short before the deadline; no arrival recorded" if ahead is None else
                            "no event at stop, but seen past it by the deadline" if ahead <= deadline(arm, d, walk) else
                            "no event at stop; reports either side of the deadline too far apart"})
            else:
                # operated but no event at the stop, or unconfirmed -> missing, not a miss [IC-5]
                out.append({"slot": s["slot"], "date": date, "trip_id": trip, "outcome": "missing",
                            "why": "no event at stop (trip seen)" if st == "operated" else "absence not confirmable (collector gap)"})
    return slots, pd.DataFrame(out, columns=["slot", "date", "trip_id", "outcome", "why", "arr"])


def e1_estimates(outc, slots, rng):
    res = []
    for s in slots:
        o = outc[outc.slot == s["slot"]]
        inc = o[o.outcome.isin([0, 1])]
        k = int((inc.outcome == 1).sum()); n = int(len(inc))
        miss_days = int((o.outcome == "missing").sum()); excl = int((o.outcome == "window_excluded").sum())
        weeks = {}
        for r in o.itertuples(index=False):
            w = weeks.setdefault(iso_week(r.date), [0, 0])
            if r.outcome in (0, 1):
                w[0] += int(r.outcome == 1); w[1] += 1
        lo, hi = wilson(k, n)
        blo, bhi = boot_ratio(list(weeks.values()), rng)
        m = miss_days + excl                          # section 5.1 S-gap: trip missing + morning window excluded
        pL = k / (n + m) if n + m else None; pU = (k + m) / (n + m) if n + m else None
        miss_pct = 100.0 * miss_days / (n + miss_days) if n + miss_days else 0.0
        res.append({"slot": s["slot"], "ref_min": s["ref_min"], "sched_time_range": [s["min_min"], s["max_min"]],
                    "k": k, "n": n, "p_hat": k / n if n else None, "wilson95": [lo, hi], "week_block_boot95": [blo, bhi],
                    "missing_days": miss_days, "window_excluded_days": excl, "missing_pct": miss_pct,
                    "flag_missing_gt_3pct": miss_pct > FLAG_PCT, "p_L": pL, "p_U": pU})
    return res


def e2(est, key="p_hat"):
    """Latest candidate with p >= 0.95 and latest with p >= 0.80 (section 1.4)."""
    out = {}
    for line, lab in zip(P_LINES, ("19_in_20", "4_in_5")):
        ok = [e for e in est if e[key] is not None and e[key] >= line]
        out[lab] = max(ok, key=lambda e: e["ref_min"])["slot"] if ok else None
    return out


def sgap_verdict(est):
    """Section 5.1: gaps don't change the answer iff every p_L and p_U is inside its p-hat's Wilson interval and E2 is the
    same at both bounds [IC-6: 'every candidate trip']."""
    inside = all(e["p_L"] is not None and e["wilson95"][0] is not None and e["wilson95"][0] <= e["p_L"] <= e["wilson95"][1]
                 and e["wilson95"][0] <= e["p_U"] <= e["wilson95"][1] for e in est if e["n"] > 0)
    base, lo, hi = e2(est), e2(est, "p_L"), e2(est, "p_U")
    same = base == lo == hi
    return {"bounds_inside_intervals": inside, "e2_unchanged": same, "e2_at_p_L": lo, "e2_at_p_U": hi,
            "card_says": "gaps don't change the answer" if inside and same else "the answer depends on the missing days"}


def monitored_trip(est, arm_key, reg_min=None):
    """Pre-outcome note 4(a): Arm A follows E2's 19-in-20 trip, else the 4-in-5 trip, else the highest p-hat (ties: earlier).
    Arm B: the single registered trip (the 07:22 in the fall rating) [IC-7: Arm B = its one candidate slot]."""
    usable = [e for e in est if e["p_hat"] is not None]
    if not usable:
        return None, "no candidate trip has included days"
    if reg_min is not None:
        e = min(usable, key=lambda e: abs(e["ref_min"] - reg_min))
        if abs(e["ref_min"] - reg_min) <= POOL_MOVE_MIN:
            return e["slot"], "Arm B's registered morning trip"
        return None, "registered trip not found within 2 min"
    l = e2(est)
    if l["19_in_20"]:
        return l["19_in_20"], "E2 planning trip (19 in 20)"
    if l["4_in_5"]:
        return l["4_in_5"], "no trip meets 19 in 20; E2's second line (4 in 5)"
    best = max(usable, key=lambda e: (e["p_hat"], -e["ref_min"]))
    return best["slot"], "no trip meets 4 in 5; highest p-hat (ties: earlier trip)"


# ------------------------------------------------------------------------------------------------ M1
def m1(arm, days, sched, ev, outc, slot, walk=None, arrival="arr", rng=None):
    """Minutes late to the bell on days the planning trip misses, using the first actual arrival at the stop among the
    planning trip and every trip scheduled after it that day [IC-8]. Pre-outcome note 5 for fewer than 20 misses."""
    walk = arm["walk"] if walk is None else walk
    stop = arm["stop_am"]
    o = outc[(outc.slot == slot) & outc.outcome.isin([0, 1])]
    late, unknown = [], []
    for r in o[o.outcome == 0].itertuples(index=False):
        d = days[days.date == r.date].iloc[0]
        p_sched = sched[(sched.date == r.date) & (sched.stop_id == stop) & (sched.trip_id == r.trip_id)].sched_arr
        t0 = float(p_sched.iloc[0]) if len(p_sched) else -np.inf
        later = sched[(sched.date == r.date) & (sched.stop_id == stop) & (sched.sched_arr >= t0)]
        arrs = []
        for t in later.trip_id:
            a_t = arrival_of(ev.get((r.date, t, stop)), arrival)
            if a_t is not None:
                arrs.append(a_t)
        if arrs:
            raw = (min(arrs) + walk * 60 - clock(r.date, d.first_bell)) / 60.0
            late.append({"date": r.date, "min_late": max(0.0, raw), "raw_min": raw})   # [IC-8] <= 0: the next bus still makes the bell
        else:
            unknown.append(r.date)
    n_days = int(len(o)); vals = [x["min_late"] for x in late]; n_miss = int((o.outcome == 0).sum())
    res = {"slot": slot, "school_days": n_days, "misses": n_miss, "late_list": late,
           "misses_without_later_arrival": unknown}
    if n_miss == 0:
        res["report"] = f"no miss in {n_days} school days"
    elif n_miss < SMALL_N:                                   # pre-outcome note 5 counts misses (review 2026-12-14)
        res["report"] = "listed (fewer than 20 misses)"
        res["median"] = float(np.median(vals)) if vals else None
        res["range"] = [float(min(vals)), float(max(vals))] if vals else None
    else:
        rng = np.random.default_rng(SEED) if rng is None else rng
        res["report"] = "mean and 95th percentile"
        res["mean"] = float(np.mean(vals)) if vals else None; res["p95"] = float(np.percentile(vals, 95)) if vals else None
        res["mean_boot95"] = list(boot_mean(vals, rng)); res["p95_boot95"] = list(boot_quantile(vals, 95, rng))   # section 1.4: every estimate with a 95% interval
    return res


# ------------------------------------------------------------------------------------------------ E3, E4
def dismissal_trips(arm, row, sched, walk=None, plus=0.0):
    walk = arm["walk"] if walk is None else walk
    R = ready_time(arm, row, walk, plus)
    deps = pm_departures(sched, row.date, arm["stop_pm"])
    if arm["e3_mode"] == "window":
        end = arm["e3_end_regular"] if day_type(arm, row) == "regular" else arm["e3_end_early"]
        return deps[(deps.sched_dep >= R) & (deps.sched_dep <= clock(row.date, end))]
    return deps[deps.sched_dep >= R].head(2)


def stop_status(date, trip, stop, ev, pres, span):
    e = ev.get((date, trip, stop))
    if e is not None and not pd.isna(e.dep):
        return "observed", e
    sp = span.loc[(date, trip)]
    st = pres.status(date, trip, sp.span0, sp.span1)
    return ("absent" if st == "absent" else "missing"), None


def e3(arm, days, sched, trips, ev, pres, polls, rng, walk=None, plus=0.0, dep_shift_s=0.0):
    span = trips.set_index(["date", "trip_id"])
    per_day, rows = [], []
    for d in days.itertuples(index=False):
        if day_type(arm, d) == "unknown":
            rows.append({"date": d.date, "status": "no_dismissal_time"}); continue      # listed, section 3.4
        w0, w1 = pm_window(arm, d, sched)
        if window_gap(polls.get(d.date, np.array([])), w0, w1)[0]:
            rows.append({"date": d.date, "status": "window_excluded"}); continue
        k = n = 0
        for t in dismissal_trips(arm, d, sched, walk, plus).itertuples(index=False):
            st, e = stop_status(d.date, t.trip_id, arm["stop_pm"], ev, pres, span)
            if st == "observed":
                early = (e.dep - dep_shift_s) < t.sched_dep + EARLY_MIN * 60
                k += int(early); n += 1
                rows.append({"date": d.date, "trip_id": t.trip_id, "status": "early" if early else "not_early"})
            else:
                rows.append({"date": d.date, "trip_id": t.trip_id, "status": st})
        per_day.append((k, n))
    R = pd.DataFrame(rows)
    k = sum(x[0] for x in per_day); n = sum(x[1] for x in per_day)
    miss = int((R.status == "missing").sum()) if len(R) else 0
    mp = 100.0 * miss / (n + miss) if n + miss else 0.0
    return {"k": k, "n": n, "share": k / n if n else None, "day_cluster_boot95": list(boot_ratio(per_day, rng)),
            "missing_trips": miss, "absent_trips": int((R.status == "absent").sum()) if len(R) else 0,
            "missing_pct": mp, "flag_missing_gt_3pct": mp > FLAG_PCT,
            "window_excluded_days": int((R.status == "window_excluded").sum()) if len(R) else 0,
            "days_without_dismissal_time": sorted(R[R.status == "no_dismissal_time"].date) if len(R) else [], "rows": R}


def e4(arm, days, sched, trips, ev, pres, polls, rng, walk=None, plus=0.0, dep_shift_s=0.0):
    span = trips.set_index(["date", "trip_id"])
    rec = []
    for d in days.itertuples(index=False):
        typ = day_type(arm, d)
        if typ == "unknown":
            rec.append({"date": d.date, "type": typ, "status": "no_dismissal_time"}); continue   # listed, section 3.4
        w0, w1 = pm_window(arm, d, sched)
        if window_gap(polls.get(d.date, np.array([])), w0, w1)[0]:
            rec.append({"date": d.date, "type": typ, "status": "window_excluded"}); continue
        R = ready_time(arm, d, arm["walk"] if walk is None else walk, plus)
        deps = pm_departures(sched, d.date, arm["stop_pm"])
        obs = []
        for t in deps.itertuples(index=False):
            e = ev.get((d.date, t.trip_id, arm["stop_pm"]))
            if e is not None and not pd.isna(e.dep) and e.dep - dep_shift_s >= R:
                obs.append(e.dep - dep_shift_s)
        if not obs:
            rec.append({"date": d.date, "type": typ, "status": "missing", "why": "no departure observed after ready time"}); continue
        first = min(obs)
        # section 5.3: a trip scheduled between the ready time and the first observed departure with a missing event -> day missing
        between = deps[(deps.sched_dep >= R) & (deps.sched_dep <= first)]
        bad = [t.trip_id for t in between.itertuples(index=False)
               if stop_status(d.date, t.trip_id, arm["stop_pm"], ev, pres, span)[0] == "missing"]
        if bad:
            rec.append({"date": d.date, "type": typ, "status": "missing", "why": f"missing event: {','.join(bad)}"}); continue
        rec.append({"date": d.date, "type": typ, "status": "measured", "wait_min": (first - R) / 60.0})
    R = pd.DataFrame(rec)
    out = {}
    for typ in ("regular", "wednesday", "early_release"):
        g = R[R.type == typ] if len(R) else R
        w = g[g.status == "measured"].wait_min.values if len(g) and "wait_min" in g.columns else np.array([])   # no measured day at all: empty (see test_review_fixes.py)
        miss = int((g.status == "missing").sum()) if len(g) else 0
        mp = 100.0 * miss / (len(w) + miss) if len(w) + miss else 0.0
        r = {"n_days": int(len(w)), "missing_days": miss, "window_excluded_days": int((g.status == "window_excluded").sum()) if len(g) else 0,
             "missing_pct": mp, "flag_missing_gt_3pct": mp > FLAG_PCT}
        if len(w) == 0:
            r["report"] = "no measured day"
        elif len(w) < SMALL_N:
            r.update({"report": "median and range (fewer than 20 days)", "median": float(np.median(w)), "range": [float(w.min()), float(w.max())]})
        else:
            med, p90, p95 = (float(np.percentile(w, q)) for q in (50, 90, 95))
            r.update({"report": "median, p90, p95, buffer", "median": med, "p90": p90, "p95": p95, "buffer": p95 - med,
                      "median_boot95": list(boot_quantile(w, 50, rng)), "p90_boot95": list(boot_quantile(w, 90, rng)),
                      "p95_boot95": list(boot_quantile(w, 95, rng))})
        out[typ] = r
    out["days_without_dismissal_time"] = sorted(R[R.status == "no_dismissal_time"].date) if len(R) else []
    out["rows"] = R
    return out


# ------------------------------------------------------------------------------------------------ E5
def e5(arm, days, trips, pres, rng):
    per_day, miss_list, absent = [], [], []
    for d in days.itertuples(index=False):
        T = trips[(trips.date == d.date) & (trips.route_id == arm["route"])]
        k = n = 0
        for t in T.itertuples(index=False):
            st = pres.status(d.date, t.trip_id, t.span0, t.span1)
            if st == "unconfirmed":
                miss_list.append({"date": d.date, "trip_id": t.trip_id}); continue
            if st == "absent":
                absent.append({"date": d.date, "trip_id": t.trip_id})
            k += int(st == "absent"); n += 1
        per_day.append((k, n))
    k = sum(x[0] for x in per_day); n = sum(x[1] for x in per_day)
    return {"absent": k, "scheduled_confirmable": n, "share": k / n if n else None,
            "day_cluster_boot95": list(boot_ratio(per_day, rng)), "missing_not_absent": miss_list,
            "absent_trips": absent,                                                       # section 5.3: each one confirmed, so each one listed
            "share_if_every_unconfirmed_trip_were_absent": (k + len(miss_list)) / (n + len(miss_list)) if n + len(miss_list) else None,
            "note": f"none absent in {n} trips on {len(per_day)} days: resampling zeros gives [0, 0], which is not certainty" if n and k == 0 else None}


# ------------------------------------------------------------------------------------------------ context, I-MR
def e3_context(arm, days, sched, events, polls, arrival="arr"):
    """Share of AM-peak passages more than 1 min early at reconstructed stops (Arm A: all; Arm B: upstream of the school).
    arrival="first_sa": the first-STOPPED_AT sensitivity (section 5.2), which moves this line because it counts arrivals."""
    if arrival != "arr":
        events = events.assign(arr=events[arrival].where(events[arrival].notna(), events.arr))
    inc = [d.date for d in days.itertuples(index=False)
           if not window_gap(polls.get(d.date, np.array([])), clock(d.date, arm["am_window"][0]), clock(d.date, arm["am_window"][1]))[0]]
    S = sched[sched.date.isin(inc) & (sched.route_id == arm["route"])]
    E = events[events.method.isin(["stopped_at", "interpolated"])][["date", "trip_id", "stop_id", "arr"]]
    M = S.merge(E, on=["date", "trip_id", "stop_id"])
    mins = M.sched_arr.map(minutes_of_day)
    M = M[(mins >= 6 * 60 + 30) & (mins < 9 * 60)]
    if arm["early_context"] == "upstream":   # [IC-9] trips that serve the school stop; stops before it in stop order
        at = S[S.stop_id == arm["stop_am"]][["date", "trip_id", "stop_seq"]].rename(columns={"stop_seq": "school_seq"})
        M = M.merge(at, on=["date", "trip_id"]); M = M[M.stop_seq < M.school_seq]
    early = (M.arr - M.sched_arr) < EARLY_MIN * 60
    return {"passages": int(len(M)), "early": int(early.sum()), "share": float(early.mean()) if len(M) else None}


def imr_limits(arm, days, sched, events, polls, first_stop="arr"):
    """Section 5.8 (2): per included baseline day, the morning-window on-time share (-1...+5) at reconstructed stops for trips
    scheduled in the arm's morning window; centre = mean, sigma = MR-bar / 1.128, limits = centre +/- 3 sigma [IC-10].
    first_stop="dep" measures a trip's first stop by its departure, as S3 and S4 do; shown beside the main limits."""
    E = events[events.method.isin(["stopped_at", "interpolated"])]
    xs = []
    for d in days.itertuples(index=False):
        w0, w1 = clock(d.date, arm["am_window"][0]), clock(d.date, arm["am_window"][1])
        if window_gap(polls.get(d.date, np.array([])), w0, w1)[0]:
            continue
        S = sched[(sched.date == d.date) & (sched.route_id == arm["route"]) & (sched.sched_arr >= w0) & (sched.sched_arr < w1)]
        M = S.merge(E, on=["date", "trip_id", "stop_id"])
        if first_stop == "dep" and len(M):
            f = M.pos == "first"; M = M.assign(arr=M.arr.where(~f, M.dep), sched_arr=M.sched_arr.where(~f, M.sched_dep)); M = M[M.arr.notna()]
        if len(M) == 0:
            continue
        dev = (M.arr - M.sched_arr) / 60.0
        xs.append((d.date, float(((dev >= ONTIME[0]) & (dev <= ONTIME[1])).mean())))
    x = np.array([v for _, v in xs])
    if len(x) < 2:
        return {"days": len(x)}
    mr = np.abs(np.diff(x)); sig = mr.mean() / 1.128
    return {"days": int(len(x)), "centre": float(x.mean()), "mr_bar": float(mr.mean()), "sigma": float(sig),
            "ucl": float(x.mean() + 3 * sig), "lcl": float(x.mean() - 3 * sig), "daily": xs}


# ------------------------------------------------------------------------------------------------ capture bound
def capture_bound(capture, dates):
    """Pre-outcome note 2: pooled section 3.3 route (b) miss rate over the estimate's included days, both routes, in points."""
    n = sum(capture.get(d, (0, 0))[0] for d in dates); m = sum(capture.get(d, (0, 0))[1] for d in dates)
    lacking = [d for d in dates if d not in capture]
    return {"crossings": int(n), "missed": int(m), "bound_pts": 100.0 * m / n if n else None, "days_without_record": lacking}


# ------------------------------------------------------------------------------------------------ CUSUM
def cusum_weights(p0):
    p0 = min(p0, CUSUM_P0_CAP); q0 = 1 - p0; q1 = q0 + CUSUM_SHIFT
    return p0, q0, q1, math.log(q1 / q0), math.log((1 - q1) / (1 - q0))


def arl_markov(h, q, w_miss, w_ok, N=CUSUM_STATES):
    """Brook & Evans (1972): in-control ARL from S0 = 0. State 0 is S = 0; states 1..N cover (0, h) by midpoints."""
    width = h / N
    mids = np.r_[0.0, (np.arange(N) + 0.5) * width]
    P = np.zeros((N + 1, N + 1))
    for i, s in enumerate(mids):
        for w, pr in ((w_miss, q), (w_ok, 1 - q)):
            x = s + w
            if x >= h:
                continue
            j = 0 if x <= 0 else min(N, int(x // width) + 1)
            P[i, j] += pr
    L = np.linalg.solve(np.eye(N + 1) - P, np.ones(N + 1))
    return float(L[0])


def arl_sim(h, q, w_miss, w_ok, runs=CUSUM_SIM_RUNS, seed=SEED, max_steps=200_000):
    rng = np.random.default_rng(seed)
    S = np.zeros(runs); alive = np.ones(runs, bool); rl = np.zeros(runs)
    step = 0
    while alive.any() and step < max_steps:
        step += 1
        x = rng.random(alive.sum()) < q
        S[alive] = np.maximum(0.0, S[alive] + np.where(x, w_miss, w_ok))
        hit = np.zeros(runs, bool); hit[alive] = S[alive] >= h
        rl[hit] = step; alive &= ~hit
    rl[alive] = step
    return float(rl.mean())


def cusum_h(p0_hat):
    """Pre-outcome note 4(b): smallest h on a 0.01 grid with in-control ARL >= 360 by Markov chain; checked by simulation; if
    the two ARLs differ by more than 5%, h = the larger of the h found by each method."""
    p0 = min(p0_hat, CUSUM_P0_CAP)
    if 1 - p0 + CUSUM_SHIFT >= 1:                       # q1 >= 1: the shift can't be expressed (review 2026-12-14)
        return {"defined": False, "p0": p0, "why": "p0 <= 0.10: q1 = q0 + 0.10 reaches 1, so the CUSUM is undefined"}
    p0, q0, q1, wm, wo = cusum_weights(p0_hat)
    def first_h(arl):
        h = round(max(wm, 0.01), 2)
        while arl(h) < CUSUM_ARL0:
            h = round(h + 0.01, 2)
        return h
    h_mc = first_h(lambda h: arl_markov(h, q0, wm, wo))
    a_mc = arl_markov(h_mc, q0, wm, wo); a_sim = arl_sim(h_mc, q0, wm, wo)
    res = {"defined": True, "p0": p0, "q0": q0, "q1": q1, "w_miss": wm, "w_success": wo, "h_markov": h_mc, "arl_markov_at_h": a_mc,
           "arl_sim_at_h": a_sim, "rel_diff": abs(a_sim - a_mc) / a_mc}
    if res["rel_diff"] > CUSUM_SIM_TOL:
        h_sim = h_mc                                     # search both ways from h_mc (review 2026-12-14)
        if arl_sim(h_sim, q0, wm, wo) >= CUSUM_ARL0:
            while h_sim - 0.01 >= 0.01 and arl_sim(round(h_sim - 0.01, 2), q0, wm, wo) >= CUSUM_ARL0:
                h_sim = round(h_sim - 0.01, 2)
        else:
            while arl_sim(h_sim, q0, wm, wo) < CUSUM_ARL0:
                h_sim = round(h_sim + 0.01, 2)
        res["h_sim"] = h_sim; res["h"] = max(h_mc, h_sim)
    else:
        res["h"] = h_mc
    return res
