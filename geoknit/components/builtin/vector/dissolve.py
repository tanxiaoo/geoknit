# geoknit: component
# name: Dissolve
# category: Vector
# group: Geometry
# icon: lucide:combine
# description: Merge the features that share the values of the by columns into one each.
# inputs:
#   vector: Vector
#   by: Text
# outputs:
#   dissolved: Vector
# tags: [merge features, aggregate, union all, combine, group]
# requires: [geopandas, shapely]

# --- settings ---
by = ""  # e.g. "cls" or "cls, zone"; empty merges everything into one feature

# --- code ---
# The result keeps only the by columns (use Group & Summarize for other
# summaries and Join them back). A missing value in a by column is a group.
import geopandas as gpd
import shapely

geom_name = vector.geometry.name
keys = []
for raw in by.split(","):
    name = raw.strip()
    if name and name not in keys:
        if name == geom_name:
            raise ValueError(f'cannot dissolve by the geometry column "{name}"')
        if name not in vector.columns:
            available = ", ".join(str(c) for c in vector.columns if c != geom_name)
            raise ValueError(f'no column "{name}" to dissolve by (columns: {available or "none"})')
        keys.append(name)
if keys:
    dissolved = vector[[*keys, geom_name]].dissolve(by=keys, dropna=False, sort=True)
    dissolved = dissolved.reset_index()[[*keys, geom_name]]
else:
    merged = shapely.union_all(vector.geometry.values)
    dissolved = gpd.GeoDataFrame(geometry=[merged], crs=vector.crs)
    if geom_name != "geometry":
        dissolved = dissolved.rename_geometry(geom_name)
dissolved.attrs = dict(vector.attrs)
print(f"{len(vector)} features dissolved into {len(dissolved)}")
