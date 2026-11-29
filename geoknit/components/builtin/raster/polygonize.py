# geoknit: component
# name: Polygonize
# category: Raster
# group: Convert
# icon: gis:hex-map
# description: Turn connected pixels of equal value into polygons with a value column.
# inputs:
#   raster: Raster
# outputs:
#   polygons: Vector
# tags: [vectorize, raster to vector, convert, contour regions]
# requires: [numpy, rasterio, geopandas]

# --- settings ---
band = 1  # band number or name
connectivity = 4  # options: 4 | 8

# --- code ---
# Note: reads the whole band into memory (polygons can span the raster), so
# use it on class maps rather than continuous values: every distinct value
# gives its own polygons. Nodata pixels are skipped.
import geopandas as gpd
import numpy as np
from rasterio.features import shapes
from shapely.geometry import shape

from geoknit.helpers import band_indices, invalid_mask, nodata_value

index = band_indices(raster, str(band))
if len(index) != 1:
    raise ValueError("choose one band, e.g. 1 or a band name")
values = np.asarray(raster.isel(band=index[0]).values)
valid = ~invalid_mask(values, nodata_value(raster))
# rasterio traces uint8, uint16, int16, int32 and float32 only.
if values.dtype == np.bool_ or values.dtype == np.int8:
    values = values.astype("int16")
elif np.issubdtype(values.dtype, np.integer) and values.dtype.itemsize >= 4:
    if values.dtype != np.int32:  # int64, uint32, uint64
        info = np.iinfo(np.int32)
        used = values[valid]
        if used.size and (used.min() < info.min or used.max() > info.max):
            raise ValueError(
                f"the band's values ({used.min()} to {used.max()}) do not fit int32, which "
                "Polygonize needs: reclassify them to smaller numbers first"
            )
        values = values.astype("int32")
elif np.issubdtype(values.dtype, np.floating) and values.dtype != np.float32:
    values = values.astype("float32")  # float16 and float64
elif values.dtype not in (np.uint8, np.uint16, np.int16):
    raise ValueError(f"cannot polygonize a band of type {values.dtype}")
pieces = list(
    shapes(values, mask=valid, connectivity=int(connectivity), transform=raster.rio.transform())
)
found = np.array([v for _, v in pieces], dtype="float64")
if len(found) and np.all(found == np.round(found)):
    found = found.astype("int64")
polygons = gpd.GeoDataFrame(
    {"value": found}, geometry=[shape(g) for g, _ in pieces], crs=raster.rio.crs
)
print(f"{len(polygons)} polygons, {len(np.unique(found))} distinct values")
