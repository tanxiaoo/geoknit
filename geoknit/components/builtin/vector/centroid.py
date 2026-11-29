# geoknit: component
# name: Centroid
# category: Vector
# group: Points
# icon: lucide:locate-fixed
# description: One point per feature at its centre, keeping the attributes.
# inputs:
#   vector: Vector
# outputs:
#   centroids: Vector
# tags: [center, centre, point on surface, label point]
# requires: [geopandas]

# --- settings ---
inside = False  # True: a point guaranteed inside the feature (point on surface)

# --- code ---
# The centroid of a C-shaped polygon or of a curved line can fall outside it;
# inside=True uses shapely's representative_point, which is always on the
# feature. Empty geometries stay empty.
import warnings

geometry = vector.geometry
with warnings.catch_warnings():
    # geopandas warns that centroids are approximate on a geographic CRS;
    # for a point per feature that is good enough.
    warnings.simplefilter("ignore", UserWarning)
    points = geometry.representative_point() if inside else geometry.centroid
centroids = vector.copy()
centroids[geometry.name] = points
centroids = centroids.reset_index(drop=True)
centroids.attrs = dict(vector.attrs)
print(f"{len(centroids)} points")
