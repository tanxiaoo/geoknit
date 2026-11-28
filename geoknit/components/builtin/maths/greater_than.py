# geoknit: component
# name: Greater Than
# category: Maths
# group: Compare
# icon: tabler:math-greater
# description: True when the first number is greater than the second (or equal, if set).
# tags: [compare, larger, bigger, more, threshold]
# inputs:
#   a: Number
#   b: Number
# outputs:
#   result: Boolean

# --- settings ---
a = 0
b = 0
or_equal = False  # True: a >= b

# --- code ---
import math

for name, value in (("a", a), ("b", b)):
    if math.isnan(value):
        raise ValueError(f"{name} is not a number (NaN): cannot compare a = {a} with b = {b}")
result = bool(a >= b if or_equal else a > b)
