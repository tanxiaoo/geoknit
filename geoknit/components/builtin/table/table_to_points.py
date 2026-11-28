# geoknit: component
# name: Table to Points
# category: Table
# group: Convert
# icon: gis:pois
# description: Points from the x and y columns of a table (e.g. lon, lat), keeping all columns.
# inputs:
#   table: Table
#   x: Text
#   y: Text
#   crs: Text
# outputs:
#   points: Vector
# tags: [xy to points, coordinates, lon lat, csv to points, geocode, make points]
# requires: [pandas, geopandas, pyproj]

# --- settings ---
x = "x"  # the column with the x coordinate (longitude in EPSG:4326)
y = "y"  # the column with the y coordinate (latitude in EPSG:4326)
crs = "EPSG:4326"  # the CRS of the coordinates

# --- code ---
# Rows whose x or y is missing (or not finite) are dropped, and a line says
# how many.
import geopandas as gpd
import numpy as np
import pandas as pd
from pyproj import CRS
from pyproj.exceptions import CRSError

available = ", ".join(str(c) for c in table.columns) or "none"
for label, name in (("x", x), ("y", y)):
    if name not in table.columns:
        raise ValueError(f'no column "{name}" for {label} (columns: {available})')
    if not pd.api.types.is_numeric_dtype(table[name]) or pd.api.types.is_bool_dtype(table[name]):
        raise ValueError(f'the {label} column "{name}" must hold numbers')
if "geometry" in table.columns:
    raise ValueError('the table already has a column "geometry": rename or delete it first')
try:
    target = CRS.from_user_input(crs)
except CRSError:
    raise ValueError(f'"{crs}" is not a CRS (e.g. EPSG:4326 or EPSG:32632)') from None
xs = table[x].to_numpy(dtype=float)
ys = table[y].to_numpy(dtype=float)
keep = np.isfinite(xs) & np.isfinite(ys)
rows = table[keep].reset_index(drop=True)
points = gpd.GeoDataFrame(rows, geometry=gpd.points_from_xy(xs[keep], ys[keep]), crs=target)
points.attrs = dict(table.attrs)
dropped = int((~keep).sum())
note = f", {dropped} rows without x/y dropped" if dropped else ""
print(f"{len(points)} points{note}")
