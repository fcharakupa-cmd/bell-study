"""bell_secondary.py -- The Bell Study: the secondary estimands S2, S3 and S4, and the registered reporting items that the first
version of the analysis code did not produce (run 2). S5 is in bell_s5.py. Pure functions on bell_core's tables, no file I/O.

sched needs two columns beyond bell_core's contract: checkpoint (bool) and pos ('first' | 'mid' | 'last' stop of the trip).
Choices the registered text leaves open are tagged [IC-11] onward and listed in IMPLEMENTATION_NOTES.md.
"""
import itertools
import math

import numpy as np
import pandas as pd
from scipy.optimize import minimize
from scipy.special import expit, ndtr

import bell_core as C
from bell_config import B_BOOT, ONTIME, PERIODS, SEED

TOST_MARGIN, BH_Q = 0.05, 0.10        # section 5.4
Z90, Z95 = 1.6448536269514722, 1.959963984540054


def period_of(ep):
    """Section 1.5 band of a scheduled time. Times after midnight on the service day belong to the evening band."""
    m = C.minutes_of_day(ep)
    if m < 180:                                     # the service day runs to 03:00
        return "evening"
    for name, a, b in PERIODS:
        lo = int(a[:2]) * 60 + int(a[3:]); hi = int(b[:2]) * 60 + int(b[3:])
        if lo <= m < hi:
            return name
    return "evening"


def passages(arm, days, sched, events):
    """One row per scheduled stop visit on the arm's baseline school days: scheduled and actual time, deviation (min), period.
    [IC-11] The event time is the arrival; at a trip's first stop it is the departure, because the bus waits there before it starts."""
    S = sched[sched.date.isin(set(days.date)) & (sched.route_id == arm["route"])]
    E = events[events.method.isin(["stopped_at", "interpolated"])][["date", "trip_id", "stop_id", "arr", "dep"]]
    M = S.merge(E, on=["date", "trip_id", "stop_id"], how="left")
    first = (M.pos == "first").values
    M["t_sched"] = np.where(first, M.sched_dep, M.sched_arr)
    M["t_act"] = np.where(first, M.dep, M.arr).astype(float)
    M["weekday"] = M.date.map(dict(zip(days.date, days.weekday)))
    M["dev"] = (M.t_act - M.t_sched) / 60.0
    M["period"] = [period_of(x) for x in M.t_sched]
    return M


def sums_boot(per_day, stat, rng, B=B_BOOT):
    """Day-clustered percentile 95% interval of stat(sums), per_day = one row of sums per day."""
    X = np.asarray(per_day, float)
    if len(X) < 2:
        return [None, None]
    v = np.array([stat(X[i].sum(axis=0)) for i in rng.integers(0, len(X), size=(B, len(X)))], float)
    v = v[np.isfinite(v)]
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] if len(v) else [None, None]


def quantile_boot(frames, qs, rng, B=1000):
    """Day-clustered percentile intervals of quantiles; frames = one array per day. [IC-12] B = 1,000 here (large pooled samples)."""
    if len(frames) < 2:
        return [[None, None] for _ in qs]
    v = np.array([np.percentile(np.concatenate([frames[j] for j in i]), qs) for i in rng.integers(0, len(frames), size=(B, len(frames)))])
    return [[float(a), float(b)] for a, b in zip(np.percentile(v, 2.5, axis=0), np.percentile(v, 97.5, axis=0))]


