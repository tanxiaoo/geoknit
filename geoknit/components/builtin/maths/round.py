# geoknit: component
# name: Round
# category: Maths
# group: Functions
# icon: tabler:number-123
# description: Round a number to a number of decimals (digits=0 gives a whole number).
# tags: [decimals, integer, truncate, precision, nearest]
# inputs:
#   x: Number
#   digits: Number
# outputs:
#   result: Number

# --- settings ---
x = 0
digits = 0  # decimals to keep; negative rounds to tens (-1), hundreds (-2), ...

# --- code ---
# Halves go to the even neighbour, as Python's round and Expression's round:
# 2.5 → 2, 3.5 → 4.
import math

try:
    x_finite, digits_finite = math.isfinite(x), math.isfinite(digits)
except OverflowError:  # a whole number beyond the range of floats
    raise ValueError(f"x or digits is too large (x = {x}, digits = {digits})") from None
if not x_finite:
    raise ValueError(f"x must be a finite number, not {x}")
if not digits_finite or digits != int(digits):
    raise ValueError(f"digits must be a whole number, not {digits}")
result = round(float(x), int(digits))
if int(digits) <= 0:
    result = int(result)
