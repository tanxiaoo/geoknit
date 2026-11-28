# geoknit: component
# name: Spatial Join
# category: Vector
# group: Overlay
# icon: gis:search-feature
# description: Add the attributes of the features of other that meet each feature, or the nearest.
# inputs:
#   vector: Vector
#   other: Vector
# outputs:
#   joined: Vector
# tags: [join by location, join attributes by location, sjoin, nearest, point in polygon]
# requires: [geopandas]

# --- settings ---
predicate = "intersects"  # options: intersects | within | contains | nearest

# --- code ---
# Every feature of vector is kept with its geometry: one row per matching
# feature of other (so a feature can repeat), or one row with missing values
# when nothing matches. within: the vector's feature lies inside other's;
# contains: it contains other's; nearest: the closest feature of other, with
# its distance in a column distance (CRS units, so a geographic CRS is
# refused). other is reprojected to the vector's CRS if needed (a line says
# so). A column of other whose name vector already has gets the suffix _other.
import geopandas as gpd

from geoknit.helpers import match_crs, require_projected

PREDICATES = ("intersects", "within", "contains", "nearest")
if predicate not in PREDICATES:
    raise ValueError(f'predicate must be one of {", ".join(PREDICATES)}, not "{predicate}"')
other = match_crs(vector, other, "other")
right = other.rename_geometry("geometry") if other.geometry.name != "geometry" else other
clashes = {c: f"{c}_other" for c in right.columns if c != "geometry" and c in vector.columns}
right = right.rename(columns=clashes)
flag = "__geoknit_match__"
right = right.assign(**{flag: True})
if predicate == "nearest":
    require_projected(vector, "the nearest distance")
    if "distance" in vector.columns or "distance" in right.columns:
        raise ValueError('a column "distance" already exists: rename it to join the nearest')
    joined = gpd.sjoin_nearest(vector, right, how="left", distance_col="distance")
else:
    joined = gpd.sjoin(vector, right, how="left", predicate=predicate)
matched = joined[flag].notna().to_numpy()
joined = joined.drop(columns=[flag, "index_right"], errors="ignore").reset_index(drop=True)
joined.attrs = dict(vector.attrs)
print(f"{int(matched.sum())} matches for {len(vector)} features")
