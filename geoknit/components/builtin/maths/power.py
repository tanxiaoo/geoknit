# geoknit: component
# name: Power
# category: Maths
# group: Operators
# icon: lucide:superscript
# description: Raise the first number to the power of the second (a ** b).
# tags: [exponent, square, pow, raise]
# inputs:
#   a: Number
#   b: Number
# outputs:
#   result: Number

# --- settings ---
a = 1
b = 1

# --- code ---
import math

if a == 0 and b < 0:
    raise ValueError(f"0 to a negative power is a division by zero (a = {a}, b = {b})")
if a < 0 and b != int(b):
    raise ValueError(
        f"a negative number to a fractional power is not a real number (a = {a}, b = {b})"
    )
whole = all(isinstance(v, int) and not isinstance(v, bool) for v in (a, b))
if whole and b > 0 and abs(a) > 1 and b * math.log10(abs(a)) > 310:
    raise ValueError(f"the result is too large (a = {a}, b = {b})")
try:
    result = a**b
except OverflowError:
    raise ValueError(f"a ** b is too large to compute (a = {a}, b = {b})") from None
try:
    finite = math.isfinite(result)
except OverflowError:  # a whole number beyond the range of floats
    raise ValueError(f"the result is too large (a = {a}, b = {b})") from None
if not finite:
    raise ValueError(f"a ** b is not a finite number (a = {a}, b = {b})")
