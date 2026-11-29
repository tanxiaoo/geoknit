# geoknit: component
# name: Reverse List
# category: Sets
# group: List
# icon: lucide:arrow-down-up
# description: The same list in the opposite order, last element first.
# tags: [flip, invert, backwards, reverse order]
# inputs:
#   items: {type: Any, access: list}
# outputs:
#   reversed: {like: items, access: list}

# --- code ---
# slicing, not the reversed() builtin: the output is called "reversed" too
reversed = list(items)[::-1]
