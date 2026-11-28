# geoknit: component
# name: Area-adjusted Accuracy
# category: Validation
# group: Classification
# icon: gis:statistic-map
# description: Area-weighted accuracy and class areas with 95% confidence intervals (Olofsson 2014).
# inputs:
#   map: Raster
#   reference: Vector
#   field: Text
#   aoi: Vector
# outputs:
#   metrics: Table
#   areas: Table
# tags: [olofsson, stratified estimator, area estimation, good practices, unbiased area]
# requires: [numpy, pandas, rasterio]

# --- settings ---
aoi = None  # the area the map classes cover; None = the bounding box of the reference points

# --- code ---
# For reference points drawn by stratified random sampling with the map
# classes as strata (e.g. Stratified Sample on the class map). Olofsson, P. et
# al. (2014), Good practices for estimating area and assessing accuracy of land
# change, Remote Sensing of Environment 148, 42-57.
# The strata weights W_i are the map's pixel counts per class inside the AOI;
# pixels and points on nodata are left out. Areas are in CRS units squared
# (m² for a metric CRS), so the map needs a projected CRS. `ci95` is the
# half-width of the 95 % confidence interval (estimate ± ci95).
import numpy as np
import pandas as pd
from rasterio.features import geometry_mask
from shapely.geometry import box

from geoknit.helpers import (
    Z_95,
    area_accuracy,
    invalid_mask,
    match_crs,
    nodata_value,
    require_projected,
    values_at_points,
)

require_projected(map, "area")
if field not in reference.columns:
    raise ValueError(f'the reference points have no field "{field}"')
points = match_crs(map, reference, "the reference points").reset_index(drop=True)
if aoi is not None:
    region = match_crs(map, aoi, "the aoi")
    shapes = list(region.geometry)
    bounds = region.total_bounds
    outside = ~points.geometry.within(region.union_all())
    if outside.any():
        print(f"dropped {int(outside.sum())} reference points outside the aoi")
        points = points[~outside].reset_index(drop=True)
else:
    shapes = None  # the bounding box of the points
    bounds = points.total_bounds
if len(points) == 0:
    raise ValueError("no reference points")

# The class (stratum) of each reference point and its reference label.
band = map.isel(band=[0])
sampled = values_at_points(band, points)
ref = points[field]
keep = sampled.valid & ref.notna().to_numpy()
mapped = sampled.values[keep, 0]
ref = ref[keep]
dropped = int(len(keep) - keep.sum())
if dropped:
    print(f"dropped {dropped} points (outside the map, on nodata, or without a class)")
if len(mapped) == 0:
    raise ValueError("no reference point falls on a valid pixel of the map")
whole = np.all(mapped == np.round(mapped))


def label(value):
    return str(int(value)) if whole else f"{value:g}"


if pd.api.types.is_numeric_dtype(ref) and np.all(ref == np.round(ref)) and whole:
    ref_labels = [str(int(v)) for v in ref]
else:
    ref_labels = [label(v) if isinstance(v, (int, float, np.number)) else str(v) for v in ref]
map_labels = [label(v) for v in mapped]

# Mapped pixels per class inside the AOI, one strip of rows at a time.
layer = band.isel(band=0)
transform = layer.rio.transform()
height, width = int(layer.sizes["y"]), int(layer.sizes["x"])
inv = ~transform
corners = [inv * (x, y) for x in (bounds[0], bounds[2]) for y in (bounds[1], bounds[3])]
c0 = max(int(np.floor(min(c for c, _ in corners))), 0)
c1 = min(int(np.ceil(max(c for c, _ in corners))), width)
r0 = max(int(np.floor(min(r for _, r in corners))), 0)
r1 = min(int(np.ceil(max(r for _, r in corners))), height)
if shapes is None:
    shapes = [box(*bounds)]
nodata = nodata_value(map)
pixel_counts: dict[str, int] = {}
step = 512
for top in range(r0, r1, step):
    bottom = min(top + step, r1)
    strip = np.asarray(layer.isel(y=slice(top, bottom), x=slice(c0, c1)).values)
    inside = ~geometry_mask(
        shapes, out_shape=strip.shape, transform=transform * transform.translation(c0, top)
    )
    values = strip[inside & ~invalid_mask(strip, nodata)]
    for value, count in zip(*np.unique(values, return_counts=True), strict=True):
        key = label(value)
        pixel_counts[key] = pixel_counts.get(key, 0) + int(count)
if not pixel_counts:
    raise ValueError("the map has no valid pixels inside the area of interest")


def sort_key(text):
    try:
        return (0, float(text), text)
    except ValueError:
        return (1, 0.0, text)


classes = sorted(set(pixel_counts) | set(map_labels) | set(ref_labels), key=sort_key)
index = {c: i for i, c in enumerate(classes)}
counts = np.zeros((len(classes), len(classes)), dtype="int64")
for m, r in zip(map_labels, ref_labels, strict=True):
    counts[index[m], index[r]] += 1
mapped_pixels = np.array([pixel_counts.get(c, 0) for c in classes], dtype="float64")
for c in classes:
    n_samples = int(counts[index[c]].sum())
    if pixel_counts.get(c, 0) > 0 and n_samples < 2:
        print(f"map class {c} has {n_samples} reference points: its estimates are incomplete")

pixel_area = abs(transform.a * transform.e - transform.b * transform.d)
est = area_accuracy(counts, mapped_pixels)
rows = [("overall accuracy", "", est.overall, est.overall_se)]
for i, c in enumerate(classes):
    rows.append(("user's accuracy", c, est.users[i], est.users_se[i]))
    rows.append(("producer's accuracy", c, est.producers[i], est.producers_se[i]))
metrics = pd.DataFrame(rows, columns=["metric", "class", "value", "se"])
metrics["value"] = metrics["value"].astype("float64")
metrics["se"] = metrics["se"].astype("float64")
metrics["ci95"] = Z_95 * metrics["se"]

areas = pd.DataFrame(
    {
        "class": classes,
        "n_samples": counts.sum(axis=1),
        "mapped_pixels": mapped_pixels.astype("int64"),
        "mapped_area": mapped_pixels * pixel_area,
        "weight": est.weights,
        "estimated_pixels": est.areas,
        "estimated_area": est.areas * pixel_area,
        "se": est.areas_se * pixel_area,
        "ci95": Z_95 * est.areas_se * pixel_area,
    }
)
print(
    f"overall accuracy {est.overall:.3f} ± {Z_95 * est.overall_se:.3f} on {int(counts.sum())} "
    f"points, {len(classes)} classes, {int(mapped_pixels.sum())} mapped pixels"
)
