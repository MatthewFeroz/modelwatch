from __future__ import annotations

import re
from html import escape


def markdown_to_html(markdown: str) -> str:
    lines: list[str] = []
    for line in markdown.splitlines():
        text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)
        text = re.sub(r"`([^`]+)`", r"<code>\1</code>", escape(text, quote=False)).replace("**", "")
        if heading := re.match(r"##\s+(.*?)\s*(?:\{#.*\})?$", text):
            text = f"</li><h2>{heading.group(1)}</h2>"
        elif re.match(r"\*\s", text):
            text = f"</li><li>{text[1:].strip()}"
        lines.append(text)
    return "\n".join(lines)
