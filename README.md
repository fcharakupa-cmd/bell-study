# The Bell Study

**Can a student count on the bus to make first bell, and to get home after dismissal?**
A pre-registered, GPS-based study of two school trips in the 2026–27 school year: a frequent route (MBTA Route 1, Cambridge, MA) and an infrequent route (MBTA Route 52, Newton, MA).
Part of the *Transit Reliability Series* by Faith Charakupa. Independent analysis. The MBTA's open data is used to test the method.

> **Status, December 2026: the first read is out.** It covers 30 school days on each route (October 26 to December 9 on Route 1, to December 10 on Route 52). Monitoring starts on Monday, December 21, 2026.
> These are early results from one fall. They don't cover winter.

- **Registration and amendments:** [osf.io/wst5p](https://osf.io/wst5p)
- **Data and full results:** [doi.org/10.5281/zenodo.25363922](https://doi.org/10.5281/zenodo.25363922)
- **Method and updates:** [transit-reliability-analytics.pages.dev/bell-study](https://transit-reliability-analytics.pages.dev/bell-study)

## First read
| | Route 1 (frequent) | Route 52 (infrequent) |
|---|---|---|
| Bus to plan on | the 7:32 | the 7:22, the only one before the bell |
| Made the bell | 27 of 28 mornings, 96.4% [82.3–99.4] | 27 of 28 mornings, 96.4% [82.3–99.4] |
| Wait after school, half of regular days | 8.8 minutes or less [6.8–10.5] | 8.4 minutes or less [5.4–10.5] |
| Wait after school, about 1 regular day in 10 | 12.9 minutes or more [10.6–14.2] | 23.7 minutes or more [10.9–56.6] |

Brackets are 95% ranges. November 6 and 10 are left out of the mornings on both routes. If both were misses, each bus above falls to 90.0%, so the answer depends on the missing days. The dataset holds every registered result except S1, which comes with the January card (amendment R1). It also says which figures to read with care.

## Which version to use
| Tag | What it is |
|---|---|
| `bell-prereg-v1.0`, `bell-prereg-v1.0-B4` | the recording and instrument-check code, as registered |
| `bell-analysis-v1.0` | the first analysis run. It was incomplete, and its figures were not published |
| `bell-analysis-v2.0` | **the code that produced the published first read** |
| `bell-analysis-v2.1` | the same analysis code, plus Route 52's new daily chart for monitoring (amendment R3) and this page |

## What's here
| File | Purpose |
|---|---|
| `gps_allday_collector.py` | Records MBTA vehicle positions for Routes 1 and 52 all day (about every 20 seconds). |
| `reconstruct_stop_events.py` | Rebuilds each bus's arrival and departure at each stop from its positions. |
| `pilot_instrument_check.py` | Checks the recording against the agency's own record: coverage, timing, and whether late buses are missed more often. |
| `trackB_lamp_refresh.py` | Downloads the agency's record each day and runs that check. |
| `analysis/RULES.md` | Every registered rule, with the code, test and output that carry it out. |
| `analysis/IMPLEMENTATION_NOTES.md` | Every choice the registered text left open. |
| `analysis/OSF_TIMESTAMP.txt` | When each amendment was filed on OSF. |
| `analysis/bell_scored.py` | The analysis run. `bell_core.py`, `bell_secondary.py`, `bell_s5.py` and `bell_monthly.py` hold its parts. |
| `analysis/bell_daily_chart.py` | Route 52's daily chart for monitoring (amendment R3). |
| `analysis/tests/` | Tests on made-up buses with known answers. The daily chart is also tested on the published fall mornings. |

## Data sources and attribution
- MBTA V3 API (`api-v3.mbta.com`) vehicle positions; MBTA static GTFS; MBTA LAMP public exports (`performancedata.mbta.com`).
- **Data provided by MassDOT** and used under the **MassDOT Developers License Agreement**. This project is not affiliated with or
  endorsed by MassDOT, MBTA or DART, and makes no representation on their behalf.
- Data files are not kept here. The rebuilt stop events and the results are in the dataset named at the top of this page.

## Running
Python 3.11+; `pip install -r requirements.txt`. Each script's first lines show how to run it. Place `MBTA_GTFS.zip` (current MBTA GTFS) next to the recording scripts. Set their folders near the top of each script. Set `MBTA_API_KEY` to use a free MBTA API key.

Tests: `python -P analysis/tests/test_daily_chart.py`, and the same for the other test files.

## License
Code: MIT (see `LICENSE`). Data remains subject to the MassDOT Developers License.