# ------------------------------------------------------------------------------------------------ headways
def headways(P, status):
    """Actual headways: time between consecutive buses' events at a stop, in the order they actually came, and the scheduled
    headway of the later bus. status(date, trip_id) -> 'operated' | 'absent' | 'unconfirmed'.
    [IC-13] A headway is left out and counted when a trip scheduled between the two buses has no event and isn't confirmed absent:
    a bus may have come in between. Returns (table, number left out)."""
    rows, out = [], {}
    for (date, stop, dirn), g in P.groupby(["date", "stop_id", "direction_id"], sort=False):
        g = g.sort_values("t_sched"); sch = g.t_sched.values
        sh = dict(zip(g.trip_id, np.r_[np.nan, np.diff(sch)]))
        ok = g.t_act.notna().values
        unknown = np.array([r.t_sched for r in g[~ok].itertuples(index=False) if status(date, r.trip_id) != "absent"])
        a = g[ok].sort_values("t_act")
        for (t0, s0), (t1, s1, trip, per) in zip(zip(a.t_act.values[:-1], a.t_sched.values[:-1]),
                                                zip(a.t_act.values[1:], a.t_sched.values[1:], a.trip_id.values[1:], a.period.values[1:])):
            lo, hi = min(s0, s1), max(s0, s1)
            if len(unknown) and ((unknown >= lo) & (unknown <= hi)).any():
                out[per] = out.get(per, 0) + 1; continue
            rows.append((date, stop, trip, per, (t1 - t0) / 60.0, sh[trip] / 60.0))
    return pd.DataFrame(rows, columns=["date", "stop_id", "trip_id", "period", "headway", "sched_headway"]), out


def scheduled_headways(P, status):
    """Scheduled headways over the same stretches of time as the actual ones: between two observed buses (or before the first, or after
    the last), if any trip has no event and isn't confirmed absent, headways() leaves out the whole actual stretch, so every scheduled
    headway inside it is left out here too. Where the only trips without an event are confirmed absent, all stay in: they were
    scheduled, and their absence is part of the excess wait."""
    g = P.sort_values("t_sched")
    u = np.array([not ok and status(d, t) != "absent" for ok, d, t in zip(g.t_act.notna().values, g.date.values, g.trip_id.values)], bool)
    key = ["date", "stop_id", "direction_id"]; seen = g.t_act.notna().astype(int); g = g.assign(u=u, seen=seen)
    h = g.groupby(key, sort=False).t_sched.diff() / 60.0
    g = g.assign(stretch=g.groupby(key, sort=False).seen.cumsum() - seen)                 # the stretch that ends at, or before, the next observed bus
    return g.assign(h=h)[h.notna() & ~g.groupby([*key, "stretch"], sort=False).u.transform("any")][["date", "period", "h"]]


def mid_route(P):
    """The same visits without the stops where any trip of that direction starts or ends: layovers and terminals were not part of the
    instrument acceptance (section 3.3), and nobody boards at a last stop."""
    ends = set(zip(*[P.loc[P.pos != "mid", c] for c in ("direction_id", "stop_id")]))
    return P[[k not in ends for k in zip(P.direction_id, P.stop_id)]]


# ------------------------------------------------------------------------------------------------ S2
def s2(arm, P, H, left_out, rng, status):
    """Section 1.5 S2, Route 1 only: E[H^2]/(2E[H]) actual minus scheduled, by period, pooled over the route's stops. [IC-14]"""
    if arm["route"] != "1":
        return {"applies": False, "why": "registered for Route 1 only"}
    hs = scheduled_headways(P, status); res = {"applies": True, "by_period": {}}
    f = lambda x: x[1] / (2 * x[0]) - x[3] / (2 * x[2]) if x[0] > 0 and x[2] > 0 else np.nan
    for per, _, _ in PERIODS:
        a, b = H[H.period == per], hs[hs.period == per]
        if not len(a) or not len(b):
            res["by_period"][per] = {"headways": int(len(a))}; continue
        A = a.assign(q=a.headway ** 2).groupby("date")[["headway", "q"]].sum(); B = b.assign(q=b.h ** 2).groupby("date")[["h", "q"]].sum()
        D = A.join(B, lsuffix="_a", rsuffix="_s", how="outer").fillna(0.0)[["headway", "q_a", "h", "q_s"]].values
        t = D.sum(axis=0)
        res["by_period"][per] = {"headways": int(len(a)), "headways_left_out": int(left_out.get(per, 0)),
                                 "actual_expected_wait_min": float(t[1] / (2 * t[0])), "scheduled_expected_wait_min": float(t[3] / (2 * t[2])),
                                 "excess_wait_min": float(f(t)), "day_cluster_boot95": sums_boot(D, f, rng)}
    return res


