"""Locate six contrasting Java operations in a whole source file, with exact byte spans.

JWT issue/verify, HTTP serve/call and message publish/consume are read from the syntax
tree. A call counts only when its receiver resolves to an imported library type, so
builders, dependencies and same-named methods of other classes are not operations.
"""

import re

from tree_sitter import Language, Parser
import tree_sitter_java


_PARSER = Parser(Language(tree_sitter_java.language()))


_TYPES = {
    "jwt": {
        "io.jsonwebtoken": "Jwts JwtBuilder JwtParser JwtParserBuilder",
        "com.auth0.jwt": "JWT JWTVerifier JWTCreator",
        "com.auth0.jwt.interfaces": "JWTVerifier",
        "com.nimbusds.jwt": "SignedJWT",
        "com.nimbusds.jose": "JWSObject",
        "com.nimbusds.jwt.proc": "ConfigurableJWTProcessor DefaultJWTProcessor JWTProcessor",
        "org.springframework.security.oauth2.jwt": ("JwtEncoder NimbusJwtEncoder JwtDecoder NimbusJwtDecoder "
                                                    "JwtDecoders ReactiveJwtDecoder NimbusReactiveJwtDecoder"),
    },
    "http": {
        "org.springframework.web.bind.annotation": ("RestController ResponseBody RequestMapping GetMapping PostMapping "
                                                    "PutMapping DeleteMapping PatchMapping"),
        "org.springframework.web.client": "RestTemplate RestOperations RestClient",
        "org.springframework.web.reactive.function.client": "WebClient",
        "org.springframework.cloud.openfeign": "FeignClient",
        "java.net.http": "HttpClient",
        "okhttp3": "OkHttpClient",
        "org.apache.http.impl.client": "CloseableHttpClient HttpClients",
        "org.apache.http.client": "HttpClient",
        "org.apache.hc.client5.http.impl.classic": "CloseableHttpClient HttpClients",
    },
    "messaging": {
        "org.springframework.kafka.core": "KafkaTemplate",
        "org.springframework.kafka.annotation": "KafkaListener",
        "org.apache.kafka.clients.producer": "KafkaProducer Producer",
        "org.apache.kafka.clients.consumer": "KafkaConsumer Consumer",
        "org.springframework.amqp.rabbit.core": "RabbitTemplate RabbitOperations",
        "org.springframework.amqp.core": "AmqpTemplate",
        "org.springframework.amqp.rabbit.annotation": "RabbitListener",
        "org.springframework.cloud.stream.function": "StreamBridge",
    },
}
_KNOWN = {f"{package}.{name}": technology for technology, packages in _TYPES.items()
          for package, names in packages.items() for name in names.split()}

# operation, receiver types, final method names, methods that must also be called on that object
_CALLS = (
    ("jwt_sign", {"Jwts", "JwtBuilder"}, {"compact"}, {"signWith"}),
    ("jwt_sign", {"JWT", "JWTCreator"}, {"sign"}, {"create"}),
    ("jwt_sign", {"SignedJWT", "JWSObject"}, {"sign"}, set()),
    ("jwt_sign", {"JwtEncoder", "NimbusJwtEncoder"}, {"encode"}, set()),
    ("jwt_verify", {"Jwts", "JwtParser", "JwtParserBuilder"}, {"parseClaimsJws", "parseSignedClaims"}, set()),
    ("jwt_verify", {"JWT", "JWTVerifier"}, {"verify"}, set()),
    ("jwt_verify", {"SignedJWT", "JWSObject"}, {"verify"}, set()),
    ("jwt_verify", {"ConfigurableJWTProcessor", "DefaultJWTProcessor", "JWTProcessor"}, {"process"}, set()),
    ("jwt_verify", {"JwtDecoder", "ReactiveJwtDecoder", "NimbusJwtDecoder", "NimbusReactiveJwtDecoder"}, {"decode"}, set()),
    # Declaring the decoder bean makes Spring Security verify each request's token.
    ("jwt_verify", {"NimbusJwtDecoder", "NimbusReactiveJwtDecoder"}, {"build"}, set()),
    ("jwt_verify", {"JwtDecoders"}, {"fromIssuerLocation", "fromOidcIssuerLocation"}, set()),
    ("jwt_decode", {"JWT"}, {"decode"}, set()),
    ("jwt_decode", {"SignedJWT"}, {"parse"}, set()),
    ("http_client", {"RestTemplate", "RestOperations"},
     {"exchange", "execute", "getForObject", "getForEntity", "postForObject", "postForEntity", "postForLocation",
      "patchForObject", "put", "delete", "headForHeaders", "optionsForAllow"}, set()),
    ("http_client", {"WebClient", "RestClient"}, {"retrieve", "exchange", "exchangeToMono", "exchangeToFlux"}, set()),
    ("http_client", {"HttpClient"}, {"send", "sendAsync", "execute"}, set()),
    ("http_client", {"CloseableHttpClient", "HttpClients"}, {"execute"}, set()),
    ("http_client", {"OkHttpClient"}, {"newCall"}, set()),
    ("message_publish", {"KafkaTemplate"}, {"send", "sendDefault"}, set()),
    ("message_publish", {"KafkaProducer", "Producer"}, {"send"}, set()),
    ("message_publish", {"RabbitTemplate", "RabbitOperations", "AmqpTemplate"},
     {"send", "convertAndSend", "sendAndReceive", "convertSendAndReceive"}, set()),
    ("message_publish", {"StreamBridge"}, {"send"}, set()),
    ("message_consume", {"KafkaConsumer", "Consumer"}, {"poll"}, set()),
    ("message_consume", {"RabbitTemplate", "RabbitOperations", "AmqpTemplate"}, {"receive", "receiveAndConvert"}, set()),
)
_LISTENERS = {"KafkaListener", "RabbitListener"}
_ROUTES = {"RequestMapping", "GetMapping", "PostMapping", "PutMapping", "DeleteMapping", "PatchMapping"}
_ENTITY = {"ResponseEntity", "HttpEntity"}
_DECLARATIONS = {"field_declaration", "local_variable_declaration", "formal_parameter", "resource"}
_CLASSES = {"class_declaration", "interface_declaration", "record_declaration", "enum_declaration"}
_TEST_SOURCE = re.compile(r"(?:^|/)src/(?:test|it|integrationTest|testFixtures)/|(?:Test|Tests|IT)\.java$")


