"""Raster utilities shared by the built-in components.

Everything here keeps rasters lazy: band selection and masks work on the
dask-backed array, and ``write_cog`` writes window by window.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from geoknit.core.types import RASTER_CHUNKS, raster_band_names

__all__ = [
    "RASTER_CHUNKS",
    "band_indices",
    "check_same_grid",
    "invalid_mask",
    "nodata_value",
    "raster_band_names",
    "select_bands",
    "write_cog",
]


def band_indices(raster: Any, bands: str | list[Any]) -> list[int]:
    """0-based indices for ``"1,2,3"``, ``"A00,A05"`` or a list of numbers or names.

    Raises ``ValueError`` naming every band that is not in the raster.
    """
    names = raster_band_names(raster)
    items = [b.strip() for b in bands.split(",")] if isinstance(bands, str) else list(bands)
    items = [b for b in items if b != ""]
    if not items:
        raise ValueError("no bands given; write numbers like 1,2,3 or names like A00,A01")
    out: list[int] = []
    missing: list[str] = []
    for item in items:
        text = str(item)
        if text in names:
            out.append(names.index(text))
        elif text.isdigit() and 1 <= int(text) <= len(names):
            out.append(int(text) - 1)
        else:
            missing.append(text)
    if missing:
        raise ValueError(
            f"the raster has no band {', '.join(missing)} (it has {len(names)}: {', '.join(names)})"
        )
    return out


def select_bands(raster: Any, bands: str | list[Any]) -> Any:
    """The chosen bands, in the given order, with their names kept."""
    idx = band_indices(raster, bands)
    names = raster_band_names(raster)
    out = raster.isel(band=idx)
    out = out.assign_coords(band=list(range(1, len(idx) + 1)))
    out.attrs["long_name"] = tuple(names[i] for i in idx)
    return out


def check_same_grid(rasters: dict[str, Any], hint: str = "use Align Raster first") -> None:
    """Raise ``ValueError`` unless all ``rasters`` (label → raster) share one grid.

    The grid is the CRS, the pixel transform and the size in pixels. The message
    names the first raster that differs, what differs, and ``hint``.
    """
    import rioxarray  # noqa: F401  (registers .rio)

    items = list(rasters.items())
    if len(items) < 2:
        return
    first_label, first = items[0]

    def grid(da: Any) -> tuple[Any, tuple[float, ...], tuple[int, int]]:
        return da.rio.crs, tuple(da.rio.transform())[:6], (int(da.sizes["y"]), int(da.sizes["x"]))

    crs0, transform0, shape0 = grid(first)
    for label, da in items[1:]:
        crs, transform, shape = grid(da)
        if crs != crs0:
            what = f"CRS {crs} vs {crs0}"
        elif shape != shape0:
            what = f"size {shape[1]} × {shape[0]} px vs {shape0[1]} × {shape0[0]} px"
        elif not all(
            abs(a - b) <= 1e-9 * max(1.0, abs(b))
            for a, b in zip(transform, transform0, strict=True)
        ):
            what = "pixel size or position"
        else:
            continue
        raise ValueError(f"{label} is not on the grid of {first_label} ({what}): {hint}")


def nodata_value(raster: Any) -> Any:
    """The nodata value still present in the data (``None`` when masked to NaN)."""
    import rioxarray  # noqa: F401  (registers .rio)

    if raster.rio.encoded_nodata is not None:
        return None  # masked=True: nodata already became NaN
    return raster.rio.nodata


def invalid_mask(values: Any, nodata: Any) -> Any:
    """True where ``values`` is NaN or equal to ``nodata``."""
    import numpy as np

    v = np.asarray(values)
    bad = np.isnan(v) if np.issubdtype(v.dtype, np.floating) else np.zeros(v.shape, dtype=bool)
    if nodata is not None and not (isinstance(nodata, float) and np.isnan(nodata)):
        bad = bad | (v == nodata)
    return bad


def bounds_window(
    bounds: Any, transform: Any, height: int, width: int
) -> tuple[int, int, int, int]:
    """The pixel rows and columns ``(r0, r1, c0, c1)`` covering ``bounds``
    (minx, miny, maxx, maxy), clipped to the grid; empty when ``r1 <= r0`` or
    ``c1 <= c0``. Works whichever way the rows run (y down or up)."""
    import math

    inv = ~transform
    corners = [inv * (x, y) for x in (bounds[0], bounds[2]) for y in (bounds[1], bounds[3])]
    c0 = max(math.floor(min(c for c, _ in corners)), 0)
    c1 = min(math.ceil(max(c for c, _ in corners)), width)
    r0 = max(math.floor(min(r for _, r in corners)), 0)
    r1 = min(math.ceil(max(r for _, r in corners)), height)
    return int(r0), int(r1), int(c0), int(c1)


def write_cog(raster: Any, path: str | Path, compress: str = "deflate") -> Path:
    """Write ``raster`` as a Cloud Optimized GeoTIFF, window by window.

    A tiled GeoTIFF is written first (so a lazy raster is computed one window
    at a time), then copied to a COG with overviews. Band names become band
    descriptions.
    """
    import threading

    import rasterio.shutil
    import rioxarray  # noqa: F401  (registers .rio)

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.tmp{path.suffix or '.tif'}")
    method = "NONE" if compress.lower() == "none" else compress.upper()
    out = raster.copy()
    out.attrs["long_name"] = tuple(raster_band_names(raster))
    chunked = hasattr(raster.data, "dask")
    try:
        out.rio.to_raster(
            tmp,
            driver="GTiff",
            tiled=True,
            blockxsize=512,
            blockysize=512,
            compress=method,
            lock=threading.Lock() if chunked else None,
        )
        rasterio.shutil.copy(tmp, path, driver="COG", COMPRESS=method)
    finally:
        tmp.unlink(missing_ok=True)
    return path
