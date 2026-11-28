# geoknit: component
# name: Divide
# category: Maths
# group: Operators
# icon: lucide:divide
# description: Divide the first number by the second.
# tags: [ratio, quotient]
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

if b == 0:
    raise ValueError(f"cannot divide by zero: b is 0 (a = {a})")
try:
    result = a / b
except OverflowError:  # whole numbers whose quotient is beyond the range of floats
    raise ValueError(f"the result is too large (a = {a}, b = {b})") from None
try:
    finite = math.isfinite(result)
except OverflowError:  # a whole number beyond the range of floats
    raise ValueError(f"the result is too large (a = {a}, b = {b})") from None
if not finite:
    raise ValueError(f"a / b is not a finite number (a = {a}, b = {b})")
