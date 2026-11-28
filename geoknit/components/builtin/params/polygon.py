# geoknit: component
# name: Polygon
# category: Params
# group: Geometry
# icon: gis:polygon
# description: A polygon from its corners "x y, x y, …" or WKT; the ring is closed for you.
# tags: [area, ring, aoi, shape, boundary, wkt]
# inputs:
#   coords: Text
#   crs: Text
# outputs:
#   polygon: Vector
# requires: [geopandas, shapely, pyproj]

# --- settings ---
crs = "EPSG:4326"  # the coordinates' CRS

# --- code ---
import geopandas as gpd
from pyproj import CRS
from pyproj.exceptions import CRSError
from shapely.validation import explain_validity

from geoknit.helpers import parse_geometry

geometry = parse_geometry(coords, "polygon")
if not geometry.is_valid:
    reason = explain_validity(geometry)
    raise ValueError(f"the polygon is not valid: {reason} (do the edges cross?)")
try:
    target = CRS.from_user_input(crs)
except CRSError:
    raise ValueError(f'"{crs}" is not a CRS (e.g. EPSG:4326 or EPSG:32632)') from None
polygon = gpd.GeoDataFrame(geometry=[geometry], crs=target)
