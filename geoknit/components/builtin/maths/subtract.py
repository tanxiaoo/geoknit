# geoknit: component
# name: Subtract
# category: Maths
# group: Operators
# icon: lucide:minus
# description: Subtract the second number from the first.
# tags: [minus, difference]
# inputs:
#   a: Number
#   b: Number
# outputs:
#   result: Number

# --- settings ---
a = 0
b = 0

# --- code ---
import math

result = a - b
if not math.isfinite(result):
    raise ValueError(f"a - b is not a finite number (a = {a}, b = {b})")
