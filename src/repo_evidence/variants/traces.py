"""Remove what is left of a technology once its operation is gone: the opposite operation, dependencies, settings.

Only for versions without the operation, since working code needs its library. What cannot be
removed safely is counted by count_cues and may need manual edits. The result need not compile.
"""

import ast
import re

from .edits import Edit, apply, whole_lines
from .masking import CUES, DOCUMENTS, LIBRARY, NAMES, TOKENS, TRACES, mentions, own_roots
from .removal import remove
from ..operations import OPERATIONS, java, locate, python


# Package names that the cue words do not cover. They are only looked for in configuration files.
_PACKAGES = {
    "jwt": re.compile(r"jjwt|jsonwebtoken|pyjwt|python-jose|authlib|nimbus-jose", re.I),
    "http": re.compile(r"fastapi|flask|djangorestframework|requests|httpx|aiohttp|urllib3|okhttp|openfeign|"
                       r"starter-web|webflux|axios|express", re.I),
    "messaging": re.compile(r"aiokafka|pika|spring-cloud-stream", re.I),
}
_BLOCK = re.compile(rb"[ \t]*<dependency>.*?</dependency>[ \t]*\r?\n?", re.DOTALL)


def names_technology(line, technology):
    return mentions(line, CUES[technology]) or bool(_PACKAGES[technology].search(line))


def _config_edits(path, raw, technology):
    if path.endswith(".xml"):
        return [Edit(*block.span()) for block in _BLOCK.finditer(raw) if names_technology(block[0].decode(), technology)]
    edits, start, deeper = [], 0, None
    for line in raw.splitlines(keepends=True):
        text = line.decode()
        indent = len(text) - len(text.lstrip())
        if deeper is not None and text.strip() and indent <= deeper:
            deeper = None
        if names_technology(text, technology) and deeper is None and path.endswith((".yml", ".yaml")):
            deeper = indent  # The children of a removed YAML key go with it.
        if text.strip() and (deeper is not None or names_technology(text, technology)):
            edits.append(Edit(start, start + len(line)))
        start += len(line)
    return edits


def _unused_imports(language, raw, technology):
    if language == "java":
        nodes = java._PARSER.parse(raw).root_node.named_children
        body = b"\n".join(node.text for node in nodes if node.type != "import_declaration")
        for node in nodes:
            if node.type == "import_declaration":
                name = re.sub(r"^import\s+(?:static\s+)?|[\s;]", "", java._text(node))
                simple = name.rpartition(".")[2]
                types = {full.rpartition(".")[2] for full, kind in java._KNOWN.items()
                         if kind == technology and (full == name or simple == "*" and full.startswith(name[:-1]))}
                if types and not any(re.search(rb"\b" + word.encode() + rb"\b", body) for word in types):
                    yield whole_lines(raw, node.start_byte, node.end_byte)
    elif language == "python":
        try:
            tree = ast.parse(raw)
        except (SyntaxError, ValueError):
            return
        lines = [0, *(match.end() for match in re.finditer(rb"\r\n|\r|\n", raw))]
        used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        for node in tree.body:
            if isinstance(node, (ast.Import, ast.ImportFrom)) and not getattr(node, "level", 0):
                roots = {(getattr(node, "module", None) or name.name).partition(".")[0] for name in node.names}
                bound = {(name.asname or name.name).partition(".")[0] for name in node.names}
                if all(python._LIBRARIES.get(root) == technology for root in roots) and not bound & used:
                    yield whole_lines(raw, lines[node.lineno - 1] + node.col_offset,
                                      lines[node.end_lineno - 1] + node.end_col_offset)


def remove_traces(files, operation, manual=()):
    """Return the files without the opposite operation, unused library imports, dependencies and settings."""
    technology, _, opposite = OPERATIONS[operation]
    if locate(files, operation):
        raise ValueError("Traces can only be removed after the operation itself.")
    cleaned = remove(files, opposite, manual)
    for path, (language, raw) in cleaned.items():
        edits = (_config_edits(path, raw, technology) if language == "config"
                 else list(_unused_imports(language, raw, technology)))
        if edits:
            cleaned[path] = language, apply(raw, edits)
    return cleaned


def count_cues(files, technology):
    """Count what still hints at the technology, by switch.

    N: names, comments and paths. D: documentation lines. T: library names in code and configuration lines.
    "other" is code in languages that are not masked; "text" is string literals, which are never changed.
    """
    cues, own = CUES[technology], own_roots(files)
    found = {NAMES: 0, DOCUMENTS: 0, TRACES: 0, "other": 0, "text": 0}
    for path, (language, raw) in files.items():
        if language in TOKENS:
            found[NAMES] += mentions(path, cues)
            for start, end, name, _, imported in TOKENS[language](raw, own):
                if mentions(raw[start:end].decode(), cues):
                    found[TRACES if name and (imported or name in LIBRARY) else NAMES] += 1
            found["text"] += sum(mentions(text, cues) for text in _strings(language, raw))
        else:
            kind = {"document": DOCUMENTS, "config": TRACES}.get(language, "other")
            found[kind] += sum(names_technology(line, technology) if kind == TRACES else mentions(line, cues)
                               for line in raw.decode().splitlines())
    return found


def library_places(files, technology):
    """List path:line of every use of the library in code, for the manual edits that finish switch T."""
    own, found = own_roots(files), set()
    for path, (language, raw) in files.items():
        for start, end, name, _, imported in TOKENS[language](raw, own) if language in TOKENS else ():
            if name and (imported or name in LIBRARY) and mentions(name, CUES[technology]):
                found.add((path, raw.count(b"\n", 0, start) + 1))
    return [f"{path}:{line}" for path, line in sorted(found)]


def _strings(language, raw):
    if language == "java":
        stack = [java._PARSER.parse(raw).root_node]
        while stack:
            node = stack.pop()
            if node.type == "string_literal":
                yield java._text(node)
            else:
                stack.extend(node.named_children)
        return
    try:
        tree = ast.parse(raw)
    except (SyntaxError, ValueError):
        return
    prose = {id(node.body[0].value) for node in ast.walk(tree) if isinstance(getattr(node, "body", None), list)
             and node.body and isinstance(node.body[0], ast.Expr)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in prose:
            yield node.value
