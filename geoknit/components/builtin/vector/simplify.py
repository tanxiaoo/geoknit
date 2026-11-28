# geoknit: component
# name: Simplify
# category: Vector
# group: Geometry
# icon: gis:simplify
# description: Remove vertices so no edge moves more than tolerance (in CRS units).
# inputs:
#   vector: Vector
#   tolerance: Number
# outputs:
#   simplified: Vector
# tags: [generalize, generalise, smooth, douglas-peucker, reduce vertices]
# requires: [geopandas, shapely]

# --- settings ---
tolerance = 10
preserve_topology = True  # True keeps polygons valid (no self-crossings, holes stay inside)

# --- code ---
# Douglas-Peucker. The tolerance is in the units of the layer's CRS (metres
# for UTM), so a geographic CRS (degrees) is refused.
import shapely

from geoknit.helpers import require_projected

if not tolerance >= 0:
    raise ValueError(f"tolerance must be 0 or more, not {tolerance}")
require_projected(vector, "tolerance")
geometry = vector.geometry.simplify(float(tolerance), preserve_topology=bool(preserve_topology))
simplified = vector.copy()
simplified[vector.geometry.name] = geometry
simplified = simplified.reset_index(drop=True)
simplified.attrs = dict(vector.attrs)
before = int(shapely.get_num_coordinates(vector.geometry.values).sum())
after = int(shapely.get_num_coordinates(geometry.values).sum())
print(f"{before} vertices simplified to {after}")
