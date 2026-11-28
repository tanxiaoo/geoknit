# geoknit: component
# name: Polyline
# category: Params
# group: Geometry
# icon: gis:polyline
# description: A line through points "x y, x y, …" or WKT, as a one-feature vector.
# tags: [line, linestring, path, route, wkt]
# inputs:
#   coords: Text
#   crs: Text
# outputs:
#   line: Vector
# requires: [geopandas, shapely, pyproj]

# --- settings ---
crs = "EPSG:4326"  # the coordinates' CRS

# --- code ---
import geopandas as gpd
from pyproj import CRS
from pyproj.exceptions import CRSError

from geoknit.helpers import parse_geometry

geometry = parse_geometry(coords, "line")
try:
    target = CRS.from_user_input(crs)
except CRSError:
    raise ValueError(f'"{crs}" is not a CRS (e.g. EPSG:4326 or EPSG:32632)') from None
line = gpd.GeoDataFrame(geometry=[geometry], crs=target)
