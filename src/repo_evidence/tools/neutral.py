"""Rename everything that a repository names itself, without knowing which operations are studied.

What stays is what the language and the libraries define. Line numbers do not change.
"""

import ast

from ..operations import java
from ..variants.edits import Edit, apply
from ..variants.masking import TOKENS, own_roots


def _java_external(raw, imported):
    """Start bytes of names that are called on a library object, and so belong to the library."""
    nodes, stack, types = [], [java._PARSER.parse(raw).root_node], {}
    while stack:
        node = stack.pop()
        nodes.append(node)
        stack.extend(node.named_children)
        kind = node.child_by_field_name("type")
        if kind is not None:
            kind = java._text(kind).partition("<")[0]
            for named in (node, *(child for child in node.named_children if child.type == "variable_declarator")):
                name = named.child_by_field_name("name")
                if name is not None:
                    types.setdefault(java._text(name), set()).add(kind)

    def is_library(node):
        while node is not None and node.type in ("method_invocation", "field_access", "parenthesized_expression"):
            node = node.child_by_field_name("object") or (
                node.named_children[0] if node.type == "parenthesized_expression" else None)
        if node is None or node.type == "this":
            return False
        if node.type == "object_creation_expression":
            return java._text(node.child_by_field_name("type")).partition("<")[0] in imported
        name = java._text(node)
        return name in imported or bool(types.get(name)) and types[name] <= imported

    kept = set()
    for node in nodes:
        owner = node.child_by_field_name("object") if node.type in ("method_invocation", "field_access") else None
        if owner is not None:
            # this.client.send(...) is decided by the field's type.
            if owner.type == "field_access" and java._text(owner.child_by_field_name("object")) == "this":
                owner = owner.child_by_field_name("field")
            if is_library(owner):
                kept.add(node.child_by_field_name("name" if node.type == "method_invocation" else "field").start_byte)
    return kept


def _python_external(raw, imported):
    tree = ast.parse(raw)
    lines = [0]
    for line in raw.split(b"\n"):
        lines.append(lines[-1] + len(line) + 1)
    library = set(imported)

    def root(node):
        while isinstance(node, (ast.Attribute, ast.Call, ast.Await, ast.Subscript)):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "self":
                return "self." + node.attr
            node = getattr(node, "func", None) or node.value
        return node.id if isinstance(node, ast.Name) else None

    for _ in range(3):  # Follow client = Library(); channel = client.channel().
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign) and isinstance(node.value, (ast.Call, ast.Await)) and root(node.value) in library:
                library.update(filter(None, map(root, node.targets)))
            elif isinstance(node, (ast.With, ast.AsyncWith)):
                library.update(root(item.optional_vars) for item in node.items
                               if item.optional_vars is not None and root(item.context_expr) in library)
    kept = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and root(node.value) in library:
            kept.add(lines[node.end_lineno - 1] + node.end_col_offset - len(node.attr.encode()))
        elif isinstance(node, ast.Call) and root(node.func) in library:
            kept.update(lines[word.lineno - 1] + word.col_offset for word in node.keywords if word.arg)
    return kept


_EXTERNAL = {"java": _java_external, "python": _python_external}


def neutralize(files, path):
    """Return the file's text with its own names replaced and comments emptied, or None if it cannot be masked."""
    language, raw = files[path]
    if language not in TOKENS:
        return None
    own = own_roots(files)
    declared = {name for kind, text in files.values() if kind == language
                for _, _, name, is_declared, _ in TOKENS[language](text, own) if is_declared}
    tokens = sorted(TOKENS[language](raw, own), key=lambda token: token[0])
    if not tokens:
        return None  # The file could not be parsed.
    imported = {name for _, _, name, _, is_imported in tokens if name and is_imported}
    external = _EXTERNAL[language](raw, imported)
    names, edits = {}, []
    for start, end, name, _, _ in tokens:
        if name is None:
            text = raw[start:end]
            breaks = b"\n" * text.count(b"\n")
            new = b"/*" + breaks + b"*/" if text.startswith(b"/*") else b"//" if text.startswith(b"//") else (
                b"#" if text.startswith(b"#") else b'"""' + breaks + b'"""')
            edits.append(Edit(start, end, new))
        elif name in declared and name not in imported and start not in external and name not in ("self", "cls"):
            edits.append(Edit(start, end, names.setdefault(name, f"name{len(names) + 1}").encode()))
    return apply(raw, edits).decode()
