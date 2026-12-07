# Shade in the City: street trees, heat, and historic redlining
# One script for both cities. Set CITY = 'NYC' (Kayla) or CITY = 'LA' (Sophie).
# Run it one STEP at a time: set STOP_AFTER to the step you want, run, and check the printout.
# Everything printed is also saved to <CITY>_run_log.txt.
# Census API key: save it alone in census_key.txt next to this script (never put it in the code).

import datetime
import glob
import os
import sys
import numpy as np
import pandas as pd
import geopandas as gpd
import requests
import matplotlib.pyplot as plt
import statsmodels.formula.api as smf
from shapely import make_valid
from matplotlib_scalebar.scalebar import ScaleBar

# ----------------------------------------------------------------------
# SETTINGS: the only part that changes between cities
# ----------------------------------------------------------------------
CITY = 'LA'           # 'NYC' or 'LA'
STOP_AFTER = 9        # run steps 1..STOP_AFTER, then stop
YEAR = 2022           # ACS 5-year and tract year (keep the same in both cities)

CONFIG = {
    'NYC': dict(
        state='NY', state_fips='36',
        counties=['005', '047', '061', '081', '085'],   # Bronx, Kings, New York, Queens, Richmond
        crs='EPSG:32618',                                # UTM zone 18N, meters
        tree_file='nyc_street_trees.csv',                # NYC Street Tree Census (csv from NYC Open Data)
        lat_col='latitude', lon_col='longitude',
        status_col='status', status_keep='Alive',        # drop stumps and dead trees; set status_col=None if none
        holc_files='holc_nyc/*.json',                    # HOLC files from Mapping Inequality
        heat_file='heat_nyc.csv',                        # Yale UHI download (Census_geoid, UHI_summer_day) or GEOID, heat
    ),
    'LA': dict(
        state='CA', state_fips='06',
        counties=['037'],                                # Los Angeles County
        crs='EPSG:32611',                                # UTM zone 11N, meters
        tree_file='la_street_trees.csv',                 # StreetsLA TreeKeeper inventory via github.com/stiles/la-trees
        lat_col='latitude', lon_col='longitude',         # checked: matches the LA file
        status_col=None, status_keep=None,
        drop_col='trees_spec',                           # species column also marks empty sites, stumps and dead trees
        drop_words=['VACANT', 'STUMP', 'DEAD'],          # these rows are not living trees
        city_place='44000',                              # City of LA place code: the tree inventory covers only the city
        holc_files='holc_la/*.json',
        heat_file='heat_la.csv',                         # columns: GEOID, heat
    ),
}
cfg = CONFIG[CITY]
M_PER_MILE = 1609.34


# ----------------------------------------------------------------------
# STEP 1. Tree points
# ----------------------------------------------------------------------
def load_trees(cfg):
    trees = pd.read_csv(cfg['tree_file'], low_memory=False)
    print('Rows in tree file:', len(trees))
    print(list(trees.columns))        # look at this list: are the lat/lon names right?

    # keep living trees only, if the file has a status column
    if cfg['status_col']:
        trees = trees[trees[cfg['status_col']] == cfg['status_keep']]

    # LA: drop vacant planting sites, stumps and dead trees
    if cfg.get('drop_col'):
        label = trees[cfg['drop_col']].fillna('').str.upper()
        not_tree = label.str.contains('|'.join(cfg['drop_words']))
        print('Rows dropped as vacant/stump/dead:', int(not_tree.sum()))
        trees = trees[~not_tree]

    # make the coordinates numeric, drop missing and zero values (same cleaning as Lab 6)
    trees = trees.assign(
        lat=pd.to_numeric(trees[cfg['lat_col']], errors='coerce'),
        lon=pd.to_numeric(trees[cfg['lon_col']], errors='coerce'),
    ).dropna(subset=['lat', 'lon'])
    trees = trees[(trees['lat'] != 0) & (trees['lon'] != 0)]

    trees_gdf = gpd.GeoDataFrame(
        trees, geometry=gpd.points_from_xy(trees['lon'], trees['lat']), crs='EPSG:4326'
    ).to_crs(cfg['crs'])
    print('Trees kept:', len(trees_gdf))

    # NYC's tree census also has trunk size and health; keep them when the file has them
    keep = ['geometry']
    if 'tree_dbh' in trees_gdf.columns:
        trees_gdf['tree_dbh'] = pd.to_numeric(trees_gdf['tree_dbh'], errors='coerce')
        keep.append('tree_dbh')
    if 'health' in trees_gdf.columns:
        keep.append('health')
    return trees_gdf[keep]


