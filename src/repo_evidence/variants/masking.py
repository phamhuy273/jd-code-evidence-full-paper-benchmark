"""Hide surface cues: names, comments and documentation that mention the technology.

Library names and calls stay, since the operation itself needs them. A cue word is replaced
the same way everywhere, so generated accessors such as getToken still match their field.
"""

import ast
import hashlib
import io
import re
import tokenize

from .edits import Edit, apply
from ..operations import OPERATIONS, java, python


CUES = {
    "jwt": {"jwt": "core", "jwts": "cores", "jjwt": "core", "pyjwt": "core", "jws": "core", "token": "item", "tokens": "items"},
    "http": {"http": "base", "rest": "main", "api": "part", "controller": "unit", "endpoint": "entry",
             "endpoints": "entries", "client": "helper"},
    "messaging": {"kafka": "core", "rabbit": "core", "rabbitmq": "core", "amqp": "core", "producer": "worker",
                  "consumer": "handler", "publisher": "worker", "listener": "handler", "publish": "process",
                  "consume": "handle", "queue": "store", "topic": "label"},
}
# The three switches: names with comments, documentation, and what is left of the technology itself.
NAMES, DOCUMENTS, TRACES = "N", "D", "T"
# Accessor and language words, whose change would break code or read oddly.
_ORDINARY = {"this", "self", "super", "main", "with", "test", "init", "name", "value", "class", "build", "string", "equals",
             "hash", "code", "object", "list", "repository", "find", "save", "delete", "exists", "count", "args", "kwargs"}
_NEUTRAL = ("alpha", "bravo", "delta", "echo", "foxtrot", "golf", "hotel", "india", "juliet", "kilo", "lima", "oscar",
            "papa", "quebec", "romeo", "sierra", "tango", "uniform", "victor", "whiskey", "yankee", "zulu")
_WORD = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+")
# Library names that the detectors rely on are evidence, not cues.
LIBRARY = ({name for _, types, finals, required in java._CALLS for name in types | finals | required}
            | {full.rpartition(".")[2] for full in java._KNOWN} | java._ROUTES | set(python._LIBRARIES))


def mentions(text, cues):
    return any(word.lower() in cues for word in _WORD.findall(text))


def _renamed(name, cues):
    def replace(match):
        word = match[0]
        new = cues.get(word.lower())
        if new is None:
            return word
        return new.upper() if word.isupper() and len(word) > 1 else new.capitalize() if word[0].isupper() else new
    return _WORD.sub(replace, name)


def _java_packages(raw):
    return {java._text(child) for node in java._PARSER.parse(raw).root_node.named_children
            if node.type == "package_declaration" for child in node.named_children if "identifier" in child.type}


def own_roots(files):
    """Java packages and top-level Python modules that belong to the repository."""
    packages = {name for language, raw in files.values() if language == "java" for name in _java_packages(raw)}
    modules = {part for path, (language, _) in files.items() if language == "python"
               for part in path.removesuffix(".py").split("/")}
    return packages, modules


def _java_tokens(raw, own=((), ())):
    """Yield (start, end, name or None for a comment, declared here, part of an external import)."""
    stack = [(java._PARSER.parse(raw).root_node, False)]
    while stack:
        node, imported = stack.pop()
        if node.type == "import_declaration":
            name = re.sub(r"^import\s+(?:static\s+)?|[\s;]", "", java._text(node))
            imported = not any(name.startswith(package + ".") for package in own[0])
        if node.type in ("line_comment", "block_comment"):
            yield node.start_byte, node.end_byte, None, False, False
        elif node.type in ("identifier", "type_identifier"):
            parent = node.parent
            declared = (parent.type.endswith(("_declaration", "_declarator", "formal_parameter", "spread_parameter",
                                              "enum_constant", "resource", "inferred_parameters", "catch_formal_parameter"))
                        and (parent.child_by_field_name("name") == node or parent.type == "inferred_parameters"))
            yield node.start_byte, node.end_byte, java._text(node), declared, imported
        stack.extend((child, imported) for child in node.children)


def _python_tokens(raw, own=((), ())):
    try:
        tree = ast.parse(raw)
    except (SyntaxError, ValueError):
        return  # Python 2 files stay as they are; the build report lists them.
    declared, imported, prose = set(), set(), set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            declared.add(node.name)
        elif isinstance(node, ast.arg):
            declared.add(node.arg)
        elif isinstance(node, (ast.Name, ast.Attribute)) and isinstance(node.ctx, ast.Store):
            declared.add(node.id if isinstance(node, ast.Name) else node.attr)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            module = getattr(node, "module", None) or ""
            for name in node.names:
                parts = [*module.split("."), *name.name.split(".")]
                if not getattr(node, "level", 0) and next(filter(None, parts)) not in own[1]:
                    imported.update(parts)
            declared.update(name.asname for name in node.names if name.asname)
        body = getattr(node, "body", None)
        if (isinstance(body, list) and body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str) and len(body) > 1):
            prose.add((body[0].lineno, body[0].col_offset))
    text = raw.decode("utf-8")
    lines = text.split("\n")
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line.encode()) + 1)

    def offset(position):
        row, column = position
        return starts[row - 1] + len(lines[row - 1][:column].encode())

    for token in tokenize.generate_tokens(io.StringIO(text, newline="").readline):
        if token.type not in (tokenize.COMMENT, tokenize.STRING, tokenize.NAME):
            continue
        start, end = offset(token.start), offset(token.end)
        columns = token.start[0], len(lines[token.start[0] - 1][:token.start[1]].encode())
        if token.type == tokenize.COMMENT or token.type == tokenize.STRING and columns in prose:
            yield start, end, None, False, False
        elif token.type == tokenize.NAME:
            yield start, end, token.string, token.string in declared, token.string in imported


