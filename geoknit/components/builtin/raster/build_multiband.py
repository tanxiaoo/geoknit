# geoknit: component
# name: Build Multiband
# category: Raster
# group: Bands
# icon: gis:layer-stack
# description: Stack rasters on the same grid into one multi-band raster, keeping their band names.
# tags: [stack, composite, merge bands, layer stack]
# inputs:
#   rasters: {type: Raster, access: list}
# outputs:
#   stacked: Raster
# requires: [rioxarray, xarray]

# --- settings ---
names = ""  # empty: keep the band names; or rename all bands, e.g. "B4, B8"

# --- code ---
# Stays lazy: the bands are joined without reading pixels.
import xarray as xr

from geoknit.helpers import check_same_grid, raster_band_names

if not rasters:
    raise ValueError("no rasters to stack: wire one or more rasters into rasters")
check_same_grid(
    {f"raster {i + 1}": r for i, r in enumerate(rasters)},
    hint="put them on one grid with Align Raster first",
)
stacked = xr.concat(list(rasters), dim="band", join="override", coords="minimal", compat="override")
stacked = stacked.assign_coords(band=list(range(1, stacked.sizes["band"] + 1)))

band_names: list[str] = []
for r in rasters:
    band_names += raster_band_names(r)
wanted = [n.strip() for n in str(names).split(",") if n.strip()]
if wanted:
    if len(wanted) != len(band_names):
        raise ValueError(
            f"names gives {len(wanted)} name(s) but the stack has {len(band_names)} bands"
        )
    band_names = wanted
unique: list[str] = []
for n in band_names:  # a repeated name gets _2, _3, ...
    k, name = 1, n
    while name in unique:
        k += 1
        name = f"{n}_{k}"
    unique.append(name)
stacked.attrs["long_name"] = tuple(unique)
print(f"{len(unique)} bands: " + ", ".join(unique))