# ----------------------------------------------------------------------
# STEP 2. Census tracts
# ----------------------------------------------------------------------
def load_tracts(cfg, year=YEAR):
    from pygris import tracts
    tr = tracts(state=cfg['state'], county=cfg['counties'], year=year, cb=True, cache=True)
    tr = tr[['GEOID', 'geometry']].to_crs(cfg['crs'])
    print('Tracts in counties:', len(tr))

    # LA: the street tree inventory covers only the City of LA, so keep tracts
    # that are at least half inside the city (otherwise county tracts show 0 trees)
    if cfg.get('city_place'):
        from pygris import places
        pl = places(state=cfg['state'], year=year, cb=True, cache=True)
        city = pl[pl['PLACEFP'] == cfg['city_place']].to_crs(cfg['crs'])
        print('City boundary:', city['NAME'].tolist())
        inside = gpd.overlay(tr, city[['geometry']], how='intersection', keep_geom_type=True)
        inside['in_area'] = inside.geometry.area
        share = inside.groupby('GEOID')['in_area'].sum() / tr.set_index('GEOID').geometry.area
        keep = share[share >= 0.5].index
        tr = tr[tr['GEOID'].isin(keep)].copy()
        print('Tracts at least half inside the city:', len(tr))   # expect roughly 1,000
    return tr


# ----------------------------------------------------------------------
# STEP 3. ACS income and race by tract
# ----------------------------------------------------------------------
def load_acs(cfg, year=YEAR):
    # B19013_001E = median household income
    # B03002_001E = total population, B03002_003E = White alone, not Hispanic or Latino
    # the Census API now needs a free key: put it alone in a file named census_key.txt
    # next to this script (keep that file OUT of the public GitHub repo)
    key = open('census_key.txt').read().strip() if os.path.exists('census_key.txt') else ''
    if not key:
        print('No Census key found. Put your key in census_key.txt next to this script.')
        raise SystemExit
    url = (f'https://api.census.gov/data/{year}/acs/acs5'
           f'?get=B19013_001E,B03002_001E,B03002_003E&for=tract:*'
           f"&in=state:{cfg['state_fips']}&in=county:" + ','.join(cfg['counties'])
           + f'&key={key}')
    resp = requests.get(url, timeout=120)
    try:
        rows = resp.json()
    except ValueError:
        print('Census API did not return data. Status:', resp.status_code)
        print('Reply:', resp.text[:500])
        raise SystemExit
    acs = pd.DataFrame(rows[1:], columns=rows[0])
    acs['GEOID'] = acs['state'] + acs['county'] + acs['tract']
    for col in ['B19013_001E', 'B03002_001E', 'B03002_003E']:
        acs[col] = pd.to_numeric(acs[col], errors='coerce')
    # the Census uses large negative numbers for "not available"
    acs.loc[acs['B19013_001E'] < 0, 'B19013_001E'] = np.nan
    acs = acs.rename(columns={'B19013_001E': 'median_income', 'B03002_001E': 'pop'})
    acs['pct_nonwhite'] = 100 * (1 - acs['B03002_003E'] / acs['pop'])
    return acs[['GEOID', 'median_income', 'pop', 'pct_nonwhite']]


# ----------------------------------------------------------------------
# STEP 4. Street miles per tract
# ----------------------------------------------------------------------
def street_miles_from_roads(road_lines, tract_gdf):
    # cut the roads at tract borders, then add up the length inside each tract
    pieces = gpd.overlay(road_lines[['geometry']], tract_gdf[['GEOID', 'geometry']], how='intersection', keep_geom_type=True)
    pieces['miles'] = pieces.geometry.length / M_PER_MILE
    return pieces.groupby('GEOID', as_index=False).agg(street_miles=('miles', 'sum'))