# ------------------------------------------------------------------------------------------------ S3
def s3(P, H, left_out, rng):
    """Section 1.5 S3: schedule deviation (early / on time -1...+5 / late) and headway, by period, over all reconstructed stops."""
    out = {}
    for per, _, _ in PERIODS:
        p = P[P.period == per]; o = p[p.dev.notna()]
        r = {"scheduled_visits": int(len(p)), "visits": int(len(o)), "no_event": int(len(p) - len(o))}
        if len(o):
            early, late = (o.dev < ONTIME[0]), (o.dev > ONTIME[1])
            D = pd.DataFrame({"date": o.date, "e": early, "l": late, "t": ~early & ~late, "n": 1}).groupby("date")[["e", "t", "l", "n"]].sum().values.astype(float)
            for i, k in enumerate(("early", "on_time", "late")):
                r[k] = {"n": int(D[:, i].sum()), "share": float(D[:, i].sum() / D[:, 3].sum()), "day_cluster_boot95": sums_boot(D, lambda x, i=i: x[i] / x[3], rng)}
            qs = [5, 25, 50, 75, 95]
            r["deviation_min"] = {f"p{q}": {"value": float(v), "boot95": ci} for q, v, ci in
                                  zip(qs, np.percentile(o.dev, qs), quantile_boot([g.dev.values for _, g in o.groupby("date")], qs, rng))}
        h = H[H.period == per]
        if len(h):
            qs = [10, 50, 90]
            r["headway_min"] = {"n": int(len(h)), "left_out": int(left_out.get(per, 0)), "scheduled_median": float(np.nanmedian(h.sched_headway)),
                                **{f"p{q}": {"value": float(v), "boot95": ci} for q, v, ci in
                                   zip(qs, np.percentile(h.headway, qs), quantile_boot([g.headway.values for _, g in h.groupby("date")], qs, rng))}}
        out[per] = r
    return out


# ------------------------------------------------------------------------------------------------ S4
def newton(y, n, W, pen, b):
    """Penalised binomial regression: coefficients, Hessian and objective, from start b."""
    obj = lambda b: float(np.sum(n * np.logaddexp(0, W @ b) - y * (W @ b)) + 0.5 * np.sum(pen * b * b))
    hess = lambda p: W.T @ (W * (n * p * (1 - p))[:, None]) + np.diag(pen)
    f = obj(b)
    for _ in range(100):
        p = expit(W @ b); step = np.linalg.solve(hess(p), W.T @ (y - n * p) - pen * b); s = 1.0
        while obj(b + s * step) > f + 1e-12 and s > 1e-6:
            s /= 2
        b = b + s * step; f_new = obj(b); done = abs(f - f_new) < 1e-10 and np.abs(s * step).max() < 1e-7; f = f_new
        if done:
            break
    return b, hess(expit(W @ b)), f


