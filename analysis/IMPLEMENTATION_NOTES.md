# BELL_02 analysis code: implementation choices (written 2026-12-14, before any outcome was computed)

The registered texts are the spec: the frozen pre-registration (2026-10-21), amendment B4, amendment R1 (option A; S1 on BELL_03) and the pre-outcome note (filed 2026-12-14). Where they leave a detail open, the code makes the choice below. Each is tagged `[IC-n]` in `bell_core.py`.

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
| IC-10 | I-MR | "morning-window on-time share (−1…+5 at reconstructed stops, trips scheduled in the arm's morning window)" | events at all reconstructed stops of the arm's route whose scheduled time at that stop is inside the §3.4 morning window; one value per included day; centre = mean; σ = MR̄/1.128; limits ± 3σ |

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

**Registered items not produced in BELL_02**
6. **The mirror pairs** (§1.3 secondary; §7 exploratory) are not computed by this version. If reported later, their code is a dated change.
7. **The E4 reliability buffer** (95th percentile − median) has no 95% interval; the median, 90th and 95th percentiles have bootstrap intervals.

**Inputs read before the scored run, beyond the list above**
8. The 14 archived timetable files (downloaded 2026-12-14; zip test, feed dates and version checked; md5s in `archive_manifest.csv`).
9. The field names of the instrument check's per-day files (`C3`: `n`, `miss_rate`; `C1_anchor`: `crossings`, `captured`), taken from the instrument-check script, not from a per-day file.

**Limits of the tests**
10. Some checks compare fixed numbers instead of running the code path (the departure-bias sign, the exact −1.0 min and 3.0% ties). No test covers the simulation search for h when the two run lengths differ by more than 5%, the guard's remote-tag and clean-tree checks, or the I-MR centre and limits. If the simulation branch for h runs in the scored run, h is checked by hand before it is reported.
11. M1's mean and 95th percentile leave out miss days with no later arrival observed (listed). Near 20 misses, the 95th percentile's bootstrap interval is imprecise.

**Changed on 2026-12-15 (no estimate affected)**
- Local folder paths were removed from the code. The scored run takes its folders from `--project` and `--raw-dir` (or `BELL_PROJECT_DIR` and `BELL_RAW_DIR`); the instrument-check folder defaults to `<project>/trackB_pilot_metrics`. The synthetic tests read the two school calendars from `BELL_PROJECT_DIR`.
- Wording in code comments was edited for public release, and one test file was renamed `tests/test_review_fixes.py`. No logic changed.
