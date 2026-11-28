# geoknit: component
# name: Intersection
# category: Vector
# group: Overlay
# icon: gis:intersection
# description: The overlapping parts of vector and other, with the attributes of both.
# inputs:
#   vector: Vector
#   other: Vector
# outputs:
#   intersection: Vector
# tags: [overlap, overlay, intersect, common area]
# requires: [geopandas]

# --- code ---
# One feature per overlapping pair. other is reprojected to the vector's CRS
# if needed (a line says so). A column of other whose name vector already
# has gets the suffix _other. Pieces of another kind than vector's features
# (e.g. the line where two polygons only touch) are left out.
import geopandas as gpd

from geoknit.helpers import match_crs

other = match_crs(vector, other, "other")
left = vector.rename_geometry("geometry") if vector.geometry.name != "geometry" else vector
right = other.rename_geometry("geometry") if other.geometry.name != "geometry" else other
clashes = {c: f"{c}_other" for c in right.columns if c != "geometry" and c in left.columns}
right = right.rename(columns=clashes)
intersection = gpd.overlay(left, right, how="intersection", keep_geom_type=True)
intersection = intersection.reset_index(drop=True)
if vector.geometry.name != "geometry":
    intersection = intersection.rename_geometry(vector.geometry.name)
intersection.attrs = dict(vector.attrs)
print(f"{len(intersection)} overlapping pieces")
