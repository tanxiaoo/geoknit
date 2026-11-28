# geoknit: component
# name: Multiply
# category: Maths
# group: Operators
# icon: lucide:x
# description: Multiply two numbers.
# tags: [times, product]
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

result = a * b
if not math.isfinite(result):
    raise ValueError(f"a * b is not a finite number (a = {a}, b = {b})")
