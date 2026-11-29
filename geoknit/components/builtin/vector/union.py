# geoknit: component
# name: Union
# category: Vector
# group: Overlay
# icon: gis:union
# description: All the pieces of vector and other; where they overlap, the attributes of both.
# inputs:
#   vector: Vector
#   other: Vector
# outputs:
#   union: Vector
# tags: [overlay, combine, merge polygons, union overlay]
# requires: [geopandas]

# --- code ---
# Where features of vector and other overlap you get one piece with the
# attributes of both; the rest of each feature is a piece with its own
# attributes and missing values for the other's. other is reprojected to the
# vector's CRS if needed (a line says so). A column of other whose name
# vector already has gets the suffix _other.
import geopandas as gpd

from geoknit.helpers import match_crs

other = match_crs(vector, other, "other")
left = vector.rename_geometry("geometry") if vector.geometry.name != "geometry" else vector
right = other.rename_geometry("geometry") if other.geometry.name != "geometry" else other
clashes = {c: f"{c}_other" for c in right.columns if c != "geometry" and c in left.columns}
right = right.rename(columns=clashes)
union = gpd.overlay(left, right, how="union", keep_geom_type=True)
union = union.reset_index(drop=True)
if vector.geometry.name != "geometry":
    union = union.rename_geometry(vector.geometry.name)
union.attrs = dict(vector.attrs)
print(f"{len(union)} pieces")
