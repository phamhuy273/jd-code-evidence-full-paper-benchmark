"""Locate the six contrasting operations in a whole Python file, with exact byte spans.

Names are followed from imports through assignments, annotations and context managers, so
a call counts only when it reaches a supported library. Unparsable files yield nothing.
"""

import ast
import re


_SESSION = r"(?:requests\.(?:sessions\.)?[Ss]ession|httpx\.(?:Async)?Client|aiohttp\.ClientSession)\(\)"
_VERBS = r"(?:get|post|put|delete|patch|head|options|request)"
_CONFLUENT = r"confluent_kafka\.(?:\w+\.)*"

# Dotted call paths after resolution; "()" marks the result of a call.
_CALLS = tuple((operation, re.compile(pattern)) for operation, pattern in (
    ("jwt_sign", r"(?:jwt|jose\.jwt|authlib\.jose\.jwt|jwt\.PyJWT\(\))\.encode"),
    ("jwt_sign", r"flask_jwt_extended\.create_(?:access|refresh)_token"),
    ("jwt_verify", r"(?:jwt|jose\.jwt|authlib\.jose\.jwt|jwt\.PyJWT\(\))\.decode(?:_complete)?"),
    ("jwt_verify", r"flask_jwt_extended\.(?:verify_jwt_in_request|decode_token)"),
    ("jwt_decode", r"(?:jwt|jose\.jwt|jose\.jws)\.get_unverified_\w+"),
    ("http_client", rf"(?:requests|httpx)\.{_VERBS}|httpx\.stream|aiohttp\.request"),
    ("http_client", rf"{_SESSION}\.(?:{_VERBS}|send|stream|ws_connect)"),
    ("http_client", r"urllib\.request\.urlopen|urllib3\.PoolManager\(\)\.(?:request|urlopen)"),
    ("message_publish", r"kafka\.(?:\w+\.)*KafkaProducer\(\)\.send"),
    ("message_publish", rf"{_CONFLUENT}(?:Serializing|Avro)?Producer\(\)\.produce"),
    ("message_publish", r"aiokafka\.(?:\w+\.)*AIOKafkaProducer\(\)\.send(?:_and_wait|_batch)?"),
    ("message_publish", r"pika\..*\.basic_publish|aio_pika\..*\.publish"),
    ("message_consume", r"kafka\.(?:\w+\.)*KafkaConsumer\(\)\.poll"),
    ("message_consume", rf"{_CONFLUENT}(?:Deserializing|Avro)?Consumer\(\)\.(?:poll|consume)"),
    ("message_consume", r"aiokafka\.(?:\w+\.)*AIOKafkaConsumer\(\)\.(?:getone|getmany)"),
    ("message_consume", r"pika\..*\.(?:basic_consume|basic_get|consume)|aio_pika\..*\.(?:consume|iterator|get)"),
))
_ITERATED = re.compile(r"(?:kafka\.(?:\w+\.)*KafkaConsumer|aiokafka\.(?:\w+\.)*AIOKafkaConsumer)\(\)")
_ROUTES = re.compile(r"(?:fastapi\.(?:\w+\.)*(?:FastAPI|APIRouter)|flask\.(?:\w+\.)*(?:Flask|Blueprint))\(\)"
                     r"\.(?:route|api_route|get|post|put|delete|patch|head|options)")
_REST_CLASSES = re.compile(r"rest_framework\.(?:views\.APIView|generics\.\w+|viewsets\.\w+)|flask_restful\.Resource|"
                           r"flask\.views\.MethodView|flask_restx\.Resource")
# These classes serve requests without the application writing a handler method.
_READY_CLASSES = re.compile(r"rest_framework\.(?:generics\.(?!GenericAPIView)\w+|viewsets\.(?:ReadOnly)?ModelViewSet)")
_HANDLERS = {"get", "post", "put", "delete", "patch", "list", "create", "retrieve", "update", "partial_update", "destroy"}
_PAGES = {"render_template", "render_template_string", "render", "redirect", "TemplateResponse", "HTMLResponse",
          "RedirectResponse", "send_from_directory"}
_LIBRARIES = {
    "jwt": "jwt", "jose": "jwt", "authlib": "jwt", "flask_jwt_extended": "jwt",
    "fastapi": "http", "flask": "http", "rest_framework": "http", "flask_restful": "http", "flask_restx": "http",
    "requests": "http", "httpx": "http", "aiohttp": "http", "urllib": "http", "urllib3": "http",
    "kafka": "messaging", "confluent_kafka": "messaging", "aiokafka": "messaging", "pika": "messaging",
    "aio_pika": "messaging",
}
_TEST_SOURCE = re.compile(r"(?:^|/)tests?/|(?:^|/)(?:test_[^/]*|[^/]*_test|conftest)\.py$")
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_SIMPLE = (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.Expr, ast.Return, ast.Raise, ast.Assert, ast.Delete)