def glmm_binomial(y, n, X, groups):
    """Logistic regression with independent random intercepts. The day and stop spreads are fitted by Laplace-approximate maximum
    likelihood; at given spreads the fixed and random effects are fitted together (what lme4's glmer does with nAGQ = 0).
    y successes of n per cell; X fixed effects; groups = list of integer codes per cell.
    Returns beta, modes, sds, the joint covariance of (beta, modes) at the fitted sds, and convergence."""
    y, n = np.asarray(y, float), np.asarray(n, float); k = X.shape[1]
    Zs = [np.eye(int(g.max()) + 1)[g] for g in groups]; sizes = [z.shape[1] for z in Zs]; W = np.hstack([X] + Zs)
    ix = np.repeat(np.arange(len(sizes)), sizes)
    start = {"b": np.zeros(W.shape[1])}

    def inner(logsd):
        b, H, f = newton(y, n, W, np.r_[np.full(k, 1e-10), np.exp(-2 * np.asarray(logsd))[ix]], start["b"].copy())
        start["b"] = b
        return b, H, f

    def nll(logsd):
        b, H, f = inner(logsd)
        return f + float(np.sum(np.asarray(logsd) * sizes)) + 0.5 * np.linalg.slogdet(H[k:, k:])[1]

    opt = minimize(nll, np.full(len(sizes), math.log(0.5)), method="Nelder-Mead", options={"xatol": 1e-4, "fatol": 1e-6, "maxiter": 400})
    b, H, _ = inner(opt.x)
    return {"beta": b[:k], "modes": b[k:], "sd": np.exp(opt.x), "sizes": sizes, "cov": np.linalg.inv(H), "W": W, "coef": b, "converged": bool(opt.success)}


def bh(p, q=BH_Q):
    """Benjamini-Hochberg: True where the hypothesis is rejected at false-discovery rate q."""
    p = np.asarray(p, float); m = len(p); o = np.argsort(p); ok = p[o] <= q * np.arange(1, m + 1) / m
    out = np.zeros(m, bool)
    if ok.any():
        out[o[:np.where(ok)[0].max() + 1]] = True
    return out


def pair_verdicts(pairs, margin=TOST_MARGIN, q=BH_Q, unfitted=0):
    """Section 5.4 for a list of {'pair', 'diff', 'se'} (probability scale): intervals, p-values, BH, and the three-way call.
    unfitted: pairs the model could not estimate. They stay in the adjustment with p = 1, which runs "across the pairs, within each
    route", so leaving a period out never makes the other calls easier."""
    for r in pairs:
        d, se = r["diff"], r["se"]
        r["ci90"], r["ci95"] = [d - Z90 * se, d + Z90 * se], [d - Z95 * se, d + Z95 * se]
        r["p_equivalence"] = float(max(1 - ndtr((d + margin) / se), ndtr((d - margin) / se)))          # TOST
        r["p_materiality"] = float(min(1.0, 2 * min(1 - ndtr((d - margin) / se), ndtr((d + margin) / se))))   # matches the 95% interval rule
    if pairs:
        se_, sm = (bh([r[k] for r in pairs] + [1.0] * unfitted, q)[:len(pairs)] for k in ("p_equivalence", "p_materiality"))
        for r, a, b in zip(pairs, se_, sm):
            similar = -margin < r["ci90"][0] and r["ci90"][1] < margin
            different = r["ci95"][0] > margin or r["ci95"][1] < -margin
            r["survives_bh_equivalence"], r["survives_bh_materiality"] = bool(a), bool(b)
            r["call"] = "similar" if similar and a else "materially different" if different and b else "not settled"
    return pairs


