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
try:
    finite = math.isfinite(result)
except OverflowError:  # a whole number beyond the range of floats
    raise ValueError(f"the result is too large (a = {a}, b = {b})") from None
if not finite:
    raise ValueError(f"a - b is not a finite number (a = {a}, b = {b})")