def load_roads(cfg, year=YEAR):
    from pygris import roads
    parts = [roads(state=cfg['state'], county=c, year=year, cache=True) for c in cfg['counties']]
    r = pd.concat(parts, ignore_index=True)
    r = gpd.GeoDataFrame(r, geometry='geometry', crs=parts[0].crs).to_crs(cfg['crs'])
    # keep ordinary streets: S1200 = secondary roads, S1400 = local neighborhood roads
    r = r[r['MTFCC'].isin(['S1200', 'S1400'])]
    print('Road segments kept:', len(r))
    return r


# ----------------------------------------------------------------------
# STEP 5. Tree density
# ----------------------------------------------------------------------
def tree_density(trees_gdf, tract_gdf, miles_df):
    joined = gpd.sjoin(trees_gdf, tract_gdf[['GEOID', 'geometry']], how='inner', predicate='within')
    counts = joined.groupby('GEOID', as_index=False).agg(n_trees=('GEOID', 'size'))
    if 'tree_dbh' in joined.columns:
        dbh = joined.groupby('GEOID', as_index=False).agg(mean_dbh=('tree_dbh', 'mean'))
        counts = counts.merge(dbh, on='GEOID', how='left')
    if 'health' in joined.columns:
        rated = joined.dropna(subset=['health'])
        good = rated.groupby('GEOID', as_index=False).agg(pct_good=('health', lambda h: 100 * (h == 'Good').mean()))
        counts = counts.merge(good, on='GEOID', how='left')
    out = tract_gdf.merge(counts, on='GEOID', how='left').merge(miles_df, on='GEOID', how='left')
    out['n_trees'] = out['n_trees'].fillna(0)
    out = out[out['street_miles'] > 0].copy()          # tracts with no streets can't be divided
    out['trees_per_mile'] = out['n_trees'] / out['street_miles']
    return out


# ----------------------------------------------------------------------
# STEP 6. HOLC redlining grade for each tract
# ----------------------------------------------------------------------
def holc_for_tracts(tract_gdf, holc_gdf):
    holc_gdf = holc_gdf[holc_gdf['holc_grade'].isin(['A', 'B', 'C', 'D'])].copy()
    holc_gdf['geometry'] = make_valid(holc_gdf['geometry'])
    pieces = gpd.overlay(tract_gdf[['GEOID', 'geometry']], holc_gdf[['holc_grade', 'geometry']], how='intersection', keep_geom_type=True)
    pieces['piece_area'] = pieces.geometry.area
    # the grade that covers the most of each tract wins
    best = pieces.loc[pieces.groupby('GEOID')['piece_area'].idxmax(), ['GEOID', 'holc_grade']]
    # share of the tract that was actually graded (small shares are unreliable)
    covered = pieces.groupby('GEOID', as_index=False).agg(graded_area=('piece_area', 'sum'))
    out = tract_gdf.merge(best, on='GEOID', how='left').merge(covered, on='GEOID', how='left')
    out['graded_share'] = out['graded_area'].fillna(0) / out.geometry.area
    out['holc_grade'] = out['holc_grade'].fillna('Ungraded')
    out.loc[out['graded_share'] < 0.5, 'holc_grade'] = 'Ungraded'     # require at least half the tract graded
    return out.drop(columns='graded_area')


def load_holc(cfg, tract_gdf):
    # read only the HOLC areas inside the city's bounding box (the download can cover every US city)
    bounds = tuple(tract_gdf.to_crs('EPSG:4326').total_bounds)
    files = glob.glob(cfg['holc_files'])
    print('HOLC files found:', files)
    parts = [gpd.read_file(f, bbox=bounds) for f in files]
    holc = pd.concat(parts, ignore_index=True)
    holc = gpd.GeoDataFrame(holc, geometry='geometry', crs=parts[0].crs).to_crs(cfg['crs'])
    print('HOLC columns:', list(holc.columns))
    # different Mapping Inequality downloads name the grade column differently
    for name in ['holc_grade', 'grade', 'HOLC_grade', 'HOLC_Grade', 'GRADE']:
        if name in holc.columns:
            holc = holc.rename(columns={name: 'holc_grade'})
            break
    else:
        raise SystemExit('Could not find the HOLC grade column. Look at the list of HOLC columns printed above.')
    holc['holc_grade'] = holc['holc_grade'].astype(str).str.strip().str.upper()
    # keep only areas that actually touch the study tracts
    holc = holc[holc.intersects(tract_gdf.union_all())].copy()
    print('HOLC areas in the study area:', len(holc))
    print(holc['holc_grade'].value_counts())
    return holc


