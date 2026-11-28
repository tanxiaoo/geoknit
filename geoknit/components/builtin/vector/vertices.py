# geoknit: component
# name: Vertices
# category: Vector
# group: Points
# icon: gis:polygon-pt
# description: One point per vertex of every feature, keeping the feature's attributes.
# inputs:
#   vector: Vector
# outputs:
#   points: Vector
# tags: [nodes, corners, extract vertices, to points, coordinates]
# requires: [geopandas, shapely]

# --- code ---
# A column vertex numbers the points of each feature from 0. The repeated
# closing point of a polygon ring is left out; holes give their vertices
# too. Empty geometries give no points.
from typing import Any

import geopandas as gpd
from shapely.geometry import Point


def coords_of(geom: Any) -> list[tuple[float, ...]]:
    if geom is None or geom.is_empty:
        return []
    kind = geom.geom_type
    if kind == "Point":
        return [geom.coords[0]]
    if kind == "LineString":
        return list(geom.coords)
    if kind == "LinearRing":
        return list(geom.coords)[:-1]
    if kind == "Polygon":
        rings = [geom.exterior, *geom.interiors]
        return [c for ring in rings for c in list(ring.coords)[:-1]]
    return [c for part in geom.geoms for c in coords_of(part)]


if "vertex" in vector.columns:
    raise ValueError('a column "vertex" already exists: rename it to extract vertices')
geom_name = vector.geometry.name
rows, numbers, shapes = [], [], []
for row, geom in enumerate(vector.geometry):
    for i, c in enumerate(coords_of(geom)):
        rows.append(row)
        numbers.append(i)
        shapes.append(Point(c))
attributes = vector.drop(columns=geom_name).iloc[rows].reset_index(drop=True)
attributes["vertex"] = numbers
points = gpd.GeoDataFrame(attributes, geometry=gpd.GeoSeries(shapes), crs=vector.crs)
if geom_name != "geometry":
    points = points.rename_geometry(geom_name)
points.attrs = dict(vector.attrs)
print(f"{len(points)} vertices from {len(vector)} features")