class _File:
    def __init__(self, tree):
        self.nodes = list(ast.walk(tree))
        self.parents = {child: node for node in self.nodes for child in ast.iter_child_nodes(node)}
        self.names = {}
        self.fields = {}
        self.paths = {}
        for node in self.nodes:
            self._bind(node)

    def scope(self, node):
        node = self.parents.get(node)
        while node is not None and not isinstance(node, (*_FUNCTIONS, ast.ClassDef, ast.Module)):
            node = self.parents.get(node)
        return node

    def owner(self, node):
        while node is not None and not isinstance(node, ast.ClassDef):
            node = self.parents.get(node)
        return node

    def _add(self, target, value, at):
        if isinstance(target, ast.Name):
            self.names.setdefault(self.scope(at), {}).setdefault(target.id, []).append(value)
            if isinstance(self.scope(at), ast.ClassDef):
                self.fields.setdefault((self.scope(at), target.id), []).append(value)
        elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id in ("self", "cls"):
            self.fields.setdefault((self.owner(at), target.attr), []).append(value)

    def _bind(self, node):
        if isinstance(node, ast.Import):
            for name in node.names:
                bound = name.name if name.asname else name.name.partition(".")[0]
                self._add(ast.Name(name.asname or bound), bound, node)
        elif isinstance(node, ast.ImportFrom):
            for name in node.names:
                full = "." * node.level + f"{node.module or ''}.{name.name}"
                self._add(ast.Name(name.asname or name.name), full, node)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                self._add(target, node.value, node)
        elif isinstance(node, ast.AnnAssign):
            self._add(node.target, ("instance", node.annotation), node)
            if node.value is not None:
                self._add(node.target, node.value, node)
        elif isinstance(node, ast.NamedExpr):
            self._add(node.target, node.value, node)
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            for item in node.items:
                if item.optional_vars is not None:
                    self._add(item.optional_vars, item.context_expr, node)
        elif isinstance(node, _FUNCTIONS):
            arguments = node.args
            for argument in (*arguments.posonlyargs, *arguments.args, *arguments.kwonlyargs):
                # An unannotated parameter still hides an outer variable of the same name.
                self.names.setdefault(node, {}).setdefault(argument.arg, []).append(("instance", argument.annotation))

    def values(self, node):
        """Return what a name or a self attribute was bound to in its nearest scope."""
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Name) and node.value.id in ("self", "cls"):
                return self.fields.get((self.owner(node), node.attr), ())
            return ()
        scope = self.scope(node)
        first = scope
        while scope is not None:
            if node.id in self.names.get(scope, {}) and (scope is first or not isinstance(scope, ast.ClassDef)):
                return self.names[scope][node.id]
            scope = self.scope(scope)
        return ()

    def resolve(self, node):
        """Return the dotted library path an expression reaches, or an empty string."""
        if node not in self.paths:
            # The placeholder ends self-references such as client = client.bind().
            self.paths[node] = ""
            self.paths[node] = self._path(node)
        return self.paths[node]

    def _path(self, node):
        if isinstance(node, ast.Await):
            return self.resolve(node.value)
        if isinstance(node, ast.Call):
            path = self.resolve(node.func)
            return path and path + "()"
        if isinstance(node, (ast.Name, ast.Attribute)):
            for value in reversed(self.values(node)):
                if isinstance(value, str):
                    path = value
                elif isinstance(value, tuple):
                    path = self.instance(value[1])
                else:
                    path = self.resolve(value)
                if path:
                    return path
        if isinstance(node, ast.Attribute):
            path = self.resolve(node.value)
            return path and f"{path}.{node.attr}"
        return ""

    def instance(self, annotation):
        if annotation is None:
            return ""
        for part in ast.walk(annotation):
            if isinstance(part, (ast.Name, ast.Attribute)):
                path = self.resolve(part)
                if path.partition(".")[0] in _LIBRARIES:
                    return path + "()"
        return ""


def _literal(source, node):
    if isinstance(node, ast.Name):
        node = next((value for value in reversed(source.values(node)) if isinstance(value, ast.AST)), None)
    try:
        return ast.literal_eval(node)
    except (TypeError, ValueError):
        return None


def _jwt_operation(source, call, operation):
    options = {keyword.arg: keyword.value for keyword in call.keywords if keyword.arg}
    if operation == "jwt_sign":
        algorithm = options.get("algorithm", call.args[2] if len(call.args) > 2 else None)
        unsigned = isinstance(algorithm, ast.Constant) and algorithm.value in (None, "none")
        return None if unsigned else operation
    if operation == "jwt_verify":
        settings = _literal(source, options.get("options"))
        if (isinstance(settings, dict) and settings.get("verify_signature") is False
                or "verify" in options and _literal(source, options["verify"]) is False):
            return "jwt_decode"
    return operation


