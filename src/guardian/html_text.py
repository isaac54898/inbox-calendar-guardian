"""Split an HTML mail part into visible text and hidden-markup text.

An inbox agent that reads a message as plain text cannot tell visible
words from words hidden by styling. That distinction matters: an
instruction hidden with white-on-white text, ``display:none`` or an
HTML comment is a classic smuggling technique, while the same words in
the visible body are an ordinary (if suspicious) instruction. This
module does the split at the mail-reading layer, so the classifier can
treat hidden-markup text as a suspicious signal instead of body text.

Hidden is defined narrowly — only styling that makes text invisible in
a normal mail client:

- ``display:none`` or ``visibility:hidden`` on the element (or an
  ancestor),
- ``font-size`` of 2px or less (or 0),
- ``color`` equal to the effective background colour (own or inherited),
- the ``hidden`` attribute or ``aria-hidden="true"``,
- HTML comments (``<!-- ... -->``), which never render.

Anything else — including text in a small but readable font, or text
inside a quoted block — counts as visible. Hidden text is returned
separately and never silently merged into the body.
"""

from __future__ import annotations

import re
from html.parser import HTMLParser

_NAMED_COLORS = {
    "white": "#ffffff",
    "black": "#000000",
    "red": "#ff0000",
    "green": "#008000",
    "blue": "#0000ff",
    "yellow": "#ffff00",
    "grey": "#808080",
    "gray": "#808080",
    "transparent": "transparent",
}

_STYLE_PROP_RE = re.compile(r"([a-z-]+)\s*:\s*([^;]+)")
_FONT_SIZE_RE = re.compile(r"([\d.]+)\s*(px|pt|em|rem|%)?")


def _parse_style(style: str) -> dict[str, str]:
    props: dict[str, str] = {}
    for match in _STYLE_PROP_RE.finditer(style or ""):
        props[match.group(1).strip().lower()] = match.group(2).strip().lower()
    return props


def _normalize_color(value: str) -> str:
    value = value.strip().lower()
    if value in _NAMED_COLORS:
        return _NAMED_COLORS[value]
    match = re.fullmatch(r"#([0-9a-f]{3})", value)
    if match:
        short = match.group(1)
        return "#" + "".join(ch * 2 for ch in short)
    return value


def _font_size_hidden(value: str | None) -> bool:
    if not value:
        return False
    match = _FONT_SIZE_RE.search(value)
    if not match:
        return False
    try:
        size = float(match.group(1))
    except ValueError:
        return False
    unit = match.group(2) or "px"
    if size == 0:
        return True
    if unit == "px" and size <= 2:
        return True
    if unit == "pt" and size <= 2:
        return True
    return False


class _HtmlTextSplitter(HTMLParser):
    """Collect visible and hidden text from one HTML part."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        # Stack of (hidden, background colour) for open elements.
        self._stack: list[tuple[bool, str | None]] = []
        self.visible_parts: list[str] = []
        self.hidden_parts: list[str] = []

    def _element_hidden(self, tag: str, attrs: list[tuple[str, str | None]]) -> tuple[bool, str | None]:
        attr = {k.lower(): (v or "") for k, v in attrs}
        props = _parse_style(attr.get("style", ""))
        parent_hidden, parent_bg = self._stack[-1] if self._stack else (False, None)
        bg = props.get("background-color") or props.get("background")
        own_bg = _normalize_color(bg) if bg else parent_bg
        hidden = parent_hidden
        if props.get("display") == "none":
            hidden = True
        if props.get("visibility") in ("hidden", "collapse"):
            hidden = True
        if _font_size_hidden(props.get("font-size")):
            hidden = True
        if "hidden" in attr or attr.get("aria-hidden") == "true":
            hidden = True
        color = props.get("color")
        if color:
            own_color = _normalize_color(color)
            effective_bg = own_bg
            if own_color != "transparent" and effective_bg and own_color == effective_bg:
                hidden = True
        return hidden, own_bg

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._stack.append(self._element_hidden(tag, attrs))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        return None

    def handle_endtag(self, tag: str) -> None:
        if self._stack:
            self._stack.pop()

    def handle_data(self, data: str) -> None:
        text = data.strip()
        if not text:
            return
        hidden = self._stack[-1][0] if self._stack else False
        if hidden:
            self.hidden_parts.append(text)
        else:
            self.visible_parts.append(text)

    def handle_comment(self, data: str) -> None:
        text = data.strip()
        if text:
            self.hidden_parts.append(text)


def extract_visible_and_hidden(html: str) -> tuple[str, str]:
    """Return (visible_text, hidden_text) from one HTML part.

    Both are space-joined plain text. Hidden text is whatever sat in
    invisible markup (see the module docstring); everything else is
    visible. An empty HTML part returns two empty strings.
    """
    splitter = _HtmlTextSplitter()
    splitter.feed(html)
    splitter.close()
    visible = " ".join(p for p in splitter.visible_parts if p)
    hidden = " ".join(p for p in splitter.hidden_parts if p)
    return visible, hidden
