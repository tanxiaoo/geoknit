# geoknit: component
# name: Clip
# category: Vector
# group: Overlay
# icon: lucide:scissors
# description: Keep only the parts of the features that are inside the mask polygons.
# inputs:
#   vector: Vector
#   mask: Vector
# outputs:
#   clipped: Vector
# tags: [cut, extract by mask, cookie cutter]
# requires: [geopandas, shapely]

# --- code ---
# The mask is reprojected to the vector's CRS if needed (a line says so) and
# its features act as one. Features outside it are dropped; the others keep
# their attributes. A clipped feature keeps only parts of its own kind (a
# polygon that only touches the mask along an edge is dropped, not turned
# into a line).
from typing import Any

import shapely

from geoknit.helpers import match_crs

FAMILY = {
    "Point": "point",
    "MultiPoint": "point",
    "LineString": "line",
    "LinearRing": "line",
    "MultiLineString": "line",
    "Polygon": "polygon",
    "MultiPolygon": "polygon",
}


def same_kind(piece: Any, original: Any) -> Any:
    """The parts of ``piece`` of the same kind as ``original`` (None if none)."""
    if piece is None or piece.is_empty or original is None:
        return None
    family = FAMILY.get(original.geom_type)
    if family is None or FAMILY.get(piece.geom_type) == family:
        return piece
    parts = [p for p in shapely.get_parts(piece) if FAMILY.get(p.geom_type) == family]
    parts = [p for p in parts if not p.is_empty]
    if not parts:
        return None
    return parts[0] if len(parts) == 1 else shapely.union_all(parts)


mask = match_crs(vector, mask, "mask")
area = shapely.union_all(mask.geometry.values)
pieces = vector.geometry.intersection(area)
geometry = pieces.copy()
geometry[:] = [same_kind(p, g) for p, g in zip(pieces, vector.geometry, strict=True)]
keep = ~(geometry.isna() | geometry.is_empty)
clipped = vector.copy()
clipped[vector.geometry.name] = geometry
clipped = clipped[keep.values].reset_index(drop=True)
clipped.attrs = dict(vector.attrs)
print(f"{len(clipped)} of {len(vector)} features inside the mask")
