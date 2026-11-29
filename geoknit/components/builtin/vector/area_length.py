# geoknit: component
# name: Area & Length
# category: Vector
# group: Geometry
# icon: gis:measure-area
# description: Add columns area and length to every feature, in CRS units (m² and m for UTM).
# inputs:
#   vector: Vector
# outputs:
#   measured: Vector
# tags: [measure, perimeter, size, surface, calculate area, geometry attributes]
# requires: [geopandas]

# --- code ---
# length is the perimeter of a polygon and the length of a line; points get
# 0 for both. The units are those of the layer's CRS, so a geographic CRS
# (degrees) is refused.
from geoknit.helpers import require_projected

require_projected(vector, "area and length")
for name in ("area", "length"):
    if name in vector.columns:
        raise ValueError(f'a column "{name}" already exists: rename or delete it first')
measured = vector.copy()
measured["area"] = vector.geometry.area.to_numpy()
measured["length"] = vector.geometry.length.to_numpy()
measured = measured.reset_index(drop=True)
measured.attrs = dict(vector.attrs)
print(f"measured {len(measured)} features")