def load_heat(cfg):
    """Reads the heat file. Accepts (a) the Yale/Mendeley UHI download as it comes
    (Census_geoid, UHI_summer_day, ...) or (b) a small file with the columns GEOID and heat
    (LA: made by make_heat_la.py)."""
    raw = pd.read_csv(cfg['heat_file'], low_memory=False)
    if 'Census_geoid' in raw.columns:
        raw['GEOID'] = raw['Census_geoid'].astype('int64').astype(str).str.zfill(11)
        prefixes = tuple(cfg['state_fips'] + c for c in cfg['counties'])
        raw = raw[raw['GEOID'].str.startswith(prefixes)]
        heat = raw[['GEOID', 'UHI_summer_day']].rename(columns={'UHI_summer_day': 'heat'})
    elif 'GEOID' in raw.columns and 'heat' in raw.columns:
        heat = raw[['GEOID', 'heat']].copy()
        # restore the leading 0 that Excel drops, and drop any ".0"
        heat['GEOID'] = heat['GEOID'].astype(str).str.strip().str.split('.').str[0].str.zfill(11)
    else:
        print('Heat file columns:', list(raw.columns))
        raise SystemExit('The heat file needs either Census_geoid + UHI_summer_day (Yale download) or GEOID + heat.')
    heat = heat.dropna(subset=['heat']).drop_duplicates('GEOID')
    print('Heat values loaded for', len(heat), 'tracts in this city')
    return heat


# ----------------------------------------------------------------------
# STEP 7-8. Heat, groups, regression, mirage tracts
# ----------------------------------------------------------------------
def add_groups(df):
    df = df.copy()
    df['income_k'] = df['median_income'] / 1000
    df['income_quartile'] = pd.qcut(df['median_income'], q=4, labels=['Q1 (lowest)', 'Q2', 'Q3', 'Q4 (highest)'])
    return df


def mirage_flag(df, share=1/3):
    # a "mirage" tract: lots of trees (top third) but still hot (top third)
    tree_cut = df['trees_per_mile'].quantile(1 - share)
    heat_cut = df['heat'].quantile(1 - share)
    df = df.copy()
    df['mirage'] = (df['trees_per_mile'] >= tree_cut) & (df['heat'] >= heat_cut)
    return df


def run_analysis(df):
    print('\nTrees per street mile by income quartile:')
    print(df.groupby('income_quartile', observed=True)['trees_per_mile'].agg(['count', 'mean', 'median']).round(1))
    print('\nTrees per street mile by HOLC grade:')
    print(df.groupby('holc_grade')['trees_per_mile'].agg(['count', 'mean', 'median']).round(1))

    # NYC only: tree size and health (LA's inventory does not have these)
    for col, label in [('mean_dbh', 'Average trunk diameter (inches)'), ('pct_good', 'Percent of trees rated Good')]:
        if col in df.columns:
            print(f'\n{label} by income quartile:')
            print(df.groupby('income_quartile', observed=True)[col].agg(['mean', 'median']).round(1))
            print(f'\n{label} by HOLC grade:')
            print(df.groupby('holc_grade')[col].agg(['mean', 'median']).round(1))

    cols = ['trees_per_mile', 'median_income', 'pct_nonwhite'] + [c for c in ['mean_dbh', 'pct_good', 'heat'] if c in df.columns]
    print('\nCorrelations:')
    print(df[cols].corr().round(2))

    if 'heat' in df.columns:
        model = smf.ols('heat ~ trees_per_mile + income_k + pct_nonwhite', data=df).fit()
        print('\nRegression of heat on trees, income ($1000s) and percent non-white:')
    else:
        model = smf.ols('trees_per_mile ~ income_k + pct_nonwhite', data=df).fit()
        print('\nRegression of trees per mile on income ($1000s) and percent non-white:')
    print(model.summary().tables[1])
    print('R-squared:', round(model.rsquared, 3))
    return model


