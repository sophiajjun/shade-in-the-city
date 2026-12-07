import pandas as pd
import geopandas as gpd
from pygris import tracts

UHII_FILE = 'calepa_uhii.xlsx'
CRS = 'EPSG:32611'

LAT_COL = None
LON_COL = None
HEAT_COL = None     

uhii = pd.read_excel(UHII_FILE)
print('Columns in CalEPA file:', list(uhii.columns))
print(uhii.head())


def guess(cols, words):
    for w in words:
        for c in cols:
            if w in str(c).lower().replace('_', ' ').replace('  ', ' '):
                return c
    return None


LAT_COL = LAT_COL or guess(uhii.columns, ['lat'])
LON_COL = LON_COL or guess(uhii.columns, ['lon'])
HEAT_COL = HEAT_COL or guess(uhii.columns, ['deghourday', 'deg hour day', 'deghour', 'uhii'])
print('Using lat:', LAT_COL, '| lon:', LON_COL, '| heat:', HEAT_COL)

uhii = uhii.assign(
    lat=pd.to_numeric(uhii[LAT_COL], errors='coerce'),
    lon=pd.to_numeric(uhii[LON_COL], errors='coerce'),
    heat=pd.to_numeric(uhii[HEAT_COL], errors='coerce'),
).dropna(subset=['lat', 'lon', 'heat'])
pts = gpd.GeoDataFrame(uhii[['heat']], geometry=gpd.points_from_xy(uhii['lon'], uhii['lat']),
                       crs='EPSG:4326').to_crs(CRS)

# 2020 tracts in LA County, matched by their centroid to the nearest 2010 centroid
tr = tracts(state='CA', county='037', year=2022, cb=True, cache=True)[['GEOID', 'geometry']].to_crs(CRS)
tr['geometry'] = tr.geometry.centroid
out = gpd.sjoin_nearest(tr, pts, how='left', distance_col='dist_m')
out = out.drop_duplicates('GEOID')
print('Tracts with heat:', out['heat'].notna().sum(), 'of', len(out))
print('Distance to nearest 2010 centroid (m):')
print(out['dist_m'].describe().round(0))

out[['GEOID', 'heat']].to_csv('heat_la.csv', index=False)
print(out['heat'].describe().round(1))
print('Saved heat_la.csv')
