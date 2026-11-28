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
result = a / b
if not math.isfinite(result):
    raise ValueError(f"a / b is not a finite number (a = {a}, b = {b})")