def _statement(source, node):
    """Use the whole simple statement, but only the call when it heads a longer block."""
    parent = node
    while parent is not None and not isinstance(parent, ast.stmt):
        parent = source.parents.get(parent)
    return parent if isinstance(parent, _SIMPLE) else node


def _only_pages(function):
    """A route whose every result is a rendered page or redirect is not a data endpoint."""
    returns, stack = [], list(function.body)
    while stack:
        node = stack.pop()
        if isinstance(node, (*_FUNCTIONS, ast.ClassDef)):
            continue
        if isinstance(node, ast.Return) and node.value is not None:
            returns.append(node.value)
        stack.extend(ast.iter_child_nodes(node))

    def page(value):
        name = value.func if isinstance(value, ast.Call) else None
        return (name.attr if isinstance(name, ast.Attribute) else name.id if isinstance(name, ast.Name) else "") in _PAGES
    return bool(returns) and all(page(value) for value in returns)


def _decorated(source, function):
    for decorator in function.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        path = source.resolve(target)
        if path == "flask_jwt_extended.jwt_required":
            yield decorator, "jwt_verify"
        elif path == "rest_framework.decorators.api_view":
            yield decorator, "http_server"
        elif not _only_pages(function):
            # An app or blueprint is often created in another file; .route("/...") is unambiguous.
            shared = (isinstance(decorator, ast.Call) and isinstance(target, ast.Attribute) and target.attr == "route"
                      and decorator.args and isinstance(decorator.args[0], ast.Constant)
                      and str(decorator.args[0].value).startswith("/"))
            if _ROUTES.fullmatch(path) or shared:
                yield decorator, "http_server"


def _bare_channel(source, call):
    """Callbacks receive the pika channel as an unannotated parameter."""
    name = call.func.attr if isinstance(call.func, ast.Attribute) else ""
    operation = {"basic_publish": "message_publish", "basic_consume": "message_consume"}.get(name)
    if operation and any(isinstance(node, (ast.Import, ast.ImportFrom)) and "pika" in ast.unparse(node)
                         for node in source.nodes):
        return operation
    return None


def python_operations(path, raw):
    """Return (start byte, end byte, tags) with op:<operation> and tech:<technology> tags."""
    if _TEST_SOURCE.search(path):
        return []
    try:
        tree = ast.parse(raw)
    except (SyntaxError, ValueError):
        return []
    source = _File(tree)
    lines = [0, *(match.end() for match in re.finditer(rb"\r\n|\r|\n", raw))]
    mark = 3 if raw.startswith(b"\xef\xbb\xbf") else 0

    def start(node):
        return lines[node.lineno - 1] + node.col_offset + (mark if node.lineno == 1 else 0)

    def end(node):
        return lines[node.end_lineno - 1] + node.end_col_offset + (mark if node.end_lineno == 1 else 0)

    def definition_end(node):
        """Stop after the name, as decorators and the name are enough to identify a handler."""
        name = re.compile(rb"(?:def|class)\s+" + re.escape(node.name.encode()) + rb"\b").search(raw, start(node))
        return name.end() if name else end(node)

    found, spans = [], {}
    for node in source.nodes:
        if isinstance(node, ast.Call):
            called = source.resolve(node.func)
            operation = next((name for name, pattern in _CALLS if pattern.fullmatch(called)), None)
            operation = _jwt_operation(source, node, operation) if operation else _bare_channel(source, node)
            if operation:
                statement = _statement(source, node)
                found.append((start(statement), end(statement), operation))
        elif isinstance(node, (ast.For, ast.AsyncFor)) and _ITERATED.fullmatch(source.resolve(node.iter)):
            found.append((start(node), end(node.iter), "message_consume"))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator, operation in _decorated(source, node):
                found.append((start(decorator) - 1, definition_end(node), operation))
        elif isinstance(node, ast.ClassDef):
            bases = [source.resolve(base) for base in node.bases]
            handlers = [child for child in node.body if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and child.name in _HANDLERS]
            if any(_REST_CLASSES.fullmatch(base) for base in bases):
                found.extend((start(child), definition_end(child), "http_server") for child in handlers)
                if not handlers and any(_READY_CLASSES.fullmatch(base) for base in bases):
                    found.append((start(node), end(node.bases[-1]), "http_server"))
        # A bare use of a library name is evidence of the technology, never of an operation.
        if isinstance(node, ast.Name) and (technology := _LIBRARIES.get(source.resolve(node).partition(".")[0])):
            spans.setdefault((start(node), end(node)), set()).add("tech:" + technology)
    for first, last, operation in found:
        technology = {"jwt": "jwt", "http": "http", "message": "messaging"}[operation.partition("_")[0]]
        spans.setdefault((first, last), set()).update(("op:" + operation, "tech:" + technology))
    return sorted((first, last, frozenset(tags)) for (first, last), tags in spans.items())
