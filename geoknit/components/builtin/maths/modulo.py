# geoknit: component
# name: Modulo
# category: Maths
# group: Operators
# icon: lucide:percent
# description: The remainder of dividing the first number by the second (a % b).
# tags: [remainder, mod, rest, even, odd]
# inputs:
#   a: Number
#   b: Number
# outputs:
#   result: Number

# --- settings ---
a = 0
b = 1

# --- code ---
# The remainder has the sign of b, as in Python: -7 % 3 is 2.
import math

if b == 0:
    raise ValueError(f"cannot take the remainder of a division by zero: b is 0 (a = {a})")
result = a % b
try:
    finite = math.isfinite(result)
except OverflowError:  # a whole number beyond the range of floats
    raise ValueError(f"the result is too large (a = {a}, b = {b})") from None
if not finite:
    raise ValueError(f"a % b is not a finite number (a = {a}, b = {b})")
