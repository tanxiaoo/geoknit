# geoknit: component
# name: Reproject Raster
# category: Raster
# group: Extent
# icon: gis:coord-system
# description: Warp a raster to another coordinate reference system, optionally at a new resolution.
# inputs:
#   raster: Raster
#   crs: Text
# outputs:
#   reprojected: Raster
# tags: [warp, transform, projection, epsg, resample]
# requires: [rioxarray, pyproj]

# --- settings ---
resolution = None  # pixel size in the units of the new CRS; None keeps about the same detail
resampling = "nearest"  # options: nearest | bilinear | cubic | average | mode

# --- code ---
# Note: reprojecting reads the whole raster into memory (as Align Raster does).
from pyproj import CRS
from rasterio.enums import Resampling

from geoknit.helpers import raster_band_names

try:
    target = CRS.from_user_input(crs.strip() if isinstance(crs, str) else crs)
except Exception as err:
    raise ValueError(f'not a CRS: "{crs}" (use e.g. EPSG:32632 or a WKT/PROJ string)') from err
options = {}
if resolution:
    if float(resolution) <= 0:
        raise ValueError("resolution must be greater than 0")
    options["resolution"] = float(resolution)
METHODS = ("nearest", "bilinear", "cubic", "average", "mode")
method = str(resampling).strip().lower()
if method not in METHODS:
    raise ValueError(f'unknown resampling "{resampling}"; use one of {", ".join(METHODS)}')
reprojected = raster.rio.reproject(target, resampling=Resampling[method], **options)
reprojected.attrs["long_name"] = tuple(raster_band_names(raster))
res_x, res_y = reprojected.rio.resolution()
print(
    f"reprojected to {target.to_string()}: {reprojected.sizes['x']} × "
    f"{reprojected.sizes['y']} px of {abs(res_x):g} × {abs(res_y):g}"
)
