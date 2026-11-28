# geoknit: component
# name: Format
# category: Sets
# group: Text
# icon: lucide:text-cursor-input
# description: Build a text from a template with the inputs in braces, e.g. {a}_{b}.tif.
# tags: [template, string, text, filename, path, join]
# ports: {inputs: editable, types: [Text, Number]}
# inputs:
#   a: Text
# outputs:
#   text: Text

# --- settings ---
template = "{a}_{b}.tif"  # {name} is replaced by the input of that name; {a:.2f} formats a number

# --- code ---
# The names the template can use are the inputs, which you can add and rename
# in Settings › Inputs; they all arrive in the dict INPUTS.
import string

names = ", ".join(INPUTS) or "none"
try:
    fields = [f for _, f, _, _ in string.Formatter().parse(template) if f is not None]
except ValueError as exc:
    raise ValueError(
        f"the template is not valid: {exc} (write {{{{ and }}}} for a brace)"
    ) from None
for field in fields:
    if field == "" or field.isdigit():
        raise ValueError("write the input name in the braces, e.g. {a}, not {}")
    name = field
    if not name.isidentifier():
        raise ValueError(f"{{{field}}}: write only an input name in the braces, e.g. {{a}}")
    if name not in INPUTS:
        raise ValueError(
            f'the template uses {{{name}}} but there is no input "{name}" (inputs: {names}): '
            f"add it in Settings › Inputs, or remove {{{name}}} from the template"
        )
try:
    text = template.format(**INPUTS)
except (ValueError, TypeError, AttributeError, IndexError, KeyError) as exc:
    raise ValueError(f'cannot fill the template "{template}": {exc}') from None
