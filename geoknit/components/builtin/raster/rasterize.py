# geoknit: component
# name: Rasterize
# category: Raster
# group: Convert
# icon: gis:grid
# description: Burn the features of a vector layer into a raster on the grid of a reference raster.
# inputs:
#   vector: Vector
#   reference: Raster
#   field: Text
# outputs:
#   raster: Raster
# tags: [burn, vector to raster, convert, polygon to raster]
# requires: [numpy, rasterio, dask, geopandas]

# --- settings ---
field = ""  # a numeric column whose value is burned; empty = burn 1
all_touched = False  # options: True | False
fill = 0  # value of the pixels no feature covers

# --- code ---
# The result is lazy: it is computed one window at a time when it is used or
# written. Where features overlap, the last one in the layer wins.
import dask.array as da
import numpy as np
import pandas as pd
import xarray as xr
from rasterio.features import rasterize as burn
from shapely.geometry import box

from geoknit.helpers import RASTER_CHUNKS, match_crs

layer = match_crs(reference, vector, "the vector")
layer = layer[layer.geometry.notna() & ~layer.geometry.is_empty]
column = str(field).strip() if field is not None else ""
if column:
    if column not in layer.columns:
        columns = ", ".join(str(c) for c in layer.columns if c != layer.geometry.name)
        raise ValueError(f'the vector has no field "{column}" (fields: {columns or "none"})')
    if not (
        pd.api.types.is_numeric_dtype(layer[column]) or pd.api.types.is_bool_dtype(layer[column])
    ):
        raise ValueError(
            f'field "{column}" is not numeric; burn a numeric field (or leave it empty)'
        )
    layer = layer[layer[column].notna()]
    burned = layer[column].to_numpy()
    out_dtype = np.result_type(burned.dtype, np.min_scalar_type(fill))
    if out_dtype == np.bool_:
        out_dtype = np.dtype("uint8")
    if out_dtype.itemsize > 4 and np.issubdtype(out_dtype, np.floating):
        out_dtype = np.dtype("float32")
    if out_dtype.itemsize > 4 and np.issubdtype(out_dtype, np.integer):
        # rasterio burns at most 32-bit integers: int32 when the values fit,
        # else float64 when they are exact in it, else refuse.
        low = min(int(burned.min()) if len(burned) else 0, int(fill))
        high = max(int(burned.max()) if len(burned) else 0, int(fill))
        info = np.iinfo(np.int32)
        if info.min <= low and high <= info.max:
            out_dtype = np.dtype("int32")
        elif max(abs(low), abs(high)) <= 2**53:
            out_dtype = np.dtype("float64")
        else:
            raise ValueError(
                f'field "{column}" has values ({low} to {high}) too large to burn exactly'
            )
    label = column
else:
    burned = np.ones(len(layer), dtype="uint8")
    out_dtype = np.result_type(np.uint8, np.min_scalar_type(fill))
    label = "rasterized"
if out_dtype == np.int8:
    out_dtype = np.dtype("int16")  # rasterio cannot burn int8 everywhere
geoms = layer.geometry.to_numpy()
tree = layer.sindex
transform = reference.rio.transform()
height, width = int(reference.sizes["y"]), int(reference.sizes["x"])


def _block(block_info: dict | None = None) -> np.ndarray:
    loc = block_info[None]["array-location"]
    (r0, r1), (c0, c1) = loc[1], loc[2]
    window_transform = transform * transform.translation(c0, r0)
    x0, y0 = window_transform * (0, 0)
    x1, y1 = window_transform * (c1 - c0, r1 - r0)
    hits = tree.query(box(min(x0, x1), min(y0, y1), max(x0, x1), max(y0, y1)))
    out = np.full((r1 - r0, c1 - c0), fill, dtype=out_dtype)
    if len(hits):
        hits = np.sort(hits)  # keep the layer order: the last feature wins
        out = burn(
            zip(geoms[hits], burned[hits], strict=True),
            out_shape=out.shape,
            transform=window_transform,
            fill=fill,
            all_touched=all_touched,
            dtype=out_dtype,
        )
    return out[np.newaxis]


chunks = (
    (1,),
    da.core.normalize_chunks(RASTER_CHUNKS["y"], (height,))[0],
    da.core.normalize_chunks(RASTER_CHUNKS["x"], (width,))[0],
)
data = da.map_blocks(_block, dtype=out_dtype, chunks=chunks)
raster = xr.DataArray(
    data,
    dims=("band", "y", "x"),
    coords={"band": [1], "y": reference.y, "x": reference.x},
    attrs={"long_name": (label,)},
)
raster = raster.rio.write_crs(reference.rio.crs).rio.write_transform(transform)
print(f"{len(layer)} features burned into {width} × {height} px ({out_dtype}, fill {fill})")
