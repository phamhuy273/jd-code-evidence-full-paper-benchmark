"""Take an operation out of the code while its names, imports and dependencies stay.

Each edit leaves plausible code: a route loses its annotation, a send statement disappears,
a signed token becomes a random one, verification becomes plain decoding. Where no such
edit is safe, the place is reported and a person has to write the change.
"""

import ast
from difflib import SequenceMatcher
import re

from .edits import Edit, apply, whole_lines
from ..operations import OPERATIONS, java, locate, python


class Unresolved(ValueError):
    """Some occurrences need an edit written by a person."""

    def __init__(self, places):
        self.places = places
        super().__init__("Write a manual edit for: " + ", ".join(f"{p}:{a}-{b}" for p, a, b in places))


def _java_edits(raw, operation):
    source = java._File(java._PARSER.parse(raw).root_node)
    text, edits = java._text, []
    markers = {"http_server": java._ROUTES, "message_consume": java._LISTENERS, "http_client": {"FeignClient"}}
    served = {start for node in source.nodes for start, _, name in java._declared_operations(source, node)
              if name == operation}
    for node in source.nodes:
        if node.type in ("annotation", "marker_annotation"):
            name = text(node.child_by_field_name("name"))
            siblings = [child.start_byte for child in node.parent.named_children]
            if name in markers.get(operation, ()) and name in source.imports and served.intersection(siblings):
                edits.append(whole_lines(raw, node.start_byte, node.end_byte))
        if node.type != "method_invocation":
            continue
        kind, names, _ = source.receiver(node)
        if not any(op == operation and kind in types and names[0] in finals for op, types, finals, _ in java._CALLS):
            continue
        if operation == "message_publish":
            chain = node
            while chain.parent.type in ("method_invocation", "field_access"):
                if chain.parent.child_by_field_name("object") != chain:
                    break
                chain = chain.parent
            statement = chain.parent
            # An emptied body would give the edit away.
            if (statement.type == "expression_statement" and statement.parent.type in ("block", "constructor_body")
                    and sum(child.type not in ("line_comment", "block_comment")
                            for child in statement.parent.named_children) > 1):
                edits.append(whole_lines(raw, statement.start_byte, statement.end_byte))
        elif operation == "jwt_sign" and names[0] in ("compact", "sign") and kind in ("Jwts", "JwtBuilder", "JWT", "JWTCreator"):
            edits.append(Edit(node.start_byte, node.end_byte, b"java.util.UUID.randomUUID().toString()"))
        elif operation == "jwt_verify" and kind in ("JWT", "JWTVerifier"):
            arguments = node.child_by_field_name("arguments")
            # The same library returns the same type without checking the signature.
            edits.append(Edit(node.start_byte, arguments.start_byte, b"com.auth0.jwt.JWT.decode"))
    return edits


