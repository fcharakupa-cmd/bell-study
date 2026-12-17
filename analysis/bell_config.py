"""bell_config.py -- The Bell Study: the two arms as registered (pre-registration 2026-10-21, sections 1.3, 1.4, 3.4, 5.2).

Every value here is copied from the frozen pre-registration. Nothing is tuned. Times are Eastern (the school's clock).
"""

ARMS = {
    "A": {
        "name": "Arm A - frequent route (Route 1, Prospect Hill Academy HS)",
        "route": "1",
        "calendar": "school_calendar_PHA_HS_2026-27.csv",
        "stop_am": "102",            # alighting, toward Harvard (section 1.3)
        "stop_pm": "72",             # boarding, toward Nubian
        "walk": 6.0,                 # minutes, both directions
        "walk_sens": [4.0, 8.0],     # section 5.2
        "ready_sens": [],            # Arm B only
        "cand_from": "07:00",        # E1 candidates: scheduled to reach stop_am from cand_from to the deadline (inclusive)
        "regular_dismissal": "15:19",
        "wed_dismissal": "13:00",
        "am_window": ("06:45", "09:00"),            # section 3.4
        # section 3.4 dismissal window: 15:15-16:30, or 12:55-14:00 on early-release days
        "pm_window_regular": ("15:15", "16:30"),
        "pm_window_early": ("12:55", "14:00"),
        # E3 trips: scheduled to depart stop_pm from the ready time to the end of the dismissal window (15:25-16:30; Wed 13:06-14:00)
        "e3_end_regular": "16:30",
        "e3_end_early": "14:00",
        "e3_mode": "window",
        "early_context": "all",      # E3 route-level context: AM-peak passages at all reconstructed stops
    },
    "B": {
        "name": "Arm B - infrequent route (Route 52, Oak Hill Middle School)",
        "route": "52",
        "calendar": "school_calendar_NPS_OakHill_MS_2026-27.csv",
        "stop_am": "85371",          # alighting, toward Dedham Mall / Charles River Loop
        "stop_pm": "84921",          # boarding, toward Watertown Yard
        "walk": 1.0,
        "walk_sens": [3.0, 5.0],
        "ready_sens": [5.0, 10.0],   # ready time + 5 and + 10 min (section 5.2)
        "cand_from": "06:30",
        "regular_dismissal": "14:20",
        "wed_dismissal": "13:35",
        "am_window": ("06:15", "09:15"),
        # section 3.4: from 5 min before the ready time to 30 min after the second scheduled departure after it
        "pm_window_regular": None,
        "pm_window_early": None,
        "e3_mode": "first_two",      # E3: the first two scheduled departures after the ready time
        "registered_trip": "07:22",  # E1/E2/M1/CUSUM: the fall rating's one candidate (section 1.4 Arm B)
        "early_context": "upstream", # E3 context: Route 52 AM passages at reconstructed stops upstream of the school
    },
}

PERIODS = [("early", "00:00", "06:30"), ("am_peak", "06:30", "09:00"), ("midday", "09:00", "15:00"),
           ("pm_peak", "15:00", "18:30"), ("evening", "18:30", "99:00")]   # section 1.5, start inclusive, end exclusive

GAP_EXCLUDE_S = 600          # section 3.4: a collector gap > 10 min inside a window excludes the day for that window
ABSENT_PAD_S = 1800          # section 1.4 E5: scheduled span +/- 30 min
EARLY_MIN = -1.0             # E3: departure < scheduled - 1 min
ONTIME = (-1.0, 5.0)         # on time = -1 ... +5 min (section 1.5 S3, section 5.8 I-MR)
FLAG_PCT = 3.0               # pre-outcome note 3: "missing > 3%" = strictly above 3.0%
P_LINES = (0.95, 0.80)       # E2: 19 in 20, 4 in 5
POOL_MOVE_MIN = 2.0          # section 1.4: a trip is pooled across ratings only if its scheduled time moves <= 2 min
B_BOOT = 5000                # sections 5.1, 5.3
SEED = 20261214
SMALL_N = 20                 # E4 types and M1: fewer than 20 -> median and range only
CUSUM_ARL0 = 360             # section 5.8
CUSUM_SHIFT = 0.10
CUSUM_P0_CAP = 0.98
CUSUM_STATES = 1000          # pre-outcome note 4(b): at least 500 states
CUSUM_SIM_RUNS = 100_000
CUSUM_SIM_TOL = 0.05
BASELINE = {"A": ("2026-10-26", "2026-12-09"), "B": ("2026-10-26", "2026-12-10")}   # section 3.5
FALL_RATING_END = "2026-12-12"
DEP_BIAS_S = -22.26          # section 5.2 departure-bias sensitivity: pooled section 3.3 span value, Track B - agency = -0.371 min
                             # (INSTRUMENT_CHECK.md, n = 18,338); each departure is read as dep - DEP_BIAS_S (22.3 s later). Pinned
                             # here, not typed on the command line (review 2026-12-14).
# Two readings fixed by amendment R2, after run 1's results were seen. The result under the other reading is printed beside each. Set to
# None, the scored run refuses to start.
SHORT_AT_DEADLINE = "miss"   # a bus still tracked short of the morning stop at the deadline, with no event there: "miss" (section 1.4:
                             # "a trip that never reaches the stop counts as a miss") or "missing" (section 4: "missing if not observed")
GAP_BASIS = "positions"      # section 3.4 "collector gap": "polls" (time between requests) or "positions" (time between position reports).
                             # A row carries the time its request was first sent, also when that attempt failed and a retry brought the
                             # data, so requests can hide a gap (2026-11-06 morning)
ARMS_MIRROR = {              # section 1.3: the mirror stop pairs, secondary, labelled exploratory (section 7)
    "A": {"stop_am": "72", "stop_pm": "102"},
    "B": {"stop_am": "84921", "stop_pm": "85371"},
}
ARCHIVE_MANIFEST = "archive_manifest.csv"   # name,md5 of every archived timetable the scored run may use (written after download)
