# geoknit: component
# name: Buffer
# category: Vector
# group: Geometry
# icon: gis:buffer
# description: Grow (or, with a negative distance, shrink) every feature by a distance in CRS units.
# inputs:
#   vector: Vector
#   distance: Number
# outputs:
#   buffered: Vector
# tags: [offset]
# requires: [geopandas, shapely]

# --- settings ---
resolution = 16  # segments per quarter circle
cap = "round"  # options: round | flat | square
dissolve = False  # True merges all buffers into one feature (without attributes)

# --- code ---
# The distance is in the units of the layer's CRS (metres for UTM), so a
# geographic CRS (degrees) is refused. cap is the end of buffered lines.
import geopandas as gpd
import shapely

from geoknit.helpers import require_projected

if cap not in ("round", "flat", "square"):
    raise ValueError(f'cap must be round, flat or square, not "{cap}"')
if int(resolution) < 1:
    raise ValueError("resolution must be 1 or more")
require_projected(vector, "distance")
geometry = vector.geometry.buffer(float(distance), resolution=int(resolution), cap_style=cap)
if dissolve:
    merged = shapely.union_all(geometry.values)
    buffered = gpd.GeoDataFrame(geometry=[merged], crs=vector.crs)
else:
    buffered = vector.copy()
    buffered[vector.geometry.name] = geometry
    buffered = buffered.reset_index(drop=True)
    buffered.attrs = dict(vector.attrs)
print(f"{len(buffered)} features buffered by {distance:g}")
