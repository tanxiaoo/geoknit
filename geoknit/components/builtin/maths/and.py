# geoknit: component
# name: And
# category: Maths
# group: Logic
# icon: tabler:logic-and
# description: True when both inputs are True.
# tags: [both, all, logic, boolean]
# inputs:
#   a: Boolean
#   b: Boolean
# outputs:
#   result: Boolean

# --- settings ---
a = False
b = False

# --- code ---
result = bool(a and b)
