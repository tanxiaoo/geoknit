# geoknit: component
# name: Random Points in Polygon
# category: Vector
# group: Points
# icon: gis:multipoint
# description: Random points inside polygons (n in each, or n in total), with their attributes.
# inputs:
#   polygons: Vector
#   n: Number
#   seed: Number
# outputs:
#   points: Vector
# tags: [random points, scatter, sample, points in polygon]
# requires: [numpy, geopandas, shapely]

# --- settings ---
per = "polygon"  # options: polygon | total
min_distance = 0  # in CRS units; 0 = no minimum

# --- code ---
# per="polygon" puts n points in every polygon; per="total" spreads n points
# over all polygons in proportion to their area (largest remainders, so the
# counts add up to n). Each point gets an `id` (1, 2, ...) and the attributes
# of its polygon; a polygon column already called id becomes id_polygon.
# With min_distance, a point closer than that to an earlier point (in any
# polygon) is drawn again; if no more fit, fewer points are returned and a
# line says so. The same seed gives the same points.
import geopandas as gpd
import numpy as np
import shapely

from geoknit.helpers import require_projected

if per not in ("polygon", "total"):
    raise ValueError(f'per must be polygon or total, not "{per}"')
if float(n) != int(n) or n < 0:
    raise ValueError(f"n must be a whole number of points, 0 or more, not {n}")
wanted = int(n)
if min_distance < 0:
    raise ValueError("min_distance must be 0 or more")
if min_distance > 0:
    require_projected(polygons, "min_distance")

geoms = polygons.geometry.values
kinds = set(shapely.get_type_id(geoms[~shapely.is_empty(geoms)]).tolist())
if not kinds <= {3, 6}:  # Polygon, MultiPolygon
    raise ValueError("Random Points in Polygon needs a layer of polygons")
areas = np.where(shapely.is_empty(geoms), 0.0, shapely.area(geoms))
if per == "polygon":
    counts = np.where(areas > 0, wanted, 0)
elif areas.sum() > 0:
    share = wanted * areas / areas.sum()
    counts = np.floor(share).astype(int)
    rest = wanted - int(counts.sum())
    counts[np.argsort(-(share - counts), kind="stable")[:rest]] += 1
else:
    counts = np.zeros(len(geoms), dtype=int)

rng = np.random.default_rng(int(seed))
total = int(counts.sum())
xs, ys = np.empty(total), np.empty(total)
owner = np.empty(total, dtype=int)
k = 0  # points accepted so far
for i, (geom, count) in enumerate(zip(geoms, counts, strict=True)):
    if count == 0:
        continue
    shapely.prepare(geom)
    minx, miny, maxx, maxy = geom.bounds
    fill = areas[i] / ((maxx - minx) * (maxy - miny))
    got, misses = 0, 0
    while got < count and misses < 50:
        size = int(min(max((count - got) / fill * 1.2, 16), 100_000))
        x = rng.uniform(minx, maxx, size)
        y = rng.uniform(miny, maxy, size)
        keep = shapely.contains_xy(geom, x, y)
        added = 0
        for px, py in zip(x[keep], y[keep], strict=True):
            if got == count:
                break
            if min_distance > 0 and k:
                d2 = (xs[:k] - px) ** 2 + (ys[:k] - py) ** 2
                if d2.min() < min_distance**2:
                    continue
            xs[k], ys[k], owner[k] = px, py, i
            k += 1
            got += 1
            added += 1
        misses = 0 if added else misses + 1

xs, ys, owner = xs[:k], ys[:k], owner[:k]
attributes = polygons.drop(columns=polygons.geometry.name).iloc[owner].reset_index(drop=True)
if "id" in attributes.columns:
    attributes = attributes.rename(columns={"id": "id_polygon"})
attributes.insert(0, "id", np.arange(1, len(owner) + 1))
points = gpd.GeoDataFrame(attributes, geometry=gpd.points_from_xy(xs, ys), crs=polygons.crs)
if k < total:
    print(f"only {k} of {total} points fit at min_distance={min_distance}")
else:
    print(f"{len(points)} points")
