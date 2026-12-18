# BELL_02 analysis code: implementation choices (written 2026-12-14, before any outcome was computed; "Run 2" section added 2026-12-16, after run 1's results were seen)

The registered texts are the spec: the frozen pre-registration (2026-10-21), amendment B4, amendment R1 (S1 on BELL_03) and the pre-outcome note (filed 2026-12-14). Where they leave a detail open, the code makes the choice below. Each is tagged `[IC-n]` in `bell_core.py`.

All of these were fixed on 2026-12-14 while the code was tested on synthetic data only. No Bell Study outcome (E1–E5, M1, S1–S5) had been computed, and no baseline event file had been read by this code. Any change after the scored run starts is a dated deviation.

| # | Where | Registered text | Choice in the code |
|---|---|---|---|
| IC-1 | E4 day type | "set by the day's dismissal time in the calendar CSV" | regular = the arm's regular dismissal (A 15:19, B 14:20); Wednesday = a Wednesday with the Wednesday time (A 13:00, B 13:35); any other time = other early release; blank = excluded from E3/E4 (§3.1) |
| IC-2 | Arm B §3.4 window, E3 | "the second scheduled departure after [the ready time]"; "first two scheduled departures after the ready time" | a departure scheduled exactly at the ready time counts as "after" it (≥) |
| IC-3 | E1 slots | trips defined by the rule, not trip ID; pooled across ratings if the time moves ≤ 2 min | each date's candidates are grouped into slots by scheduled time at the stop; a trip joins the nearest slot within 2.0 min, else opens a new slot. Slot ranges are printed. Every baseline date is in the fall rating |
| IC-4 | E1 walk sensitivity | "also reported for walk = 4 and 8 min" | the candidate set stays fixed by the registered deadline (07:54 / 07:49); the sensitivity moves only the success deadline (and the ready time for E3/E4) |
| IC-5 | E1 trip with no event | "a trip that never reaches the stop counts as a miss"; missing vs absent (§5.1) | confirmed absent (no position within span ± 30 min, no collector gap > 10 min there) = miss. A trip seen but with no event at the stop, or not confirmable, = missing (excluded and counted; enters the S-gap bounds) |
| IC-6 | S-gap card line | "if p_L and p_U both fall inside p̂_k's 95% interval and E2 is unchanged" | applied to every candidate trip with included days (Wilson interval), and E2 re-derived at both bounds |
| IC-7 | Arm B trip | "the 07:22" | the slot within 2 min of 07:22 |
| IC-8 | M1 | "minutes late to the bell … using the next trip that actually arrives" | on a miss day, the earliest actual arrival among the planning trip and every trip scheduled after it that day; minutes late = arrival + walk − bell, floored at 0 (0 means the next bus still makes the bell; the raw value is kept). A miss day with no later arrival observed is listed |
| IC-9 | E3 context, Arm B | "AM passages … at all reconstructed stops upstream of the school" | trips that serve 85371; stops before 85371 in stop order; AM peak by the stop's scheduled time (06:30–09:00); days whose morning window is included |
| IC-10 | I-MR | "morning-window on-time share (−1…+5 at reconstructed stops, trips scheduled in the arm's morning window)" | events at all reconstructed stops of the arm's route whose scheduled time at that stop is inside the §3.4 morning window; one value per included day; centre = mean; σ = MR̄/1.128; limits ± 3σ. For Route 52, amendment R3 replaces this chart in monitoring; see IC-22 to IC-24 |

## Other fixed details