def by_day_resampling(fit, y, n, g_day, pers, pairs, rng, B, margin=TOST_MARGIN):
    """The same period differences with whole days resampled, spreads held at their fitted values. One late bus is late at stop after
    stop, so visits are not independent (section 5.7); the model's own intervals can't see that, resampled days can. A day drawn m
    times is m days with equal data, so it enters as weight m. A resample without any day of a period says nothing about it, so that
    pair skips it, and the skips are counted. Adds 'day_resampled' to each pair; the registered call is unchanged."""
    W, b0 = fit["W"], fit["coef"]; nd = int(g_day.max()) + 1; k = W.shape[1] - sum(fit["sizes"]); D = {i: [] for i in range(len(pairs))}
    day_pen = np.full(nd, math.exp(-2 * math.log(fit["sd"][0]))); rest = np.full(fit["sizes"][1], math.exp(-2 * math.log(fit["sd"][1])))
    Wp = {}
    for i, p in enumerate(pers):
        w = W.copy(); w[:, :len(pers)] = 0.0; w[:, i] = 1.0; Wp[p] = w
    for _ in range(B):
        m = np.bincount(rng.integers(0, nd, nd), minlength=nd).astype(float); w = m[g_day]; nn = n * w
        b, _, _ = newton(y * w, nn, W, np.r_[np.full(k, 1e-6), day_pen * np.maximum(m, 1.0), rest], b0.copy())
        pr = {p: float(nn @ expit(Wp[p] @ b) / nn.sum()) for p in pers}
        has = {p: bool(nn[W[:, i] > 0].sum() > 0) for i, p in enumerate(pers)}
        for i, q in enumerate(pairs):
            if has[q["pair"][0]] and has[q["pair"][1]]: D[i].append(pr[q["pair"][0]] - pr[q["pair"][1]])
    for i, q in enumerate(pairs):
        if len(D[i]) < B / 2:
            q["day_resampled"] = {"resamples_used": len(D[i]), "of": B, "why": "a period is seen on too few days"}
            if q["call"] != "not settled": q["day_resampled"]["supports_the_call"] = False
            continue
        lo95, lo90, hi90, hi95 = (float(v) for v in np.percentile(D[i], [2.5, 5, 95, 97.5]))
        call = "similar" if -margin < lo90 and hi90 < margin else "materially different" if lo95 > margin or hi95 < -margin else "not settled"
        q["day_resampled"] = {"ci90": [lo90, hi90], "ci95": [lo95, hi95], "interval_rule_gives": call, "resamples_used": len(D[i]), "of": B}
        if q["call"] != "not settled": q["day_resampled"]["supports_the_call"] = call == q["call"]


