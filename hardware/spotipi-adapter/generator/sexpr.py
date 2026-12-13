"""Minimal KiCad s-expression reader/writer."""
from __future__ import annotations

import re


class Q(str):
    """A quoted string atom."""


_TOK = re.compile(r'\s*(?:(\()|(\))|"((?:[^"\\]|\\.)*)"|([^\s()"]+))')


def parse(text: str):
    stack: list[list] = [[]]
    pos = 0
    while True:
        m = _TOK.match(text, pos)
        if not m or m.end() == pos:
            break
        pos = m.end()
        lp, rp, qs, atom = m.groups()
        if lp:
            stack.append([])
        elif rp:
            node = stack.pop()
            stack[-1].append(node)
        elif qs is not None:
            stack[-1].append(Q(qs.replace('\\"', '"').replace("\\\\", "\\")))
        else:
            stack[-1].append(atom)
    return stack[0][0] if len(stack[0]) == 1 else stack[0]


def dump(node, indent: int = 0) -> str:
    if isinstance(node, Q):
        return '"' + node.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if not isinstance(node, list):
        if isinstance(node, float):
            return f"{node:.4f}".rstrip("0").rstrip(".") if node != int(node) else str(int(node))
        return str(node)
    simple = all(not isinstance(c, list) for c in node)
    if simple or len(node) <= 3 and all(not isinstance(c, list) or len(c) < 4 for c in node):
        return "(" + " ".join(dump(c) for c in node) + ")"
    pad = "  " * (indent + 1)
    head = [c for c in node if not isinstance(c, list)]
    body = [c for c in node if isinstance(c, list)]
    return ("(" + " ".join(dump(c) for c in head) + "\n"
            + "\n".join(pad + dump(c, indent + 1) for c in body) + ")")


def find(node, key: str):
    return [c for c in node if isinstance(c, list) and c and c[0] == key]


def first(node, key: str):
    r = find(node, key)
    return r[0] if r else None
