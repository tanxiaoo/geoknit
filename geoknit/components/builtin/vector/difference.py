# geoknit: component
# name: Difference
# category: Vector
# group: Overlay
# icon: gis:difference
# description: The parts of the features of vector that are not in other.
# inputs:
#   vector: Vector
#   other: Vector
# outputs:
#   difference: Vector
# tags: [erase, subtract, cut out, minus]
# requires: [geopandas, shapely]

# --- code ---
# other is reprojected to the vector's CRS if needed (a line says so) and its
# features act as one. A feature entirely inside other is dropped; the rest
# keep their attributes. Nothing left gives an empty layer, not an error.
import shapely

from geoknit.helpers import match_crs

other = match_crs(vector, other, "other")
area = shapely.union_all(other.geometry.values)
geometry = vector.geometry.difference(area)
keep = ~(geometry.is_empty | geometry.isna())
difference = vector.copy()
difference[vector.geometry.name] = geometry
difference = difference[keep.values].reset_index(drop=True)
difference.attrs = dict(vector.attrs)
print(f"{len(difference)} of {len(vector)} features have parts outside other")