def s4(P, rng=None, B=1000):
    """Section 5.4: on-time ~ period + weekday + (1 | day) + (1 | stop) at reconstructed checkpoint stops.
    [IC-15] Predicted probabilities: every observed day-and-stop cell is set to each period in turn, with its own fitted day and
    stop effects, and averaged by its number of visits; intervals by the delta method at the fitted effect sizes.
    [IC-19] A period whose visits are all on time (or none) has no finite estimate: it stays out of the fit, with its counts of visits
    and days shown and its pairs 'not settled'. A fit that did not converge makes no call at all."""
    o = P[P.checkpoint & P.dev.notna()].copy()
    if not len(o):
        return {"fitted": False, "why": "no checkpoint visits"}
    o["ok"] = ((o.dev >= ONTIME[0]) & (o.dev <= ONTIME[1])).astype(int)
    c = o.groupby(["period", "weekday", "date", "stop_id"], as_index=False).ok.agg(y="sum", n="count")
    seen = [p for p, _, _ in PERIODS if (c.period == p).any()]
    raw = {p: {"on_time": int(g.y.sum()), "visits": int(g.n.sum()), "share": float(g.y.sum() / g.n.sum()), "days": int(g.date.nunique())}
           for p, g in c.groupby("period")}
    flat = [p for p in seen if raw[p]["on_time"] in (0, raw[p]["visits"])]; pers = [p for p in seen if p not in flat]
    unfitted = [{"pair": [a, b], "call": "not settled", "why": "every visit in one period had the same result"}
                for a, b in itertools.combinations(seen, 2) if a in flat or b in flat]
    c = c[~c.period.isin(flat)]; wds = [w for w in ("Mon", "Tue", "Wed", "Thu", "Fri") if (c.weekday == w).any()]
    if len(pers) < 2 or c.date.nunique() < 3:
        return {"fitted": False, "why": "too few periods or days", "raw_by_period": raw, "pairs_not_fitted": unfitted}
    per_cols = np.column_stack([(c.period == p).astype(float) for p in pers])
    wd_cols = np.column_stack([(c.weekday == w).astype(float) for w in wds[1:]]) if len(wds) > 1 else np.zeros((len(c), 0))
    X = np.hstack([per_cols, wd_cols])                                          # one column per period, so no reference period is special
    g_day, g_stop = pd.factorize(c.date)[0], pd.factorize(c.stop_id)[0]
    fit = glmm_binomial(c.y.values, c.n.values, X, [g_day, g_stop])
    w = c.n.values / c.n.sum(); prob, grad = {}, {}
    for i, p in enumerate(pers):
        Wp = fit["W"].copy(); Wp[:, :len(pers)] = 0.0; Wp[:, i] = 1.0
        mu = expit(Wp @ fit["coef"]); prob[p] = float(w @ mu); grad[p] = (w * mu * (1 - mu)) @ Wp
    pairs = []
    for a, b in itertools.combinations(pers, 2):
        g = grad[a] - grad[b]
        pairs.append({"pair": [a, b], "diff": prob[a] - prob[b], "se": float(math.sqrt(g @ fit["cov"] @ g))})
    se = {p: float(math.sqrt(grad[p] @ fit["cov"] @ grad[p])) for p in pers}; pair_verdicts(pairs, unfitted=len(unfitted))
    usable = bool(fit["converged"] and np.abs(fit["beta"]).max() < 10)               # a logit beyond 10 is an effect running to infinity
    if not usable:
        for q in pairs:
            q["call"] = "not settled"
    if rng is not None and usable:
        by_day_resampling(fit, c.y.values.astype(float), c.n.values.astype(float), g_day, pers, pairs, rng, B)
    return {"fitted": True, "converged": fit["converged"], "usable": usable, "raw_by_period": raw, "pairs_not_fitted": unfitted,
            "note": "the model treats a bus's visits to several stops as independent; where 'supports_the_call' is false, whole-day resampling does not back the call",
            "visits": int(len(o)), "days": int(c.date.nunique()), "checkpoint_stops": int(c.stop_id.nunique()),
            "sd_day": float(fit["sd"][0]), "sd_stop": float(fit["sd"][1]),
            "predicted_on_time": {p: {"prob": prob[p], "ci95": [prob[p] - Z95 * se[p], prob[p] + Z95 * se[p]]} for p in pers},
            "pairs": pairs, "margin_pts": 100 * TOST_MARGIN, "bh_q": BH_Q}


# ------------------------------------------------------------------------------------------------ reporting items
def e4_buffer_interval(e4_rows, typ, rng, B=B_BOOT):
    """Section 1.4: a 95% interval on the reliability buffer (95th percentile - median), both from the same resampled days."""
    w = e4_rows[(e4_rows.type == typ) & (e4_rows.status == "measured")].wait_min.values if "wait_min" in e4_rows else np.array([])
    if len(w) < 2:
        return [None, None]
    x = w[rng.integers(0, len(w), size=(B, len(w)))]; v = np.percentile(x, 95, axis=1) - np.percentile(x, 50, axis=1)
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]


def e3_context_interval(arm, days, sched, events, polls, rng):
    """The E3 context line exactly as bell_core.e3_context counts it, with a day-clustered 95% interval; and the same line without
    each trip's first stop, where a 'stopped' report can be posted before the bus has reached the stop."""
    inc = [d for d in days.itertuples(index=False) if C.e3_context(arm, days[days.date == d.date], sched, events, polls)["passages"] > 0]
    res = {}
    for name, S in (("as_registered", sched), ("without_first_stops", sched[sched.pos != "first"])):
        rows = []
        for d in inc:
            x = C.e3_context(arm, days[days.date == d.date], S, events, polls); rows.append((x["early"], x["passages"]))
        k, n = (sum(r[i] for r in rows) for i in (0, 1))
        res[name] = {"early": int(k), "passages": int(n), "share": k / n if n else None,
                     "day_cluster_boot95": sums_boot(rows, lambda x: x[0] / x[1] if x[1] else np.nan, rng)}
    return res