- **Intervals.** Wilson with z = 1.96. Bootstraps: percentile intervals, B = 5,000, seed 20261214. E1's sensitivity resamples ISO weeks (a trip's weeks with no included day contribute 0/0); E3 and E5 resample days; E4's percentiles resample measured days. Percentiles use numpy's default (linear).
- **"Missing > 3%"** = missing ÷ (included + missing) > 3.0% for that trip or estimate (pre-outcome note 3: strictly above). Window-excluded days are counted separately and enter only the S-gap bounds.
- **Collector gap.** A gap between consecutive polls longer than 600 s that overlaps the window excludes it; no poll before a window's start (or after its end) counts as a gap reaching that edge.
- **E4.** A day with no departure observed after the ready time is missing (listed). §5.3's missing check covers trips scheduled from the ready time to the first observed departure.
- **E5.** Denominator = scheduled trips whose status could be confirmed (operated or absent); unconfirmable trips are listed and counted, not in the share.
- **Capture bound.** Per-day §3.3 route (b) crossings from the instrument check's per-day JSON (C3 `n`, `miss_rate`); missed = round(n × rate), exact at the four printed decimals for the day sizes involved. Pooled over the estimate's included days, both routes.
- **CUSUM h.** The search starts at the miss weight (any h below it alarms on the first miss) and steps by 0.01. Markov chain: 1,000 states plus the zero state, midpoint rule. Simulation: 100,000 runs, seed 20261214. If the two run lengths at the Markov h differ by more than 5%, h is also found by simulation and the larger is used.
- **Events.** Only `stopped_at` and `interpolated` events count; rows marked `missing` are missing.
- **Timetable versions.** Per the pre-outcome note 1, from MBTA's archive index (a tie on feed_start_date goes to the later publication time written inside feed_version, not the later letter); the stop events are rebuilt with the frozen `reconstruct_stop_events.run_day()` against each date's version, into a separate folder.

- **Departure-bias sensitivity (§5.2).** The pooled §3.3 span value is −0.371 min (Track B − agency record, n = 18,338; `INSTRUMENT_CHECK.md`), so the scored run passes `--dep-bias-s -22.26` and each departure is read as departure − bias (22.3 s later).
- **Archive index.** Read row by row (lines starting with two YYYYMMDD dates; first four fields), because some notes in MBTA's file hold unquoted line breaks.

## Blind guard

`bell_run.py` runs only with `--synthetic` or `--scored-run`. The scored run refuses to start without `analysis/OSF_TIMESTAMP.txt` (the OSF registration time of B4, R1 and the note), a code tag, and a clean working tree at that tag.

## Changes after review (2026-12-14, afternoon; still before any outcome)

A review read the code against the registered texts on 2026-12-14 and found the gaps below. All were fixed the same day, before any outcome. The text above is kept as first written; where it differs, this section governs.

**Fixes that bring the code back to the registered texts**
1. **First-STOPPED_AT sensitivity (§5.2).** It changes rule 1 only. An interpolated passage has no first-STOPPED_AT time, so its interpolated time (rule 2) is used under the sensitivity too. Before this fix such passages became "missing". `bell_core.arrival_of`.
2. **The 50% trips-seen share and the fallback (note 1)** use the trip IDs in the date's own collector file only. That is the instrument check's count, and `run_day`'s `trips_scheduled_seen` is recorded beside it. The next day's file is still read, but only for poll times and time-bounded presence near the end of the service day. The collector's service day runs to 03:00 ET (`gps_allday_collector.service_date`), so after-midnight positions are already in the date's own file.
3. **M1's switch at 20 (note 5)** counts misses, not misses with a later arrival observed. From 20 misses, the mean and 95th percentile carry 95% bootstrap intervals (misses resampled; B = 5,000; §1.4).
4. **Capture bound (note 2):** one day set per candidate trip (E1), and the E2 lines and M1 use their own trip's set. E3, each E4 day type and E5 each use their own included days. Never the union across trips.
5. **Blind guard.** `bell_scored.py` has no synthetic mode. `OSF_TIMESTAMP.txt` must name B4, R1 and the pre-outcome note with an ISO time. The tag must also be on the remote.
6. **Baseline coverage at each school stop (note 3)** comes from the instrument check's `C1_anchor` block, pooled over the arm's baseline school days. It is read in the scored run only, shown as context, and does not re-open acceptance.

**Robustness**
- **Departure bias** pinned in `bell_config.DEP_BIAS_S` = −22.26 s instead of typed on the command line. This replaces the `--dep-bias-s` instruction above.
- **CUSUM.** If p̂₀ ≤ 0.10, it is reported as undefined (q₁ would reach 1) instead of crashing. When simulation and Markov differ by more than 5%, the simulation h is searched in both directions from the Markov h; h is still the larger of the two.
- **Slot labels** come from the rounded reference minute. Two slots never share a label.
- **Every skipped input is listed**, never dropped silently:
  - days with a blank dismissal time (E3/E4);
  - a missing raw file (the scored run stops);
  - a missing instrument-check file or C3 block.
