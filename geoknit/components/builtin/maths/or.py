# geoknit: component
# name: Or
# category: Maths
# group: Logic
# icon: tabler:logic-or
# description: True when at least one input is True.
# tags: [either, any, logic, boolean]
# inputs:
#   a: Boolean
#   b: Boolean
# outputs:
#   result: Boolean

# --- settings ---
a = False
b = False

# --- code ---
result = bool(a or b)