def weekday_mix(days, included):
    """Section 3.5: weekday counts of the baseline's school days and of each estimate's included days. included = {label: dates}."""
    wd = dict(zip(days.date, days.weekday)); order = ("Mon", "Tue", "Wed", "Thu", "Fri")
    f = lambda ds: {w: sum(wd[d] == w for d in set(ds)) for w in order}
    return {"baseline_school_days": f(days.date), **{k: f(v) for k, v in included.items()}}


def school_stop_quality(events, days, metrics, stops):
    """Section 7 limits: interpolated share of the events, and off-shape reports within 400 m, at each school stop."""
    out = {}
    for s in stops:
        e = events[(events.stop_id == s) & events.date.isin(set(days.date))]
        n_int, n_ev, n_mis = int((e.method == "interpolated").sum()), int(e.method.isin(["stopped_at", "interpolated"]).sum()), int((e.method == "missing").sum())
        q = [metrics[d]["offshape_near_school_stop"][s] for d in days.date if d in metrics]
        rep, off = sum(x["reports"] for x in q), sum(x["offshape"] for x in q)
        out[s] = {"events": n_ev, "interpolated": n_int, "interpolated_share": n_int / n_ev if n_ev else None, "missing": n_mis,
                  "reports_within_400m": rep, "offshape_reports": off, "offshape_share": off / rep if rep else None}
    return out


def weather_flags(days, noaa):
    """Section 4: precipitation flag PRCP >= 2.5 mm, snow flag SNOW >= 25 mm. Annotation only. noaa: date, PRCP, SNOW in mm."""
    if noaa is None:
        return {"loaded": False, "why": "NOAA daily file not supplied"}
    w = noaa.set_index("date"); rows = []
    for d in days.date:
        p = float(w.PRCP.get(d, np.nan)); s = float(w.SNOW.get(d, np.nan))
        rows.append({"date": d, "prcp_mm": None if math.isnan(p) else p, "snow_mm": None if math.isnan(s) else s,
                     "precip_flag": None if math.isnan(p) else p >= 2.5, "snow_flag": None if math.isnan(s) else s >= 25.0})
    return {"loaded": True, "days": rows, "precip_days": sum(r["precip_flag"] is True for r in rows), "snow_days": sum(r["snow_flag"] is True for r in rows),
            "days_without_record": [r["date"] for r in rows if r["prcp_mm"] is None],
            "days_without_snow_value": [r["date"] for r in rows if r["prcp_mm"] is not None and r["snow_mm"] is None]}


def e3_certainty(arm, days, sched, events, e3_rows):
    """Amended departure rule only: each counted bus is 'early' if its first report ahead of the stop is already more than 1 min
    before schedule, 'not early' if its last report at the stop is not, otherwise 'can't tell'."""
    if "dep_low" not in events.columns or not len(e3_rows):
        return None
    E = {(r.date, r.trip_id): r for r in events[events.stop_id == arm["stop_pm"]].itertuples(index=False)}
    S = {(r.date, r.trip_id): r.sched_dep for r in sched[sched.stop_id == arm["stop_pm"]].itertuples(index=False)}
    n = {"early": 0, "not_early": 0, "cant_tell": 0, "no_bracket": 0}
    for r in e3_rows[e3_rows.status.isin(["early", "not_early"])].itertuples(index=False):
        e, line = E[(r.date, r.trip_id)], S[(r.date, r.trip_id)] - 60.0
        if pd.isna(e.dep_low) or pd.isna(e.dep_high):
            n["no_bracket"] += 1
        else:
            n["early" if e.dep_high < line else "not_early" if e.dep_low >= line else "cant_tell"] += 1
    return n


def rng_for(label):
    """One fixed seed per added interval, so the intervals of the first run are reproduced draw for draw."""
    return np.random.default_rng([SEED, sum(ord(c) * (i + 1) for i, c in enumerate(label))])