def _text(node):
    return node.text.decode("utf-8", "replace")


def _simple_type(node):
    """RestClient.Builder and KafkaTemplate<K, V> are read as their leading type name."""
    match = re.match(r"[\w$]+", _text(node))
    return match[0] if match else ""


def _imports(root):
    """Map the simple names this file binds to a supported library type."""
    named, starred = {}, set()
    for node in root.named_children:
        if node.type != "import_declaration" or re.match(r"import\s+static\b", _text(node)):
            continue
        name = re.sub(r"\s+|^import|;", "", _text(node))
        if name.endswith(".*"):
            starred.add(name[:-2])
        else:
            named[name.rpartition(".")[2]] = _KNOWN.get(name)
    for full, technology in _KNOWN.items():
        package, _, simple = full.rpartition(".")
        if package in starred:
            named.setdefault(simple, technology)
    return {name: technology for name, technology in named.items() if technology}


def _annotations(node):
    modifiers = next((child for child in node.named_children if child.type == "modifiers"), None)
    if modifiers is None:
        return {}
    return {_text(child.child_by_field_name("name")): child for child in modifiers.named_children
            if child.type in ("annotation", "marker_annotation")}


def _owner(node):
    while node is not None and node.type not in _CLASSES:
        node = node.parent
    return node


def _scope(declaration):
    node = declaration.parent
    if node.type in ("formal_parameters", "resource_specification"):
        return node.parent
    return node


class _File:
    def __init__(self, root):
        self.imports = _imports(root)
        self.variables = {}
        self.nodes = []
        stack = [root]
        while stack:
            node = stack.pop()
            self.nodes.append(node)
            stack.extend(node.named_children)
            if node.type in _DECLARATIONS and (kind := node.child_by_field_name("type")) is not None:
                names = [child for child in node.named_children if child.type == "variable_declarator"] or [node]
                for declared in names:
                    name = declared.child_by_field_name("name")
                    if name is None:
                        continue
                    value = declared.child_by_field_name("value")
                    self.variables.setdefault(_scope(node), {})[_text(name)] = (_simple_type(kind), value)

    def declared(self, name, node, fields_only=False):
        while node is not None:
            if not (fields_only and node.type != "class_body"):
                if name in self.variables.get(node, {}):
                    return self.variables[node][name]
            node = node.parent
        return None

    def receiver(self, call):
        """Return the library type at the root of a call chain, its method names and its variable."""
        names, node = [], call
        while node is not None and node.type == "method_invocation":
            names.append(_text(node.child_by_field_name("name")))
            node = node.child_by_field_name("object")
        if node is None:
            return None, names, None
        fields_only = node.type == "field_access" and _text(node.child_by_field_name("object")) == "this"
        if fields_only:
            node = node.child_by_field_name("field")
        if node.type == "object_creation_expression":
            kind, variable = _simple_type(node.child_by_field_name("type")), None
        elif node.type == "identifier":
            variable = _text(node)
            declared = self.declared(variable, call, fields_only)
            kind = variable
            if declared:
                kind, value = declared
                if kind == "var" and value is not None and value.type == "method_invocation":
                    kind, _, _ = self.receiver(value)
                elif kind == "var" and value is not None and value.type == "object_creation_expression":
                    kind = _simple_type(value.child_by_field_name("type"))
            else:
                variable = None
        else:
            return None, names, None
        return (kind if kind in self.imports else None), names, variable