TOKENS = {"java": _java_tokens, "python": _python_tokens}


def rename_map(files, cues, keep=()):
    """Choose new names for identifiers that the repository itself declares."""
    declared, imported, every = set(), set(), set()
    own = own_roots(files)
    for path, (language, raw) in files.items():
        for _, _, name, is_declared, is_imported in TOKENS[language](raw, own) if language in TOKENS else ():
            if name:
                every.add(name)
                (declared if is_declared else set()).add(name)
                (imported if is_imported else set()).add(name)
        if language == "python":
            declared.add(re.sub(r".*/|\.py$", "", path))
    owned = {stem[0].upper() + stem[1:] for stem in declared if stem}
    names = {}
    for name in sorted(every | declared):
        accessor = re.fullmatch(r"(?:get|set|is|with)([A-Z]\w*)", name)
        external = name in imported or name in LIBRARY or name in keep
        if external or not (name in declared or accessor and accessor[1] in owned) or not mentions(name, cues):
            continue
        new = _renamed(name, cues)
        while new in every or new in names.values():
            new += "Alt"
        names[name] = new
    return names


def mask(files, cues, names, switches=(NAMES, DOCUMENTS), dropped=None):
    """Return the masked files, the edits of each old path, and the new path of each old path.

    dropped lists (path, line number) of documentation to delete instead of the lines with cues.
    """
    masked, edits, paths = {}, {}, {}
    for path, (language, raw) in files.items():
        changes = []
        if language in TOKENS:
            for start, end, name, _, _ in TOKENS[language](raw):
                if name is None and NAMES in switches and mentions(raw[start:end].decode(), cues):
                    # Keep the line breaks and quotes, so that a docstring stays a string.
                    text = raw[start:end]
                    new = b"/* */" if text.startswith(b"/*") else b"//" if text.startswith(b"//") else (
                        b"#" if text.startswith(b"#") else b'"""Details."""')
                    changes.append(Edit(start, end, new))
                elif name in names and NAMES in switches:
                    changes.append(Edit(start, end, names[name].encode()))
        elif language == "document" and DOCUMENTS in switches:
            start = 0
            for number, line in enumerate(raw.splitlines(keepends=True), 1):
                if mentions(line.decode(), cues) if dropped is None else (path, number) in dropped:
                    changes.append(Edit(start, start + len(line)))
                start += len(line)
        folder, slash, file = path.rpartition("/")
        stem, dot, suffix = file.rpartition(".")
        moved = language in TOKENS and NAMES in switches and stem in names
        paths[path] = folder + slash + names[stem] + dot + suffix if moved else path
        edits[path] = sorted(changes)
        masked[paths[path]] = language, apply(raw, changes)
    return masked, edits, paths


def unrelated_mask(files, technology, edits, keep=()):
    """Pick unrelated words and documentation lines so that masking them makes about as many changes.

    Returns the arguments cues, names and dropped for mask().
    """
    every_cue = set().union(*CUES.values())
    renames = sum(len(changes) for path, changes in edits.items() if files[path][0] in TOKENS)
    lines = sum(len(changes) for path, changes in edits.items() if files[path][0] == "document")
    own, uses, declared, methods, called = own_roots(files), {}, set(), set(), set()
    for language, raw in files.values():
        for _, end, name, is_declared, _ in TOKENS[language](raw, own) if language in TOKENS else ():
            if raw[end:end + 1] == b"(":
                (methods if is_declared else called).add(name)
            for word in {word.lower() for word in _WORD.findall(name or "")}:
                uses[word] = uses.get(word, 0) + 1
                if is_declared:
                    declared.add(word)
    # A method that is called but not declared belongs to a library or is generated.
    foreign = {word.lower() for name in called - methods for word in _WORD.findall(name)}

    def order(value):
        return hashlib.sha256(repr(value).encode()).hexdigest()

    chosen, total = {}, 0
    for word in sorted(declared, key=order):
        if (len(word) > 3 and word not in every_cue | foreign | _ORDINARY and len(chosen) < len(_NEUTRAL)
                and total + uses[word] <= renames * 1.1):
            chosen[word] = _NEUTRAL[len(chosen)]
            total += uses[word]
    candidates = [(path, number) for path, (language, raw) in files.items() if language == "document"
                  for number, line in enumerate(raw.decode().splitlines(), 1)
                  if line.strip() and not mentions(line, every_cue)]
    return chosen, rename_map(files, chosen, keep), set(sorted(candidates, key=order)[:lines])
