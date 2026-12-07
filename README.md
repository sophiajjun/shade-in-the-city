# Shade in the City: Street Trees, Heat, and Historic Redlining in NYC and LA

URP 535 Urban Informatics, Fall 2026 · Final Project, Track 2 · Kayla Sirefman (NYC) and Sophie Jun (LA)

For each census tract we calculate street trees per street mile and join 2022 ACS median household income and percent non-white, the 1930s HOLC redlining grade, and a heat measure. We then compare tree density across income quartiles and HOLC grades, regress heat on trees, income and race, and flag "mirage" tracts that rank high for both trees and heat. For NYC we also compare tree size (trunk diameter) and tree health (percent in good condition) across income quartiles and HOLC grades.

## Files

| File | What it is |
|---|---|
| `trees_pipeline.py` | Main script for both cities. Set `CITY` (`'NYC'` or `'LA'`) and `STOP_AFTER` (1 to 9) at the top. |
| `make_heat_la.py` | (LA) Builds `heat_la.csv` from the CalEPA Urban Heat Island Index (2010 tracts) by assigning each 2020 tract the value of the nearest 2010 tract center. |
| `LA_tract_table.csv` / `NYC_tract_table.csv` | Final tract-level tables (one row per tract). |
| `LA_street_miles.csv` | (LA) Saved street miles per tract (step 4 is slow, so the script reuses this file). |
| `NYC_run_log.txt` | (NYC) Everything the NYC run printed, step by step, saved by the script (tract counts, group tables, correlations, regression). |
| `*_map_tree_density.png`, `*_map_mirage.png`, `*_charts_groups.png` | Figures used in the report (NYC files start with `NYC_`, LA files with `LA_`). |

## Data sources

Large raw files are not stored in the repo. Download them into the project folder with these names:

| Data | Source | Save as |
|---|---|---|
| LA street trees | City of LA StreetsLA tree inventory (TreeKeeper), via github.com/stiles/la-trees (`data/municipalities/los-angeles-city/los-angeles-city.csv`) | `la_street_trees.csv` |
| NYC street trees | NYC Open Data, 2015 Street Tree Census (dataset `uvpi-gqnh`, 683,788 rows). Export as CSV. | `nyc_street_trees.csv` |
| HOLC redlining maps | University of Richmond, Mapping Inequality (GeoJSON). LA: city files. NYC: the national file `mappinginequality.json`; the script reads only the NYC area and uses its `grade` column. | LA: `holc_la/*.json`; NYC: `holc/mappinginequality.json` |
| LA heat | CalEPA Urban Heat Island Index, "Census tract locations (latlon) and UHII" Excel file | `calepa_uhii.xlsx` |
| NYC heat | Yale U.S. Surface Urban Heat Island database (Chakraborty et al., 2020, Mendeley Data, doi 10.17632/x9mv4krnm2.3), file `Census_UHI_US_Urbanized_recalculated.csv`. The script uses the `Census_geoid` column (2010 tract IDs) and `UHI_summer_day` (summer daytime surface heat island, °C), keeping the NYC counties. | `heat_nyc.csv` (GEOID, heat), built from the Yale file |
| Tracts, places, roads | US Census TIGER/Line 2022, downloaded automatically with `pygris` | — |
| Income and race | 2022 ACS 5-year (B19013, B03002), downloaded automatically from the Census API | — |

The NYC Heat Vulnerability Index was not used because it already includes green space, income and race, which would make the heat comparison circular.

## How to run

```
pip install geopandas pygris openpyxl mapclassify matplotlib-scalebar statsmodels
```

1. Get a free Census API key at api.census.gov/data/key_signup.html and save it alone in a file named `census_key.txt` in the project folder. **This file is listed in `.gitignore`; never commit it.** (If your copy of the script has `CENSUS_API_KEY = '...'` near the top instead, paste the key there and delete it before uploading to GitHub.)
2. For LA only: `python make_heat_la.py` to create `heat_la.csv`.
3. In `trees_pipeline.py`, set `CITY` and `STOP_AFTER = 9`, then run `python trees_pipeline.py` from inside the project folder. Use the Anaconda `python`, not a separate virtual environment. For NYC the run also writes `NYC_run_log.txt`.

Steps: 1 trees, 2 tracts (LA: tracts at least half inside the City of LA), 4 street miles (Census roads S1200 and S1400), 5 trees per street mile, 6 HOLC grade (grade covering the largest share of the tract; under half graded = Ungraded), 7 income, race and heat join, 8 analysis, 9 figures.

NYC step notes: 1 keeps living trees (about 652,000 of 683,788), 2 uses the 2,324 tracts in the five boroughs, 3 downloads ACS income and race (one request per county), 4 to 6 as above, 7 joins heat, 8 runs the analysis, 9 makes the figures.

## NYC notes and limits

- **Years differ:** trees are from the 2015 census, income and race from the 2022 ACS, HOLC grades from the 1930s.
- **Heat tract IDs:** the Yale heat file uses 2010 tract IDs and the project uses 2022 tracts, so about 20% of NYC tracts have no heat value and drop out of the heat analyses.
- **Heat measure:** satellite surface temperature (summer daytime, °C), not air temperature. It is not the same measure or unit as the CalEPA index used for LA, so compare the direction and strength of patterns across cities, not the values.
- **Mirage tracts (NYC):** top third in both trees per street mile and heat. About 9% of tracts, which is no more than the roughly 11% expected by chance if the two were unrelated.
- All results show association, not cause.
