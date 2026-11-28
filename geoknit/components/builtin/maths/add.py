# geoknit: component
# name: Add
# category: Maths
# group: Operators
# icon: lucide:plus
# description: Add two numbers.
# tags: [sum, plus]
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

result = a + b
if not math.isfinite(result):
    raise ValueError(f"a + b is not a finite number (a = {a}, b = {b})")
