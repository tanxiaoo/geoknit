# geoknit: component
# name: Convex Hull
# category: Vector
# group: Geometry
# icon: gis:convex-hull
# description: The smallest convex polygon around each feature, or around all of them.
# inputs:
#   vector: Vector
# outputs:
#   hulls: Vector
# tags: [hull, envelope, enclosing polygon, minimum bounding geometry, outline]
# requires: [geopandas, shapely]

# --- settings ---
per_feature = True  # False: one hull around all features (without attributes)

# --- code ---
# A hull of one point is a point and of points in a row a line.
import geopandas as gpd
import shapely

if per_feature:
    hulls = vector.copy()
    hulls[vector.geometry.name] = vector.geometry.convex_hull
    hulls = hulls.reset_index(drop=True)
else:
    hull = shapely.union_all(vector.geometry.values).convex_hull
    hulls = gpd.GeoDataFrame(geometry=[hull], crs=vector.crs)
hulls.attrs = dict(vector.attrs)
print(f"{len(hulls)} hulls")
