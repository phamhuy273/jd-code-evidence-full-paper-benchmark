"""Delete unrelated code, to show how often tools change their answer after any edit."""

import ast
from collections import Counter
import re

from .edits import whole_lines
from .masking import CUES, mentions
from ..operations import OPERATIONS, java, locate, python


def _java_methods(raw):
    stack = [java._PARSER.parse(raw).root_node]
    while stack:
        node = stack.pop()
        stack.extend(node.named_children)
        if node.type == "method_declaration" and node.parent.type == "class_body" and not java._annotations(node):
            yield java._text(node.child_by_field_name("name")), node.start_byte, node.end_byte


def _python_functions(raw):
    try:
        tree = ast.parse(raw)
    except (SyntaxError, ValueError):
        return
    lines = [0, *(match.end() for match in re.finditer(rb"\r\n|\r|\n", raw))]
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(node, (ast.Module, ast.ClassDef)) and len(body) > 1:
            for item in body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and not item.decorator_list:
                    yield (item.name, lines[item.lineno - 1] + item.col_offset,
                           lines[item.end_lineno - 1] + item.end_col_offset)


_UNITS = {"java": _java_methods, "python": _python_functions}


def control_edits(files, technology, size):
    """Return path -> edits that delete unused methods adding up to about size lines, and that number of lines.

    A method qualifies when its name occurs once in the repository, it says nothing about the
    technology and it performs none of the studied operations.
    """
    counts = Counter(name for _, raw in files.values() for name in re.findall(rb"[A-Za-z_]\w*", raw))
    busy = [place for operation in OPERATIONS for place in locate(files, operation)]
    options = []
    for path, (language, raw) in files.items():
        for name, start, end in _UNITS[language](raw) if language in _UNITS else ():
            first, last = raw.count(b"\n", 0, start) + 1, raw.count(b"\n", 0, end) + 1
            if (counts[name.encode()] == 1 and name != "main" and not name.startswith("__")
                    and not mentions(raw[start:end].decode(), CUES[technology])
                    and not any(p == path and a <= last and first <= b for p, a, b in busy)):
                options.append((last - first + 1, path, whole_lines(raw, start, end)))
    chosen, total = {}, 0
    while True:
        # Take the method that brings the total closest to the size, as long as it gets closer.
        free = [(abs(total + lines - size), path, edit, lines) for lines, path, edit in options
                if all(edit.end <= other.start or edit.start >= other.end for other in chosen.get(path, ()))]
        if not free or total and min(free)[0] >= abs(total - size):
            return chosen, total
        _, path, edit, lines = min(free)
        chosen.setdefault(path, []).append(edit)
        total += lines
