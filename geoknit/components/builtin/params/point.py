# geoknit: component
# name: Point
# category: Params
# group: Geometry
# icon: gis:point
# description: One point from x and y coordinates, as a one-feature vector.
# tags: [coordinate, coordinates, location, xy, place]
# inputs:
#   x: Number
#   y: Number
#   crs: Text
# outputs:
#   point: Vector
# requires: [geopandas, shapely, pyproj]

# --- settings ---
crs = "EPSG:4326"  # the coordinates' CRS; EPSG:4326 is longitude x, latitude y

# --- code ---
import math

import geopandas as gpd
from pyproj import CRS
from pyproj.exceptions import CRSError
from shapely.geometry import Point

if not (math.isfinite(x) and math.isfinite(y)):
    raise ValueError(f"x and y must be finite numbers (x = {x}, y = {y})")
try:
    target = CRS.from_user_input(crs)
except CRSError:
    raise ValueError(f'"{crs}" is not a CRS (e.g. EPSG:4326 or EPSG:32632)') from None
point = gpd.GeoDataFrame(geometry=[Point(float(x), float(y))], crs=target)
