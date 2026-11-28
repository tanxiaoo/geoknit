# geoknit: component
# name: Equal
# category: Maths
# group: Compare
# icon: lucide:equal
# description: True when two numbers are equal, or differ by at most the tolerance.
# tags: [compare, equals, same]
# inputs:
#   a: Number
#   b: Number
# outputs:
#   result: Boolean

# --- settings ---
a = 0
b = 0
tolerance = 0  # largest difference still counted as equal

# --- code ---
import math

if not tolerance >= 0:
    raise ValueError(f"tolerance must be 0 or more, not {tolerance}")
for name, value in (("a", a), ("b", b)):
    if math.isnan(value):
        raise ValueError(f"{name} is not a number (NaN): cannot compare a = {a} with b = {b}")
result = bool(a == b or abs(a - b) <= tolerance)
