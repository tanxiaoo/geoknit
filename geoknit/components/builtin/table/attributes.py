# geoknit: component
# name: Attributes
# category: Table
# group: Convert
# icon: lucide:table
# description: The attribute table of a vector layer, without its geometry.
# inputs:
#   vector: Vector
# outputs:
#   table: Table
# tags: [attribute table, fields, drop geometry, to table, coordinates]
# requires: [pandas, geopandas]

# --- settings ---
add_xy = False  # True adds columns x and y: each feature's centroid, in the layer's CRS units

# --- code ---
import warnings

import pandas as pd

geom_name = vector.geometry.name
table = pd.DataFrame(vector.drop(columns=geom_name))
if add_xy:
    for axis in ("x", "y"):
        if axis in table.columns:
            raise ValueError(f'a column "{axis}" already exists: rename it to add x/y')
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)  # centroids in a geographic CRS
        centroids = vector.geometry.centroid
    table["x"] = centroids.x.to_numpy()
    table["y"] = centroids.y.to_numpy()
table.attrs = dict(vector.attrs)
print(f"{len(table)} rows × {len(table.columns)} columns")
