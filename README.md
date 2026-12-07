# Shade in the City: Street Trees, Heat, and Historic Redlining in NYC and LA

URP 535 Urban Informatics, Fall 2026 · Final Project, Track 2 · Kayla Sirefman and Sophie Jun

For each census tract we calculate street trees per street mile and join 2022 ACS median household income and percent non-white, the 1930s HOLC redlining grade, and a heat measure. We then compare tree density across income quartiles and HOLC grades, regress heat on trees, income and race, and flag "mirage" tracts that rank high for both trees and heat.

## Files

| File | What it is |
|---|---|
| `trees_pipeline.py` | Main script for both cities. Set `CITY` (`'NYC'` or `'LA'`) and `STOP_AFTER` (1 to 9) at the top. |
| `make_heat_la.py` (LA only) | Builds `heat_la.csv` from the CalEPA Urban Heat Island Index (2010 tracts) by assigning each 2020 tract the value of the nearest 2010 tract center. |
| `LA_tract_table.csv` / `NYC_tract_table.csv` | Final tract-level tables (one row per tract). |
| `LA_street_miles.csv` / `NYC_street_miles.csv` | Saved street miles per tract (step 4 is slow, so the script reuses this file). |
| `LA_run_log.txt` / `NYC_run_log.txt` | Everything the script printed on its last run. |
| `*_map_tree_density.png`, `*_map_mirage.png`, `*_charts_groups.png` | Figures used in the report. |

## Data sources

Large raw files are not stored in the repo. Download them into the project folder with these names:

| Data | Source | Save as |
|---|---|---|
| LA street trees | City of LA StreetsLA tree inventory (TreeKeeper), via github.com/stiles/la-trees (`data/municipalities/los-angeles-city/los-angeles-city.csv`) | `la_street_trees.csv` |
| NYC street trees | NYC Open Data, 2015 Street Tree Census | `nyc_street_trees.csv` |
| HOLC redlining maps | University of Richmond, Mapping Inequality (GeoJSON) | `holc_la/*.json`, `holc_nyc/*.json` |
| LA heat | CalEPA Urban Heat Island Index, "Census tract locations (latlon) and UHII" Excel file | `calepa_uhii.xlsx` |
| NYC heat | Yale/Mendeley census-tract urban heat island data set (`Census_geoid`, `UHI_summer_day`), read directly by the script | `heat_nyc.csv` |
| Tracts, places, roads | US Census TIGER/Line 2022, downloaded automatically with `pygris` | — |
| Income and race | 2022 ACS 5-year (B19013, B03002), downloaded automatically from the Census API | — |

## How to run

```
pip install geopandas pygris openpyxl mapclassify matplotlib-scalebar statsmodels
```

1. Get a free Census API key at api.census.gov/data/key_signup.html and save it alone in a file named `census_key.txt` in the project folder. **This file is listed in `.gitignore`; never commit it.**
2. For LA only: `python make_heat_la.py` to create `heat_la.csv`. NYC needs no extra step: save the Yale heat download as `heat_nyc.csv`.
3. In `trees_pipeline.py`, set `CITY` and `STOP_AFTER = 9`, then run `python trees_pipeline.py`.

NYC also reports average trunk diameter and the share of trees rated Good, since its tree census records them.

Steps: 1 trees, 2 tracts (LA: tracts at least half inside the City of LA), 4 street miles (Census roads S1200 and S1400), 5 trees per street mile, 6 HOLC grade (grade covering the largest share of the tract; under half graded = Ungraded), 7 income, race and heat join, 8 analysis, 9 figures.
