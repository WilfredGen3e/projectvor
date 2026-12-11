"""Simple templates: `{{name}}` for values and `{{#if telegram}}…{{/if}}` for optional blocks.

Deliberately without Jinja: fewer dependencies, and an unknown variable is always an error instead of
silently leaving an empty spot.
"""

from __future__ import annotations

import re

_VAR = re.compile(r"\{\{\s*([a-z_][a-z0-9_]*)\s*\}\}")
_IF = re.compile(r"\{\{#if\s+([a-z_][a-z0-9_]*)\s*\}\}\n?(.*?)\{\{/if\}\}\n?", re.DOTALL)


class TemplateError(ValueError):
    pass


def fill_in(text: str, values: dict[str, object], *, source: str = "template") -> str:
    """Replace blocks and variables. Unknown names raise a TemplateError."""

    def block(m: re.Match) -> str:
        name = m.group(1)
        if name not in values:
            raise TemplateError(f"{source}: unknown condition '{name}'")
        return m.group(2) if values[name] else ""

    # Comments for whoever edits the template do not belong in the result.
    text = re.sub(r"^<!-- Template:.*?-->\n\n?", "", text, flags=re.MULTILINE)
    text = _IF.sub(block, text)

    def var(m: re.Match) -> str:
        name = m.group(1)
        if name not in values:
            raise TemplateError(f"{source}: unknown variable '{{{{{name}}}}}'")
        return str(values[name])

    text = _VAR.sub(var, text)
    if "{{" in text:
        raise TemplateError(f"{source}: unfilled template leftovers")
    # Remove lines that became empty after filling ("- " without content).
    text = re.sub(r"^- *\n", "", text, flags=re.MULTILINE)
    # A removed block does not leave a gap of several blank lines.
    return re.sub(r"\n{3,}", "\n\n", text)
