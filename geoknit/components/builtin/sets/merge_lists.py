# geoknit: component
# name: Merge Lists
# category: Sets
# group: List
# icon: lucide:list-plus
# description: One list from several wires, in the order they are connected.
# tags: [combine, join lists, append, concatenate lists, flatten]
# inputs:
#   items: {type: Any, access: list}
# outputs:
#   merged: {like: items, access: list}

# --- code ---
# A list input already merges everything wired into it (wires in order,
# a list wire's elements in place); this component names that step so the
# canvas reads well. All wires must carry the same type.
merged = list(items)
print(f"{len(merged)} items")
