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
if values.dtype == np.float64 or values.dtype == np.int64:
    values = values.astype("float32" if values.dtype == np.float64 else "int32")
elif values.dtype == np.bool_ or values.dtype == np.int8:
    values = values.astype("int16")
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
