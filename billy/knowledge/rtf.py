"""A guide saved as rich text (what TextEdit makes of a pasted page), back as plain text."""
from __future__ import annotations

import re

_TOKEN = re.compile(r"\\'(?P<byte>[0-9a-fA-F]{2})|\\u(?P<code>-?\d+) ?|\\(?P<word>[a-z]+)-?\d* ?|\\(?P<sign>[^a-z])|(?P<open>\{)|"
                    r"(?P<close>\})|(?P<end>[\r\n]+)|(?P<text>[^\\{}\r\n]+)", re.S)
_LINES = {"par", "line", "sect", "page"}
_ASIDE = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "expandedcolortbl"}         # what isn't part of the text


def is_rtf(text: str) -> bool:
    return text.lstrip().startswith("{\\rtf")


def plain(text: str) -> str:
    out: list[str] = []
    aside, depth, skip = None, 0, 0                          # how deep the group is that isn't part of the text
    for m in _TOKEN.finditer(text):
        kind = m.lastgroup
        if kind == "open":
            depth += 1
        elif kind == "close":
            depth -= 1
            aside = None if aside is not None and depth < aside else aside
        elif kind == "word" and m["word"] in _ASIDE or kind == "sign" and m["sign"] == "*":
            aside = depth if aside is None else aside
        elif aside is not None or kind == "end":
            continue
        elif kind == "code":
            out.append(chr(int(m["code"]) % 0x10000))
            skip = 1                                         # what comes next stands in for it where it can't be shown
        elif kind == "byte":
            out.append("" if skip else bytes([int(m["byte"], 16)]).decode("cp1252", "replace"))
            skip = 0
        elif kind == "word":
            out.append("\n" if m["word"] in _LINES else "\t" if m["word"] == "tab" else "")
        elif kind == "sign":
            out.append({"\n": "\n", "\r": "\n", "~": " "}.get(m["sign"], m["sign"]))
        else:
            out.append(m["text"][skip:])
            skip = 0
    return "".join(out)
