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
try:
    result = a**b
except OverflowError:
    raise ValueError(f"a ** b is too large to compute (a = {a}, b = {b})") from None
if not math.isfinite(result):
    raise ValueError(f"a ** b is not a finite number (a = {a}, b = {b})")