# ----------------------------------------------------------------------
# STEP 9. Maps and charts
# ----------------------------------------------------------------------
def north_arrow(ax):
    ax.annotate('N', xy=(0.06, 0.95), xytext=(0.06, 0.85), xycoords='axes fraction',
                ha='center', va='center', fontsize=14, fontweight='bold',
                arrowprops=dict(facecolor='black', width=4, headwidth=12))


def make_figures(df, holc_gdf, city, full=None):
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    base = full if full is not None else df          # all tracts with streets, including ones dropped for missing data
    # Map 1: tree density with redlined (C and D) areas outlined
    fig, ax = plt.subplots(figsize=(9, 9))
    base.plot(ax=ax, column='trees_per_mile', scheme='Quantiles', k=5, cmap='Greens', legend=True,
            legend_kwds={'fmt': '{:.0f}', 'title': 'Trees per street mile', 'loc': 'upper right', 'fontsize': 8},
            edgecolor='white', linewidth=0.2)
    d_areas = gpd.clip(holc_gdf[holc_gdf['holc_grade'] == 'D'], base[['geometry']].dissolve())   # outline only the parts inside the study area
    d_areas.boundary.plot(ax=ax, color='red', linewidth=0.8)
    ax.add_artist(ax.get_legend())                                  # keep the tree legend
    ax.legend(handles=[Line2D([0], [0], color='red', lw=1.2, label='HOLC grade D ("hazardous"), 1939')],
              loc='lower right', fontsize=8, frameon=True)
    ax.add_artist(ScaleBar(1, location='lower left'))
    north_arrow(ax)
    ax.set_title(f'{city}: Street Trees per Street Mile by Census Tract')
    ax.set_axis_off()
    fig.savefig(f'{city}_map_tree_density.png', dpi=300, bbox_inches='tight')

    # Map 2: mirage tracts
    fig2, ax2 = plt.subplots(figsize=(9, 9))
    base.plot(ax=ax2, color='whitesmoke', edgecolor='lightgrey', linewidth=0.2)
    if 'mirage' not in df.columns:
        plt.close(fig2)
    df[df['mirage']].plot(ax=ax2, color='firebrick')
    ax2.legend(handles=[Patch(facecolor='firebrick', label='Mirage tract: top third for trees\nand top third for heat'),
                        Patch(facecolor='whitesmoke', edgecolor='lightgrey', label='Other tracts')],
               loc='upper right', fontsize=8)
    ax2.add_artist(ScaleBar(1, location='lower left'))
    north_arrow(ax2)
    ax2.set_title(f'{city}: "Mirage" Tracts with Many Trees but High Heat')
    ax2.set_axis_off()
    fig2.savefig(f'{city}_map_mirage.png', dpi=300, bbox_inches='tight')

    # Chart: trees per mile by income quartile and by HOLC grade
    fig3, axes = plt.subplots(1, 2, figsize=(11, 4))
    by_inc = df.groupby('income_quartile', observed=True)['trees_per_mile'].mean()
    axes[0].bar(by_inc.index.astype(str), by_inc.values, color='seagreen')
    axes[0].set_title('By income quartile'); axes[0].set_ylabel('Average trees per street mile')
    by_holc = df.groupby('holc_grade')['trees_per_mile'].mean().reindex(['A', 'B', 'C', 'D', 'Ungraded'])
    axes[1].bar(by_holc.index, by_holc.values, color='seagreen')
    axes[1].set_title('By HOLC grade (1939)')
    axes[0].set_xlabel('Median household income quartile (ACS 2022)')
    axes[1].set_xlabel('Grade covering most of the tract')
    for a in axes:
        a.grid(axis='y', alpha=0.25)
    fig3.suptitle(f'{city}: Tree Density by Neighborhood Group')
    fig3.savefig(f'{city}_charts_groups.png', dpi=300, bbox_inches='tight')
    plt.show()


# ----------------------------------------------------------------------
# RUN
# ----------------------------------------------------------------------
class Tee:
    """Sends everything that is printed to the screen AND to the log file."""
    def __init__(self, *files):
        self.files = files
    def write(self, text):
        for f in self.files:
            f.write(text)
    def flush(self):
        for f in self.files:
            f.flush()


def step(n, title):
    print('\n' + '=' * 70)
    print(f'STEP {n}: {title}')
    print('=' * 70)


