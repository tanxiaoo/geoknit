# geoknit: component
# name: Clip
# category: Vector
# group: Overlay
# icon: lucide:scissors
# description: Keep only the parts of the features that are inside the mask polygons.
# inputs:
#   vector: Vector
#   mask: Vector
# outputs:
#   clipped: Vector
# tags: [cut, extract by mask, cookie cutter]
# requires: [geopandas, shapely]

# --- code ---
# The mask is reprojected to the vector's CRS if needed (a line says so) and
# its features act as one. Features outside it are dropped; the others keep
# their attributes.
import shapely

from geoknit.helpers import match_crs

mask = match_crs(vector, mask, "mask")
area = shapely.union_all(mask.geometry.values)
geometry = vector.geometry.intersection(area)
keep = ~(geometry.is_empty | geometry.isna())
clipped = vector.copy()
clipped[vector.geometry.name] = geometry
clipped = clipped[keep.values].reset_index(drop=True)
clipped.attrs = dict(vector.attrs)
print(f"{len(clipped)} of {len(vector)} features inside the mask")