def _python_edits(raw, operation):
    tree = ast.parse(raw)
    source = python._File(tree)
    lines = [0, *(match.end() for match in re.finditer(rb"\r\n|\r|\n", raw))]
    mark = 3 if raw.startswith(b"\xef\xbb\xbf") else 0

    def span(node):
        return (lines[node.lineno - 1] + node.col_offset + (mark if node.lineno == 1 else 0),
                lines[node.end_lineno - 1] + node.end_col_offset + (mark if node.end_lineno == 1 else 0))

    edits, needs_secrets = [], False
    for node in source.nodes:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator, found in python._decorated(source, node):
                if found == operation:
                    start, end = span(decorator)
                    edits.append(whole_lines(raw, raw.rindex(b"@", 0, start), end))
        if not isinstance(node, ast.Call):
            continue
        called = source.resolve(node.func)
        found = next((name for name, pattern in python._CALLS if pattern.fullmatch(called)), None)
        found = python._jwt_operation(source, node, found) if found else python._bare_channel(source, node)
        if found != operation:
            continue
        start, end = span(node)
        if operation == "message_publish":
            statement = source.parents[node]
            if isinstance(statement, ast.Await):
                statement = source.parents[statement]
            block = next((body for _, body in ast.iter_fields(source.parents[statement])
                          if isinstance(body, list) and statement in body), [])
            documented = bool(block) and isinstance(block[0], ast.Expr) and isinstance(block[0].value, ast.Constant)
            if isinstance(statement, ast.Expr) and len(block) - documented > 1:
                edits.append(whole_lines(raw, *span(statement)))
        elif operation == "jwt_sign":
            edits.append(Edit(start, end, b"secrets.token_urlsafe(32)"))
            needs_secrets = True
        elif operation == "jwt_verify" and node.args and isinstance(node.func, ast.Attribute):
            token = raw[slice(*span(node.args[0]))]
            function = raw[slice(*span(node.func))]
            if re.fullmatch(r"jwt\.decode", called):
                edits.append(Edit(start, end, function + b"(" + token + b', options={"verify_signature": False})'))
            elif called == "jose.jwt.decode":
                edits.append(Edit(start, end, function[:-len(b"decode")] + b"get_unverified_claims(" + token + b")"))
    if needs_secrets and not any(isinstance(node, ast.Import) and any(name.name == "secrets" for name in node.names)
                                 for node in tree.body):
        first = next(node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))
                     and getattr(node, "module", None) != "__future__")
        newline = b"\r\n" if b"\r\n" in raw else b"\n"
        edits.append(Edit(span(first)[0], span(first)[0], b"import secrets" + newline))
    return edits


# A builder that was signed in a separate statement would be left hanging.
_DANGLING = {"jwt_sign": re.compile(rb"\.signWith\s*\(|\bJWT\s*\.\s*create\s*\(")}
_EDITORS = {"java": _java_edits, "python": _python_edits}


def _manual(files, changes):
    for change in changes:
        path, old, new = change["path"], change["old"].encode(), change["new"].encode()
        language, raw = files[path]
        if raw.count(old) != 1:
            raise ValueError(f"The old text must occur exactly once in {path}.")
        files[path] = language, raw.replace(old, new)


def remove(files, operation, manual=()):
    """Return a copy of the files without the operation, or raise Unresolved."""
    if operation not in OPERATIONS:
        raise ValueError(f"Unknown operation: {operation}")
    edited = dict(files)
    _manual(edited, manual)
    for path in {path for path, *_ in locate(edited, operation)}:
        language, raw = edited[path]
        # One long chain can match twice, as an outer and an inner call.
        kept = []
        for edit in sorted(set(_EDITORS[language](raw, operation)), key=lambda edit: (edit.start, -edit.end)):
            if not kept or edit.start >= kept[-1].end:
                kept.append(edit)
        edited[path] = language, apply(raw, kept)
    if left := locate(edited, operation):
        raise Unresolved(left)
    if pattern := _DANGLING.get(operation):
        left = [(path, line, line) for path, (language, raw) in edited.items() if language == "java"
                for line, text in enumerate(raw.split(b"\n"), 1) if pattern.search(text)]
        if left:
            raise Unresolved(left)
    return edited


def follow(before, after, first, last):
    """Return the lines of the edited file that stand where lines first..last stood."""
    old, new = before.split(b"\n"), after.split(b"\n")
    kept = []
    for kind, a, b, c, d in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
        low, high = max(a, first - 1), min(b, last)
        if low < high:
            kept += [c + low - a, c + high - a] if kind == "equal" else [c, d]
    start = min(min(kept), len(new) - 1)
    return start + 1, max(start + 1, max(kept))


def changed_lines(before, after):
    """Map each edited path to the set of original line numbers that no longer exist as they were."""
    changed = {}
    for path, (_, raw) in before.items():
        if after[path][1] != raw:
            old, new = raw.split(b"\n"), after[path][1].split(b"\n")
            for kind, a, b, _, _ in SequenceMatcher(None, old, new, autojunk=False).get_opcodes():
                if kind != "equal":
                    changed.setdefault(path, set()).update(range(a + 1, b + 1))
    return changed
