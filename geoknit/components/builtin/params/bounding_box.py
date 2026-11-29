# geoknit: component
# name: Bounding Box
# category: Params
# group: Geometry
# icon: gis:bbox
# description: A rectangle from its corners xmin, ymin, xmax, ymax, as a one-feature vector.
# tags: [bbox, extent, rectangle, envelope, aoi, box]
# inputs:
#   xmin: Number
#   ymin: Number
#   xmax: Number
#   ymax: Number
#   crs: Text
# outputs:
#   box: Vector
# requires: [geopandas, shapely, pyproj]

# --- settings ---
crs = "EPSG:4326"  # the coordinates' CRS; EPSG:4326 is longitude x, latitude y

# --- code ---
import math

import geopandas as gpd
import shapely.geometry
from pyproj import CRS
from pyproj.exceptions import CRSError

corners = {"xmin": xmin, "ymin": ymin, "xmax": xmax, "ymax": ymax}
for name, value in corners.items():
    if not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, not {value}")
if xmin >= xmax:
    raise ValueError(f"xmin must be smaller than xmax (xmin = {xmin}, xmax = {xmax})")
if ymin >= ymax:
    raise ValueError(f"ymin must be smaller than ymax (ymin = {ymin}, ymax = {ymax})")
try:
    target = CRS.from_user_input(crs)
except CRSError:
    raise ValueError(f'"{crs}" is not a CRS (e.g. EPSG:4326 or EPSG:32632)') from None
rectangle = shapely.geometry.box(float(xmin), float(ymin), float(xmax), float(ymax))
box = gpd.GeoDataFrame(geometry=[rectangle], crs=target)
