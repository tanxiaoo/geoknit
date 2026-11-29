# geoknit: component
# name: Rename Bands
# category: Raster
# group: Bands
# icon: gis:tags
# description: Give the bands of a raster new names, e.g. "B4, B8", one per band in order.
# tags: [band names, label, relabel]
# inputs:
#   raster: Raster
#   names: Text
# outputs:
#   renamed: Raster

# --- code ---
from geoknit.helpers import raster_band_names

old = raster_band_names(raster)
new = [n.strip() for n in str(names).split(",")]
if new == [""]:
    raise ValueError(f"no names given: write {len(old)} name(s) such as {', '.join(old)}")
if len(new) != len(old):
    raise ValueError(
        f"{len(new)} name(s) given but the raster has {len(old)} band(s): {', '.join(old)}"
    )
empty = [str(i + 1) for i, n in enumerate(new) if not n]
if empty:
    raise ValueError(f"name {', '.join(empty)} is empty")
repeated = sorted({n for n in new if new.count(n) > 1})
if repeated:
    raise ValueError(f"band names must differ: {', '.join(repeated)} given twice")
renamed = raster.copy()
renamed.attrs["long_name"] = tuple(new)
print(", ".join(f"{a} → {b}" for a, b in zip(old, new, strict=True)))
