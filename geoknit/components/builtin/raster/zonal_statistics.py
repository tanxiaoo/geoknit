# geoknit: component
# name: Zonal Statistics
# category: Raster
# group: Convert
# icon: gis:layer-stat
# description: Summarise the pixels of a raster band inside each polygon (mean, min, max, count…).
# inputs:
#   raster: Raster
#   zones: Vector
# outputs:
#   stats: Vector
# tags: [zonal, summarize, aggregate, mean, statistics per polygon]
# requires: [numpy, rasterio, geopandas]

# --- settings ---
stats = "mean, min, max, count"  # any of count, sum, mean, min, max, std, median, range, majority
band = 1  # band number or name
all_touched = False  # options: True | False

# --- code ---
# Reads only the window of each zone's bounding box. A pixel belongs to a zone
# when its centre is inside (or, with all_touched, when the zone touches it);
# nodata pixels are left out. A zone without valid pixels gets count 0 and
# empty values. The new columns are named <band>_<stat>, e.g. IMD_mean.
import numpy as np
from rasterio.features import geometry_mask
from rasterio.windows import from_bounds

from geoknit.helpers import band_indices, invalid_mask, match_crs, nodata_value, raster_band_names

KNOWN = ["count", "sum", "mean", "min", "max", "std", "median", "range", "majority"]
wanted = [s.strip().lower() for s in str(stats).split(",") if s.strip()]
unknown = [s for s in wanted if s not in KNOWN]
if unknown or not wanted:
    raise ValueError(f"unknown statistic {', '.join(unknown) or '(none)'}; use {', '.join(KNOWN)}")
index = band_indices(raster, str(band))
if len(index) != 1:
    raise ValueError("choose one band, e.g. 1 or a band name")
name = raster_band_names(raster)[index[0]]
layer = raster.isel(band=index[0])
nodata = nodata_value(raster)
transform = layer.rio.transform()
height, width = int(layer.sizes["y"]), int(layer.sizes["x"])
shapes = match_crs(raster, zones, "the zones").geometry


def summarise(values):
    if values.size == 0:
        return {s: (0 if s == "count" else np.nan) for s in wanted}
    out = {
        "count": int(values.size),
        "sum": float(values.sum()),
        "mean": float(values.mean()),
        "min": float(values.min()),
        "max": float(values.max()),
        "std": float(values.std()),
        "median": float(np.median(values)),
        "range": float(values.max() - values.min()),
    }
    if "majority" in wanted:
        uniques, counts = np.unique(values, return_counts=True)
        out["majority"] = float(uniques[np.argmax(counts)])
    return {s: out[s] for s in wanted}


rows, n_empty = [], 0
for geom in shapes:
    values = np.array([], dtype="float64")
    if geom is not None and not geom.is_empty:
        window = from_bounds(*geom.bounds, transform=transform)
        r0 = max(int(np.floor(window.row_off)), 0)
        c0 = max(int(np.floor(window.col_off)), 0)
        r1 = min(int(np.ceil(window.row_off + window.height)), height)
        c1 = min(int(np.ceil(window.col_off + window.width)), width)
        if r1 > r0 and c1 > c0:
            block = np.asarray(layer.isel(y=slice(r0, r1), x=slice(c0, c1)).values)
            inside = ~geometry_mask(
                [geom],
                out_shape=block.shape,
                transform=transform * transform.translation(c0, r0),
                all_touched=all_touched,
            )
            keep = inside & ~invalid_mask(block, nodata)
            values = block[keep].astype("float64")
    n_empty += values.size == 0
    rows.append(summarise(values))

stats = zones.copy()
for s in wanted:
    column = [row[s] for row in rows]
    stats[f"{name}_{s}"] = np.array(column, dtype="int64" if s == "count" else "float64")
note = f" ({n_empty} without valid pixels)" if n_empty else ""
print(f"{len(stats)} zones, band {name}: {', '.join(wanted)}{note}")
