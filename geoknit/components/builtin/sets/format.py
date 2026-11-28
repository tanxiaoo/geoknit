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
import re
import string

MAX_WIDTH = 1000
names = ", ".join(INPUTS) or "none"


def check(field: str) -> None:
    """A field may only be the name of an input: no {}, {0}, {a.b} or {a[0]}."""
    if field == "" or field.isdigit():
        raise ValueError("write the input name in the braces, e.g. {a}, not {}")
    if not field.isidentifier():
        raise ValueError(f"{{{field}}}: write only an input name in the braces, e.g. {{a}}")
    if field not in INPUTS:
        raise ValueError(
            f'the template uses {{{field}}} but there is no input "{field}" (inputs: {names}): '
            f"add it in Settings › Inputs, or remove {{{field}}} from the template"
        )


def fields_of(text: str) -> list[str]:
    """Every field of ``text``, also those inside a format spec ({a:>{w}})."""
    out: list[str] = []
    for _, field, spec, _ in string.Formatter().parse(text):
        if field is not None:
            out.append(field)
        if spec:
            out.extend(fields_of(spec))
    return out


class Template(string.Formatter):
    """str.format that looks up only input names and caps widths and precisions."""

    def get_field(self, field_name: str, args: object, kwargs: dict) -> tuple[object, str]:
        check(field_name)
        return kwargs[field_name], field_name

    def format_field(self, value: object, format_spec: str) -> str:
        for number in re.findall(r"\d+", format_spec):
            if len(number) > 4 or int(number) > MAX_WIDTH:
                raise ValueError(
                    f'the number {number} in the format "{format_spec}" is too large '
                    f"(widths and precisions are at most {MAX_WIDTH})"
                )
        return super().format_field(value, format_spec)


try:
    fields = fields_of(template)
except ValueError as exc:
    raise ValueError(
        f"the template is not valid: {exc} (write {{{{ and }}}} for a brace)"
    ) from None
for field in fields:
    check(field)
try:
    text = Template().vformat(template, (), INPUTS)
except (ValueError, TypeError, AttributeError, IndexError, KeyError) as exc:
    raise ValueError(f'cannot fill the template "{template}": {exc}') from None
