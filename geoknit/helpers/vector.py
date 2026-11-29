"""The CRS rule of the Vector components (change 04, section 1).

When a component combines two layers, the second is reprojected to the CRS
of the first, with one printed line saying so (``match_crs``). Distances and
areas are in CRS units, so they are refused on a geographic CRS
(``require_projected``).
"""

from __future__ import annotations

from typing import Any

PROJECTED_HINT = "reproject to a projected CRS first (e.g. EPSG:32632)"
"""The end of every "distances need a projected CRS" error."""


def _crs_of(layer: Any) -> Any:
    """The CRS of a Vector (GeoDataFrame) or a Raster (``.rio.crs``), or None."""
    crs = getattr(layer, "crs", None)
    if crs is None and hasattr(layer, "rio"):
        crs = layer.rio.crs
    return crs


def _crs_name(crs: Any) -> str:
    to_string = getattr(crs, "to_string", None)
    return to_string() if callable(to_string) else str(crs)


def match_crs(first: Any, second: Any, label: str = "the second input") -> Any:
    """``second`` (a Vector) in the CRS of ``first``, printing a line if it was reprojected.

    ``first`` may be a Vector or a Raster. Two layers without a CRS are taken
    as they are; one layer without a CRS next to one with a CRS is an error,
    because they cannot be lined up.
    """
    target, source = _crs_of(first), second.crs
    if target is None and source is None:
        return second
    if target is None or source is None:
        missing = label if source is None else "the first input"
        raise ValueError(f"{missing} has no CRS, so the two layers cannot be lined up")
    if source == target:
        return second
    print(f"{label} reprojected from {_crs_name(source)} to {_crs_name(target)}")
    return second.to_crs(target)


def require_projected(layer: Any, what: str) -> None:
    """Refuse a geographic CRS (degrees) for ``what``, e.g. ``"distance"``."""
    crs = _crs_of(layer)
    if crs is not None and getattr(crs, "is_geographic", False):
        raise ValueError(
            f"{what} is in CRS units and {_crs_name(crs)} is in degrees: {PROJECTED_HINT}"
        )
