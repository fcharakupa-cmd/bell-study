# Every registered rule, and where the run-2 code carries it out

Line numbers are those of the frozen pre-registration (2026-10-21). Status: **same** = unchanged from run 1 · **fixed** = run 1 did not follow the text · **added** = run 1 did not produce it · **reading** = the text leaves it open or says two things; amendment R2 fixes which reading is used, and the other is shown beside it · **elsewhere** = registered, but not part of this analysis run.

| Line | Registered rule | Code | Test | Output | Status |
|---|---|---|---|---|---|
| 37, 45–51 | Mirror stop pairs, both arms, secondary | `bell_run.mirror`, `ARMS_MIRROR` | test_run2 | `mirror` | added |
| 53 | A 95% interval on every estimate | see each row; E4 buffer `e4_buffer_interval`; E3 context `e3_context_interval` | test_run2 | `secondary.E4_buffer_boot95`, `secondary.E3_context_interval`; the same two in `mirror` | added |
| 57, 65 | E1 | `bell_core.e1_outcomes`, `e1_estimates` | test_bell_core | `E1` | same |
| 57 vs 185 | A bus seen short of the stop at or after the deadline: miss, or missing | `list_short`, `e1_outcomes(short, short_is)`, `SHORT_AT_DEADLINE` | test_run2 | `E1`, `E1_days_by_reason`; the other reading in `other_readings` | reading: **miss**; run 1 used missing |
| 58, 66 | E2 | `bell_core.e2` | test_bell_core, test_review_fixes | `E2` | same |
| 59, 67–69 | E3 and its route-level context | `e3`, `e3_context` | test_bell_core | `E3`, `E3_context` | same |
| 60, 70 | E4, by dismissal type | `e4`, `day_type` | test_bell_core | `E4` | same; a dismissal time still "TBD" no longer stops the code |
| 61, 71 | E5 | `e5`, `Presence.status` | test_bell_core | `E5`; trips seen only at their first stop are listed beside it | same |
| 62, 72 | M1 | `m1`; its trip by pre-outcome note 4(a) | test_bell_core, test_review_fixes | `M1` | same as run 1 (a reading, disclosed before run 1) |
| note 5 | M1 with fewer than 20 misses: each one listed, median and range | `m1` | test_bell_core | `M1` | same |
| 74 | A trip is pooled only while its scheduled time moves 2 minutes or less | `assign_slots` | test_bell_core | `E1_slots` | same |
| 74 | Trip lists for each new timetable, posted before its first school day | `rating_trip_list.py` | reuses the E1 and E3 rules | a dated note | added; the winter note is late |
| 77 | Periods | `bell_secondary.period_of` | test_run2 | used by S2–S4 | added |
| 78, 215 | S1 | — | — | January card (amendment R1) | elsewhere |
| 79 | S2 | `headways`, `s2` | test_run2 | `secondary.S2` | added |
| 80 | S3 | `passages`, `s3` | test_run2 | `secondary.S3` | added |
| 81, 212–213 | S4 | `glmm_binomial`, `pair_verdicts`, `s4` | test_run2, test_s4_coverage | `secondary.S4` | added |
| 82, 218–219 | S5 | `bell_s5` | test_run2; the PyMC fit in test_s5_fit | `secondary.S5` | added |
| 219 | PyMC version pinned in `requirements.txt` | `requirements.txt` (6.5.0); the run refuses another version | test_run2 | `run.pymc` | **fixed** |
| 104, note 1 | Timetable version matched to each date, with the 50% trips-seen fallback | `bell_io.version_map`, `schedule_for` | test_bell_io_guard, test_bell_io_smoke | `run.versions` | same |
| 119–122 | Arrival; first "stopped" time kept as a sensitivity | `run_day` rule 1 | test_run2, test_bell_io_smoke | events | same |
| 123–125 | Interpolated passage, reports at most 90 s apart | `crossing` | test_bell_io_smoke | events | same |
| 126–127 | Departure = the first report beyond the stop | `run_day` rule 3 | test_run2 ("beyond") | events | **fixed** |
| 128 | Trips with no match set aside and counted | `run_day` | — | `trips_unmatched` | same |
| 132–145 | Instrument acceptance | `pilot_instrument_check.py` | — | instrument check | elsewhere |
| 145 | Capture odds ratio and interval, every month | `bell_monthly.recheck` on this run's rebuilt events, weekends included | test_run2, test_scored_rehearsal | `monthly_instrument_rechecks` | added |
| 145, note 2 | Capture bound beside every share | `capture_bound`, from the instrument check run on this run's rebuilt events | test_bell_core, test_scored_rehearsal | `capture_bound` in the main, mirror, amended and other-reading results | **fixed**: run 1 read the daily check files |
| 146, note 3 | Coverage at the four school stops over the baseline, as context; flags strictly above 3% | `run_arm(anchor)`, `FLAG_PCT` | test_bell_core, test_review_fixes | `anchor_coverage_context` | same |
| 157 | 12-day re-check of each new timetable | `pilot_instrument_check.py` | — | Dec 13–24, next card | elsewhere |
| 163–166 | Days excluded for a collector gap over 10 minutes | `window_gap`, `GAP_BASIS` | test_bell_core, test_run2 | listed per estimate; the other reading in `other_readings` | reading: **position reports**; run 1 used requests |
| 169 | Weekday mix | `weekday_mix` | test_run2 | `secondary.weekday_mix` | added |
| 188 | Wait from the first actual departure after the ready time | `e4` | test_bell_core | `E4` | same |
| 191 | Headway, actual against scheduled | `headways` | test_run2 | `secondary.S3` | added |
| 192, 116 | Rain and snow flags (annotation) | `weather_flags`, `bell_io.load_noaa` | test_run2 | `secondary.weather` | added |
| 197–199 | Wilson, week-block bootstrap, 3% flag | `e1_estimates` | test_bell_core | `E1` | same |
| 200–203 | Data-gap bounds | `sgap_verdict` | test_bell_core | `S_gap` | same |
| 205–207 | Sensitivities: first "stopped" time, walk, ready time, departure bias | `run_arm` | test_bell_core, test_review_fixes, test_run2 | `sensitivities` | same; E3's early-share line under the first "stopped" time **added** |
| 206 | Monthly arrival and departure bias | `bell_monthly.recheck` | test_run2 | `monthly_instrument_rechecks` | added |
| 209–210 | E3, E4, E5 missing rules and bootstraps; each absent trip confirmed | `e3`, `e4`, `e5` | test_bell_core, test_run2 | `E3`, `E4`, `E5`; `E5.absent_trips` lists each one | same; the list **added** |
| 221 | Arrivals never pooled as if independent | week blocks and day clusters in E1, E3, E5, S2, S3; `by_day_resampling` beside S4 | test_run2, test_s4_coverage | `secondary.S4.pairs[].day_resampled` | S4: added |
| 222 | No bare p-value; no similarity claim without a margin | `pair_verdicts` prints interval, both p-values and the call together | test_run2 | `secondary.S4.pairs` | added |
| 224–225, note 4 | Monitoring set-up: which trip, CUSUM and I-MR | `monitored_trip`, `cusum_h`, `imr_limits` | test_bell_core, test_review_fixes, test_run2 | `monitored_trip`, `CUSUM`, `IMR`; `IMR_first_stops_by_departure` beside it | same. **Route 52's I-MR chart is replaced for monitoring by amendment R3** (next row). Its mean and limits stay in the results |
| 225, amendment R3 | Route 52's daily chart for monitoring: a running average that counts confirmed-absent buses as not on time, starts at 48.26% and signals at 30.0% or lower | `bell_daily_chart.day_point`, `run_chart`, `same_trips` | test_daily_chart | `route52_daily_chart.json`, `.csv`; the registered share is printed beside each day | **amended** (R3, filed 2026-12-17, before monitoring started) |
| 232, 240–243 | The card's wording and the "first read" label | — | — | the published card | elsewhere |
| 238 | Disagreement with the companion study: both shown, with the design reason | — | — | the published card | elsewhere |
| 246 | Analysis code and stop events published after the baseline | — | — | GitHub tag and Zenodo; the registered event files of run 2, with the amended ones beside them | elsewhere |
| 247 | Changes only by dated amendment | `bell_run.guard` (amendment R2's own filing time and OSF id; the tag's commit on the remote) | test_bell_io_guard, test_run2 | the run refuses to start | fixed for run 2 |
| 250 | Mirror pairs, weather and analyses not listed in section 5 labelled exploratory | `bell_run.secondary`, `mirror` | test_run2 | `label` on each | added |
| 252 | Interpolated share and off-shape reports at the four school stops | `run_day`, `school_stop_quality` | test_run2 | `secondary.school_stop_quality` | added |

**Not a registered rule, labelled exploratory:** `E1_days_by_reason`, two extra E5 lines and the monitoring limits with departures (listed under `not_registered`), trips seen only at their first stop, buses moving against their route near a school stop, and E3's early-share line without first stops.

**Not a registered rule, shown beside the registered result:** the two amended stop-event rules (`run_day(amended=True)`, output `amended_rules`), and each bus's "early", "not early" or "can't tell" (`e3_certainty`).
