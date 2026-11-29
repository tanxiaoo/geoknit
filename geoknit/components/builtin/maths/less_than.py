# geoknit: component
# name: Less Than
# category: Maths
# group: Compare
# icon: tabler:math-lower
# description: True when the first number is less than the second (or equal, if set).
# tags: [compare, smaller, lower, fewer, threshold]
# inputs:
#   a: Number
#   b: Number
# outputs:
#   result: Boolean

# --- settings ---
a = 0
b = 0
or_equal = False  # True: a <= b

# --- code ---
import math

for name, value in (("a", a), ("b", b)):
    if math.isnan(value):
        raise ValueError(f"{name} is not a number (NaN): cannot compare a = {a} with b = {b}")
result = bool(a <= b if or_equal else a < b)