- **Archived timetables** must match `analysis/archive_manifest.csv` (name, md5, written after download).
- **The run record** holds:
  - the commit SHA and the OSF timestamp text;
  - md5s of the archive index, the manifest, the calendars, every raw file and every instrument-check file, and the event script;
  - Python, numpy and pandas versions.

**Choices disclosed (not bugs)**
- **IC-5 and IC-8** as above. IC-8's "next bus" means the planning trip and every trip scheduled after it, earliest actual arrival. A late bus scheduled earlier than the planning trip is not counted.
- **E5.** The denominator leaves out trips whose status can't be confirmed (listed and counted).
- **E3 route-level context** uses arrival deviation at the upstream stops (the event's arrival time), not departure.
- **Timetable ties** go to the later publication time inside feed_version.
- **What the code read besides synthetic data:**
  - the two school calendars;
  - MBTA's archive index (on 2026-12-14);
  - one line of `INSTRUMENT_CHECK.md`: the pooled §3.3 departure bias, −0.371 min;
  - the header and the two timestamp formats of one non-baseline raw file (2026-12-13, a Sunday).

  None of these is an outcome.

**Tests added**
- **`tests/test_review_fixes.py`:**
  - an interpolated passage under the sensitivity;
  - M1 at 20 misses;
  - capture varying by day, per trip;
  - the departure-bias sign;
  - ties (−1.0 min, p̂ = 0.95 and 0.80, 3.0%, a departure at the ready time, highest-p̂ ties);
  - slot labels;
  - an empty arm, and every window excluded;
  - a blank dismissal;
  - a hand-solved ARL reference (weights +1/−1, h = 2.5, q = 0.1: 1,020 by hand);
  - the undefined CUSUM;
  - anchor coverage.
- **`tests/test_bell_io_smoke.py`:** the data-loading path on hand-made collector files and a hand-made GTFS zip:
  - own-file trip IDs;
  - the fallback never taking the next day's service;
  - the frozen `run_day` and `load_events`;
  - C3 and C1_anchor;
  - the md5 manifest.
- **Guard tests** run in-process against a temporary timestamp path, so they still pass once the real timestamp is committed.

## Points added 2026-12-15, before the scored run

A second reading of the code against the registered texts on 2026-12-15 found the points below. Items 1–11 are disclosed, not changed: the code computes them as described. The study's author also checked the IC choices against the registered texts that day.

**Choices not stated above**
1. **M1's trip.** §1.4 defines M1 for the E2 planning trip. The code uses the trip the pre-outcome note (4(a)) sets for monitoring. For Arm A that is the E2 planning trip when a candidate trip has p̂ ≥ 0.95; otherwise the latest trip with p̂ ≥ 0.80; otherwise the trip with the highest p̂ (ties: the earlier trip). For Arm B it is the 07:22. When a trip meets 19 in 20, both definitions give the same trip.
2. **M1 under the walk sensitivity** (4 and 8 min) keeps the main analysis's trip.
3. **The afternoon window under the sensitivities.** Under the ready-time (+5, +10 min) and walk sensitivities, the §3.4 afternoon window, which decides whether a collector gap excludes a day from E3 and E4, stays at the registered ready time.
4. **E3's route-level context line (Arm B)** uses arrival times and is not re-computed under the first-STOPPED_AT sensitivity. E3's main estimate uses departures.
5. **Capture bounds for E4 and M1** are printed as context; §3.3 places the bound beside the shares (E1, E2, E3, E5).

**Registered items not produced by version 1.0 (both added for run 2)**
6. **The mirror pairs** (§1.3 secondary; §7 exploratory) are not computed by version 1.0.
7. **The E4 reliability buffer** (95th percentile − median) has no 95% interval in version 1.0; the median, 90th and 95th percentiles have bootstrap intervals.

**Inputs read before the scored run, beyond the list above**
8. The 14 archived timetable files (downloaded 2026-12-14; zip test, feed dates and version checked; md5s in `archive_manifest.csv`).
9. The field names of the instrument check's per-day files (`C3`: `n`, `miss_rate`; `C1_anchor`: `crossings`, `captured`), taken from the instrument-check script, not from a per-day file.

**Limits of the tests**
10. Some checks compare fixed numbers instead of running the code path (the departure-bias sign, the exact −1.0 min and 3.0% ties). No test covers the simulation search for h when the two run lengths differ by more than 5%, the guard's remote-tag and clean-tree checks, or the I-MR centre and limits. If the simulation branch for h runs in the scored run, h is checked by hand before it is reported.
11. M1's mean and 95th percentile leave out miss days with no later arrival observed (listed). Near 20 misses, the 95th percentile's bootstrap interval is imprecise.

**Changed on 2026-12-15 (no estimate affected)**
- Local folder paths were removed from the code. The scored run takes its folders from `--project` and `--raw-dir` (or `BELL_PROJECT_DIR` and `BELL_RAW_DIR`); the instrument-check folder defaults to `<project>/trackB_pilot_metrics`. The synthetic tests read the two school calendars from `BELL_PROJECT_DIR`.
- Wording in code comments was edited for public release, and one test file was renamed `tests/test_review_fixes.py`. No logic changed.


## Run 2: choices fixed on 2026-12-16, before run 2

Run 1 (tag `bell-analysis-v1.0`, 2026-12-15) did not produce several registered items, and one departure rule did not follow the registered text. Run 2 completes the analysis. `RULES.md` lists every registered rule with its code, test and output.

**What had been seen when these choices were made.** Run 1's results: E1–E5, M1, the sensitivities and the monitoring set-up. Also checks of departures at stop 72 and of "stopped" records made after run 1. **What had not been computed:** S2, S3, S4, S5, the mirror pairs, and the monthly re-checks for October to December.

| # | Where | Registered text | Choice in the code |
|---|---|---|---|
| IC-11 | S2–S4, event time | "event time − scheduled time" | the arrival; at a trip's first stop, the departure, because the bus waits there before it starts. All baseline school days; visits with no event are counted, not filled in |
| IC-12 | S3 percentiles | "95% interval" | day-clustered bootstrap with B = 1,000 (shares and S2 use 5,000) |
| IC-13 | headway | "time between consecutive operated trips' events at a stop" | buses in the order they actually came. A headway is left out and counted if a trip scheduled between the two buses has no event and isn't confirmed absent |
| IC-14 | S2 | "actual expected wait E[H²]/(2E[H]) minus scheduled expected wait, by period" | pooled over all Route 1 stops; a headway belongs to the later bus's period. The scheduled side covers the same stretches as the actual side: between two observed buses, if any trip has no event and isn't confirmed absent, every scheduled headway of that stretch is left out too. Where the only trips without an event are confirmed absent, all scheduled headways stay, so their absence counts as excess wait |
| IC-15 | S4 | "differences in predicted probability" | the day and stop spreads are fitted by Laplace-approximate maximum likelihood; at given spreads the fixed and random effects are fitted together (lme4's `glmer` with `nAGQ = 0`, not its default). Each observed day-and-stop cell is set to each period in turn, keeps its own fitted day and stop effects, and is weighted by its visits. Intervals by the delta method at the fitted spreads. "Materially different" is tested two-sided so that it matches the 95% interval rule |
| IC-16 | E1, bus short of the stop | §1.4 "a trip that never reaches the stop counts as a miss"; §4 "missing if not observed" | a trip with no event at the stop, seen on its route more than 40 m short of the stop at or after the deadline and not ahead of it before then, had not arrived by the deadline. It is a **miss** (`SHORT_AT_DEADLINE`; amendment R2): §1.4 governs, and the bus is known not to have made it. This replaces IC-5 for such trips. Run 1 counted them as missing; that result is printed beside. Reports off the mapped route don't count as seen, nor do reports already tagged to a later stop. If another bus also reported on the trip, the trip stays missing, with that reason, because the other bus may have made it. The reconstruction reads the bus with the most reports. Every other trip with no event stays missing under either reading, and is counted by reason: last seen more than 40 m short before the deadline (it may have broken down, which would be a miss, or arrived unseen); seen past the stop by the deadline without an event (it made it, but §3.2 gives it no arrival time); reports too far apart across the deadline. So this reading can only lower E1 |
| IC-17 | Mirror pairs | "reported as secondary" | the same definitions, walk and windows at the other two stops; E1–E4 and M1; labelled exploratory (§7). Arm B's monitored-trip rule falls back to E2's order, because no trip is registered there |
| IC-18 | S5, Arm B | "delay = trip effect + day effect + residual", one trip | one bus a day gives one delay a day. The registered model is written with the day effect summed out (same priors, same likelihood), because sampling it day by day did not pass the registered check on generated data. With one bus a day, a bad day and ordinary scatter are hard to tell apart, so the bad-day figure leans on the priors; the result says so. For either arm, a figure whose fit still misses the check after the registered doubling is reported as not settled, never quoted |
| IC-19 | S4, no estimate possible | "otherwise it is not settled" | a period whose checkpoint visits are all on time, or none, has no finite estimate. It stays out of the fit; its counts of visits and days are shown and its pairs are "not settled". Those pairs stay in the Benjamini–Hochberg adjustment with p = 1, so leaving a period out never makes another call easier. A fit that did not converge, or with an effect running to infinity (beyond 10 on the logit scale), makes no call |
| IC-20 | S4, buses that are late at stop after stop | §5.7: never "pool arrivals as if independent" | the registered model stays. Beside every pair: the same difference refitted on resampled whole days (1,000 resamples, spreads held at their fitted values), and whether the interval rule gives the same call there. A call that day resampling does not back is reported with that fact. A resample that holds no day of a period is skipped for that period's pairs, and the number used is printed. Nothing is resampled when the fit makes no call |
| IC-21 | S2–S4, first and last stops | "pooled over the route's stops", "at reconstructed stops" | all stops in the main figures; the same three without stops where a trip starts or ends, beside them, labelled exploratory |

**Other fixed details**
- **Collector gap.** `GAP_BASIS` says whether a gap is time between requests ("polls") or time between position reports on either route ("positions"). The collector writes a row only when a bus has a new report, so a request that brought nothing new leaves no trace: "requests" here means requests that brought at least one new report. A feed that goes silent therefore shows as a gap under both readings; they differ when reports arrive late, with older times. **Run 2 uses positions** (amendment R2). Run 1 used requests, and a saved row carries the time its request was first sent, also when that attempt failed and a retry brought the data. On the morning of 2026-11-06 the collector lost its connection: no position was recorded from 08:50:21 to 09:02:11 (11.8 minutes), but a failed attempt stamped 08:58:36 made the gap look like 8.2 and 4.7 minutes. That morning is now left out in both arms. The rest of the rule stands as posted before run 1: a gap over 600 s that *overlaps* a window excludes it, however much of it lies inside (for Arm A, 9.6 of the 11.8 minutes). Every candidate trip of both arms had been seen to arrive on time before the gap began. No other school-day window in the baseline changes. The choice also decides which unseen trips count as confirmed absent (E5), above all near the start and end of service; the output lists the absent and the unconfirmed trips under each reading. The result under the other reading is printed beside the main one.
- **Added intervals** use their own random seeds, so run 1's intervals are reproduced draw for draw where the inputs are the same.
- **E3 context line** is also shown without each trip's first stop, where a "stopped" report can be posted before the bus reaches the stop.
- **E5.** A bus seen only at its first stop still counts as operated, as registered. Such trips are counted and listed.
- **Departure-bias sensitivity** keeps run 1's pinned value (−22.26 s). It was pooled over the pilot span before the departure fix. The fix changed 10 of 66,950 departures on those days, and no other column.
- **Amended rule (a), checked on the pilot days before any use.** It changed 25 trips of the 12 days. Read by hand against the position reports, 16 were right. The other 9 were real stops at stop 774 on Route 52, which is 30 m from the first stop and so inside the 150 m circle. Stops within 150 m of the trip's first stop now never start a second reading, and keep their first reading where it found an event. There was no fresh test: the exemption was made and checked on the same trips. None of the four school stops is that close.
- **Weather file.** NOAA publishes with a delay of about ten days. Days without a record are listed, never read as dry.
- **Comments and default folders.** Some code comments and default folder paths were reworded or removed on 2026-12-16. No logic changed by that.
- **Known limit.** A departure read as the crossing of 15 m past the stop can fall a few seconds before the first "stopped" report, because the crossing may start in the interval that ends at that report. The registered text allows it. It is not changed.
- **S4** treats visits as independent given the day and the stop. Visits by the same bus are more alike than that, so its intervals can be much too narrow: on generated data where a late bus tends to be late at every stop, the model's 95% intervals covered the truth 78% of the time and the day-resampled ones 94%; at a true difference of 5 points, "similar" was called in 17% of data sets, and in 4% when day resampling had to agree (`test_s4_coverage.py`, 100 data sets). The model is the registered one; IC-20 shows the day-resampled interval beside it.
- **First stops in the monitoring chart.** The I-MR chart measures a trip's first stop by its arrival (IC-10), S3 and S4 by its departure (IC-11). Monitoring uses the arrival, as in run 1 (amendment R2). Route 52's new chart (amendment R3) uses the arrival too. The limits with departures are printed for information only.
- **A passage read between two reports** takes its departure at the stop, not 15 m past it: a few seconds earlier than §3.2 rule 3's crossing at normal speed, more for a bus that creeps. Unchanged from the registered script, and stated in amendment R2.
- **An off-route report between two good ones** breaks the pair: the passage is then missing even if the two good reports are under 90 seconds apart. Unchanged from the registered script, and stated in amendment R2.
- **The capture bound and the monthly checks** use the instrument check run on this run's own rebuilt events, each day with its own timetable, weekends included. Run 1 read the daily check files, whose events came from whichever timetable was on file that day and from the departure rule before its fix. Both sets of daily figures are listed in the result. The bound shown beside the amended results is the registered events' bound: a real stop that amended rule (a) loses is not counted in it.
- **A trip that served the same stop twice** would be counted twice, because events are matched by trip and stop. No Route 1 or 52 trip does in any of the 14 timetables; the run stops if one ever does.
- **If the run stops before both arms are written,** nothing in its folder is read or quoted. The folder is renamed, kept and logged with the reason, and the run starts again from the beginning at the same tag.
- **After the run,** `compare_runs.py` lists every figure that differs between run 1 and run 2. The cause of each is filled in by hand.

## Route 52's daily chart: choices fixed on 2026-12-17, before monitoring

Amendment R3 replaces Route 52's registered daily chart, whose limits (−10.7% and 107.2%) no day could cross. The new chart is in `bell_daily_chart.py`. No file behind the published first read changed, and Route 1 keeps its registered chart.

**What had been seen.** All baseline results, as amendment R3 says. No value of this chart had been calculated for any school day after December 10.

**Check.** On the 28 baseline mornings the code gives the figures in the amendment: a mean of 46.9% beside the registered 48.3%, November 24 at 28.2% beside 66.3%, no other day changed, a lowest level of 39.1%, and no signal. `tests/test_daily_chart.py` repeats this from the published daily shares.

**Not in this repository.** The simulations behind amendment R3's false-alarm rate and its days-to-signal figures (its section 5) are not published here yet. The chart itself doesn't use them.

| # | Where | Amendment R3's text | Choice in the code |
|---|---|---|---|
| IC-22 | The same trips | "the same nine morning-window trips run within 2 minutes of their baseline times" | the same number of trips in each direction, serving the same stops in the same order, with every scheduled arrival within 2.0 minutes of its time on October 26. Whole trips are compared, also the visits outside the window |
| IC-23 | When the trips are checked | "the limit carries over only if …" | on the first school day of every timetable file, so a corrected file is checked too. If the trips differ, the chart stops and stays stopped until a new dated amendment. Every day's own result (`same_trips`) is printed |
| IC-24 | A new timetable | "Z restarts at 48.26%" | a new season's timetable, by its first and last day (`TIMETABLES` in the code), not by the season's name inside MBTA's file, which can change weeks before the timetable does. A corrected file within a season does not restart the level. A date with no timetable listed stops the program |

**Other fixed details**
- **Visits** are those scheduled from 06:15 up to, and not including, 09:15, as in the registered chart. An absent trip counts only its visits inside the window.
- **A confirmed-absent trip** is found by the same code as E5 (`Presence.status`).
- **The level** is not rounded before it is compared with 30.0.
