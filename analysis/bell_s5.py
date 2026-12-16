"""bell_s5.py -- The Bell Study: S5, a typical day against a bad day (pre-registration section 5.6). Reported beside E1, never instead.

Model: delay at the school stop = trip effect + day effect + residual (Student-t). Fitted with PyMC (NUTS), as registered.
PyMC is imported only inside fit(), so everything else runs and is tested without it.
"""
import numpy as np
import pandas as pd
from scipy.stats import t as student_t

import bell_core as C
from bell_config import SEED

Z90_DAY = 1.2815515655446004            # 90th percentile of a standard normal day effect


def delays(arm, days, sched, ev, outc):
    """Delay (min) at the morning stop for each candidate trip and included day with an observed arrival, and the trip's slack:
    the deadline minus its scheduled arrival. Absent trips are not in the model; their share is returned per slot."""
    S = {(r.date, r.trip_id): r.sched_arr for r in sched[sched.stop_id == arm["stop_am"]].itertuples(index=False)}
    D = {d.date: C.deadline(arm, d, arm["walk"]) for d in days.itertuples(index=False)}
    rows, share = [], {}
    for slot, g in outc.groupby("slot"):
        inc = g[g.outcome.isin([0, 1])]
        absent = int((inc.why == "trip absent (confirmed)").sum()); share[slot] = absent / len(inc) if len(inc) else None
        for r in inc[inc.arr.notna()].itertuples(index=False):
            s = S[(r.date, r.trip_id)]
            rows.append((r.date, slot, (r.arr - s) / 60.0, (D[r.date] - s) / 60.0))
    return pd.DataFrame(rows, columns=["date", "slot", "delay", "slack"]), share


def left_out(outc):
    """Counted misses the delay model cannot hold: the bus was seen short of the stop at or after the deadline, so it has no arrival
    time. They are among the latest buses, so S5 reads better than E1 by about this share. Per slot: count and share of included days."""
    out = {}
    for slot, g in outc.groupby("slot"):
        inc = g[g.outcome.isin([0, 1])]; n = int(((inc.outcome == 0) & inc.arr.isna() & (inc.why != "trip absent (confirmed)")).sum())
        out[slot] = {"days": n, "share": n / len(inc) if len(inc) else None}
    return out


def success(draws, slots, slack):
    """P(delay <= slack) for a median day (day effect 0) and a 90th-percentile-bad day (+1.2816 day SDs), per slot:
    the average over the posterior draws, with a 95% interval."""
    out = {}
    for i, s in enumerate(slots):
        r = {}
        for lab, z in (("median_day", 0.0), ("bad_day_p90", Z90_DAY)):
            p = student_t.cdf((slack[s] - draws["trip"][:, i] - z * draws["sd_day"]) / draws["sigma"], draws["nu"])
            r[lab] = {"p": float(p.mean()), "ci95": [float(np.percentile(p, 2.5)), float(np.percentile(p, 97.5))]}
        out[s] = r
    return out


def fit(df, scale=5.0, draws=2000, seed=SEED):
    """The registered model and priors. If any parameter misses R-hat <= 1.01 or bulk ESS >= 400, the draws are doubled once.
    With one trip a day (Arm B) the day effects can't be sampled well one by one, so the same model is written with them summed out:
    a Student-t residual is a Normal whose variance is sigma^2 / w, w ~ Gamma(nu/2, nu/2), so delay ~ Normal(trip, sd_day^2 +
    sigma^2 / w). Same priors, same likelihood [IC-18]."""
    import arviz as az
    import pymc as pm
    import pytensor.tensor as pt
    slots = sorted(df.slot.unique()); k = pd.Categorical(df.slot, categories=slots).codes; d, dates = pd.factorize(df.date)
    single = not df.date.duplicated().any()
    for n in (draws, 2 * draws):
        with pm.Model():
            trip = pm.Normal("trip", 0.0, 10.0, shape=len(slots))
            sd_day = pm.HalfNormal("sd_day", scale); sigma = pm.HalfNormal("sigma", scale); nu = pm.Gamma("nu", alpha=2.0, beta=0.1)
            if single:
                w = pm.Gamma("w", alpha=nu / 2, beta=nu / 2, shape=len(df))
                pm.Normal("delay", trip[k], pt.sqrt(sd_day ** 2 + sigma ** 2 / w), observed=df.delay.values)
            else:
                z = pm.Normal("z_day", 0.0, 1.0, shape=len(dates))
                day = pm.Deterministic("day", z * sd_day)
                pm.StudentT("delay", nu=nu, mu=trip[k] + day[d], sigma=sigma, observed=df.delay.values)
            idata = pm.sample(draws=n, tune=1000, chains=4, cores=1, random_seed=seed, progressbar=False,
                              target_accept=0.99 if single else 0.95)
        s = az.summary(idata, round_to="none"); rhat, ess = float(s.r_hat.max()), float(s.ess_bulk.min())
        ok = rhat <= 1.01 and ess >= 400
        if ok:
            break
    post = idata.posterior; flat = lambda v: post[v].values.reshape(-1, *post[v].shape[2:])
    return {"slots": slots, "draws": {v: flat(v) for v in ("trip", "sd_day", "sigma", "nu")},
            "check": {"rhat_max": rhat, "ess_bulk_min": ess, "passes": bool(ok), "draws_per_chain": n,
                      "divergences": int(idata.sample_stats.diverging.sum()), "pymc": pm.__version__, "arviz": az.__version__}}


def s5(arm, days, sched, ev, outc, fitter=fit):
    df, absent = delays(arm, days, sched, ev, outc)
    if len(df) < 10:
        return {"fitted": False, "why": "fewer than 10 observed arrivals"}
    slack = df.groupby("slot").slack.median().to_dict(); out = {"fitted": True, "observations": int(len(df)), "absent_share": absent, "known_late_but_not_in_model": left_out(outc),
        "note": "a figure whose fit misses the registered check (quotable = false) is reported as not settled, never quoted"}
    if not df.date.duplicated().any():
        out["one_trip_a_day"] = "one bus a day can hardly tell a bad day from ordinary scatter; the bad-day figure leans on the priors"
    for lab, sc in (("main_half_normal_5", 5.0), ("sensitivity_half_normal_10", 10.0)):
        f = fitter(df, scale=sc)
        out[lab] = {"success": success(f["draws"], f["slots"], slack), "check": f["check"], "quotable": bool(f["check"]["passes"]),
                    "sd_day_min": float(np.mean(f["draws"]["sd_day"])), "residual_scale_min": float(np.mean(f["draws"]["sigma"]))}
    return out
