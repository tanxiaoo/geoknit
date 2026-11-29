# geoknit: component
# name: Sort List
# category: Sets
# group: List
# icon: lucide:arrow-down-wide-narrow
# description: Sort a list of numbers or texts, smallest or A first.
# tags: [order, ascending, descending, rank]
# inputs:
#   items: {type: Any, access: list}
# outputs:
#   sorted: {like: items, access: list}

# --- settings ---
reverse = False  # True: largest or Z first

# --- code ---
import builtins
import math
import numbers


def kind(value: object) -> str:
    if isinstance(value, bool) or type(value).__name__ in ("bool_", "bool"):
        return "Boolean"
    if isinstance(value, numbers.Real):
        return "Number"
    if isinstance(value, str):
        return "Text"
    return type(value).__name__


kinds = {kind(v) for v in items}
if kinds - {"Number", "Text"}:
    other = builtins.sorted(kinds - {"Number", "Text"})
    raise ValueError(f"Sort List sorts Numbers or Text only, not {', '.join(other)}")
if len(kinds) > 1:
    raise ValueError("cannot sort Numbers and Text together: the list mixes both")
if any(isinstance(v, numbers.Real) and math.isnan(v) for v in items):
    raise ValueError("cannot sort a list with NaN (not a number) in it")
# builtins.sorted: the output is called "sorted" too
sorted = builtins.sorted(items, reverse=bool(reverse))