def run():
    print(f'Run log for {CITY}   ({datetime.datetime.now():%Y-%m-%d %H:%M})')
    print('Settings: YEAR =', YEAR, '| STOP_AFTER =', STOP_AFTER, '| projection =', cfg['crs'])
    print('Files used: trees =', cfg['tree_file'], '| HOLC =', cfg['holc_files'], '| heat =', cfg['heat_file'])

    step(1, 'Load and clean the street tree points')
    trees_gdf = load_trees(cfg)
    if STOP_AFTER < 2: return

    step(2, 'Load census tracts')
    tract_gdf = load_tracts(cfg)
    if STOP_AFTER < 3: return

    step(3, 'Median income and percent non-white (ACS 5-year)')
    acs = load_acs(cfg)
    print(acs.describe().round(1))
    if STOP_AFTER < 4: return

    step(4, 'Street miles per tract (Census roads cut at tract borders)')
    miles_file = f'{CITY}_street_miles.csv'          # step 4 is slow, so the result is saved and reused
    if os.path.exists(miles_file):
        miles_df = pd.read_csv(miles_file, dtype={'GEOID': str})
        print('Street miles loaded from', miles_file)
    else:
        road_lines = load_roads(cfg)
        miles_df = street_miles_from_roads(road_lines, tract_gdf)
        miles_df.to_csv(miles_file, index=False)
    print(miles_df['street_miles'].describe().round(1))
    if STOP_AFTER < 5: return

    step(5, 'Trees per street mile (plus tree size and health where available)')
    dens = tree_density(trees_gdf, tract_gdf, miles_df)
    print('Tracts with street miles > 0:', len(dens))
    print(dens['trees_per_mile'].describe().round(1))
    if STOP_AFTER < 6: return

    step(6, 'Historic redlining (HOLC) grade for each tract')
    holc_gdf = load_holc(cfg, tract_gdf)
    dens = holc_for_tracts(dens, holc_gdf)
    print('Tracts by HOLC grade:')
    print(dens['holc_grade'].value_counts())
    if STOP_AFTER < 7: return

    step(7, 'Join income, race and heat; build income groups')
    df = dens.merge(acs, on='GEOID', how='left')
    n_start = len(df)
    required = ['median_income', 'pct_nonwhite', 'trees_per_mile']
    if os.path.exists(cfg['heat_file']):
        heat = load_heat(cfg)
        df = df.merge(heat, on='GEOID', how='left')
        matched = df['heat'].notna().mean()
        print('Tracts with a heat value:', int(df['heat'].notna().sum()), 'of', len(df), f'({matched:.0%})')
        if matched < 0.8:
            print('WARNING: low match. The heat file may use 2010 tracts; this script uses 2020 tracts.')
        required.append('heat')
    else:
        print('No heat file found: continuing without heat.')
    print('Missing values by column (tracts that will be dropped):')
    print(df[required].isna().sum())
    df = df.dropna(subset=required)
    df = add_groups(df)
    print('Tracts in analysis:', len(df), 'of', n_start)
    print('Income quartile cut points (median household income, dollars):')
    print(df['median_income'].quantile([0.25, 0.5, 0.75]).round(0))
    print('Tracts per HOLC grade in the analysis:')
    print(df['holc_grade'].value_counts())
    if STOP_AFTER < 8: return

    step(8, 'Analysis: groups, correlations, regression, mirage tracts')
    if 'heat' in df.columns:
        df = mirage_flag(df)
        print('Mirage tracts (top third of trees AND top third of heat):', int(df['mirage'].sum()))
    run_analysis(df)
    df.drop(columns='geometry').to_csv(f'{CITY}_tract_table.csv', index=False)
    print(f'Saved {CITY}_tract_table.csv')
    if STOP_AFTER < 9: return

    step(9, 'Maps and charts')
    make_figures(df, holc_gdf, CITY, full=dens)
    print('Saved figures:', ', '.join(sorted(glob.glob(f'{CITY}_*.png'))))
    print(f'Saved log: {CITY}_run_log.txt')


if __name__ == '__main__':
    log_file = open(f'{CITY}_run_log.txt', 'w')
    sys.stdout = Tee(sys.__stdout__, log_file)
    try:
        run()
    finally:
        sys.stdout = sys.__stdout__
        log_file.close()