def _enclosing_method(node):
    while node is not None and node.type not in ("method_declaration", "constructor_declaration", "lambda_expression"):
        node = node.parent
    return node


def _statement(node):
    """A complete statement is the smallest span a reader can judge on its own."""
    while node.parent is not None and node.parent.type not in ("block", "class_body", "switch_block_statement_group",
                                                               "constructor_body", "program"):
        if node.type == "block":
            break
        node = node.parent
    return node


def _call_operations(source, calls):
    chains = [(call, *source.receiver(call)) for call in calls]
    for call, kind, names, variable in chains:
        if kind is None:
            continue
        for operation, types, finals, required in _CALLS:
            if kind not in types or names[0] not in finals:
                continue
            nodes = [call]
            missing = required - set(names)
            if missing and variable:
                method = _enclosing_method(call)
                for other, _, other_names, other_variable in chains:
                    if (other_variable == variable and missing & set(other_names)
                            and _enclosing_method(other) == method and other.start_byte < call.start_byte):
                        nodes.append(other)
                        missing -= set(other_names)
                value = (source.declared(variable, call) or (None, None))[1]
                if missing and value is not None and value.type == "method_invocation":
                    initial = source.receiver(value)[1]
                    if missing & set(initial):
                        nodes.append(value)
                        missing -= set(initial)
            if missing:
                continue
            statements = [_statement(node) for node in nodes]
            yield min(s.start_byte for s in statements), max(s.end_byte for s in statements), operation


def _resource_server(call):
    """http.oauth2ResourceServer(o -> o.jwt(...)) hands token verification to Spring Security."""
    name = _text(call.child_by_field_name("name"))
    arguments = _text(call.child_by_field_name("arguments"))
    return name == "oauth2ResourceServer" and re.search(r"\bjwt\b", arguments)


def _declared_operations(source, node):
    present = {name for name in _annotations(node) if name in source.imports}
    if node.type == "method_declaration":
        name = node.child_by_field_name("name")
        owner = _owner(node)
        around = _annotations(owner) if owner is not None else {}
        result = node.child_by_field_name("type")
        if (present & _ROUTES and "FeignClient" not in around
                and ({"RestController", "ResponseBody"} & (set(around) | present) & set(source.imports)
                     or "Controller" in around and result is not None and _simple_type(result) in _ENTITY)):
            route = min(_annotations(node)[route].start_byte for route in present & _ROUTES)
            yield route, name.end_byte, "http_server"
    if node.type in ("method_declaration", "class_declaration"):
        for listener in present & _LISTENERS:
            yield _annotations(node)[listener].start_byte, node.child_by_field_name("name").end_byte, "message_consume"
    if node.type == "interface_declaration" and "FeignClient" in present:
        yield _annotations(node)["FeignClient"].start_byte, node.end_byte, "http_client"


def _technology(operation):
    return {"jwt": "jwt", "http": "http", "message": "messaging"}[operation.partition("_")[0]]


def java_operations(path, raw):
    """Return (start byte, end byte, tags) with op:<operation> and tech:<technology> tags."""
    if _TEST_SOURCE.search(path):
        return []
    source = _File(_PARSER.parse(raw).root_node)
    spans = {}
    calls = [node for node in source.nodes if node.type == "method_invocation"]
    found = list(_call_operations(source, calls))
    for call in calls:
        if _resource_server(call):
            found.append((call.start_byte, call.end_byte, "jwt_verify"))
    for node in source.nodes:
        found.extend(_declared_operations(source, node))
        # A bare use of a library type is evidence of the technology, never of an operation.
        if node.type in ("type_identifier", "identifier") and _text(node) in source.imports:
            parent = node.parent
            while parent is not None and parent.type not in ("import_declaration", "program"):
                parent = parent.parent
            if parent is None or parent.type == "program":
                spans.setdefault((node.start_byte, node.end_byte), set()).add("tech:" + source.imports[_text(node)])
    for start, end, operation in found:
        spans.setdefault((start, end), set()).update(("op:" + operation, "tech:" + _technology(operation)))
    return sorted((start, end, frozenset(tags)) for (start, end), tags in spans.items())
