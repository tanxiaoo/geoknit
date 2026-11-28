# geoknit: component
# name: Merge Rows
# category: Table
# group: Combine
# icon: lucide:between-horizontal-end
# description: Stack the rows of several tables (or several vectors) into one, in wire order.
# inputs:
#   tables: {type: [Table, Vector], access: list}
# outputs:
#   merged: {like: tables}
# tags: [append, concatenate, stack, union rows, merge layers, combine]
# requires: [pandas, geopandas]

# --- code ---
# Columns are matched by name; a column missing from one input is empty in
# its rows. Vectors are reprojected to the CRS of the first (a line says so)
# and take its geometry column name. The first input's attrs are kept.
import geopandas as gpd
import pandas as pd

from geoknit.helpers import match_crs

if not tables:
    raise ValueError("nothing to merge: connect at least one table or vector")
vectors = [isinstance(t, gpd.GeoDataFrame) for t in tables]
if any(vectors) and not all(vectors):
    kinds = ", ".join("Vector" if v else "Table" for v in vectors)
    raise ValueError(
        f"Merge Rows needs all Tables or all Vectors, not a mix ({kinds}): "
        "use Attributes to turn a vector into a table"
    )
first = tables[0]
if all(vectors):
    geom_name = first.geometry.name
    parts = []
    for i, table in enumerate(tables):
        if i:
            table = match_crs(first, table, f"input {i + 1}")
        if table.geometry.name != geom_name:
            table = table.rename_geometry(geom_name)
        parts.append(table)
    merged = gpd.GeoDataFrame(
        pd.concat(parts, ignore_index=True), geometry=geom_name, crs=first.crs
    )
else:
    merged = pd.concat(list(tables), ignore_index=True)
merged.attrs = dict(first.attrs)
sizes = " + ".join(str(len(t)) for t in tables)
print(f"merged {len(tables)} inputs: {sizes} = {len(merged)} rows")
