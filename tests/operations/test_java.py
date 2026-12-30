import pytest

from repo_evidence.operations import locate
from repo_evidence.operations.java import java_operations


PATH = "src/main/java/demo/Sample.java"
JJWT = "import io.jsonwebtoken.*;\n"
AUTH0 = "import com.auth0.jwt.JWT;\nimport com.auth0.jwt.JWTVerifier;\n"
SPRING_JWT = "import org.springframework.security.oauth2.jwt.*;\n"
WEB = "import org.springframework.web.bind.annotation.*;\nimport org.springframework.http.ResponseEntity;\n"
KAFKA = "import org.springframework.kafka.core.KafkaTemplate;\nimport org.springframework.kafka.annotation.KafkaListener;\n"
RABBIT = "import org.springframework.amqp.rabbit.core.RabbitTemplate;\nimport org.springframework.amqp.rabbit.annotation.RabbitListener;\n"


def found(source, path=PATH):
    raw = source.encode()
    return {tag[3:] for _, _, tags in java_operations(path, raw) for tag in tags if tag.startswith("op:")}


def in_method(body, fields=""):
    return "class Sample { " + fields + " Object run(String token) throws Exception { " + body + " } }"


CASES = {
    # JWT issue
    "jjwt signs": (JJWT + in_method("return Jwts.builder().subject(token).signWith(key).compact();"), {"jwt_sign"}),
    "jjwt builder in steps": (JJWT + in_method(
        "JwtBuilder b = Jwts.builder(); b.signWith(key); return b.compact();"), {"jwt_sign"}),
    "jjwt builder alone": (JJWT + in_method("return Jwts.builder();"), set()),
    "jjwt unsigned token": (JJWT + in_method("return Jwts.builder().subject(token).compact();"), set()),
    "auth0 signs": (AUTH0 + in_method("return JWT.create().withSubject(token).sign(algorithm);"), {"jwt_sign"}),
    "auth0 create alone": (AUTH0 + in_method("return JWT.create().withSubject(token);"), set()),
    "spring encoder": (SPRING_JWT + in_method("return encoder.encode(params).getTokenValue();", "JwtEncoder encoder;"),
                       {"jwt_sign"}),
    # JWT verify
    "jjwt verifies": (JJWT + in_method("return Jwts.parser().verifyWith(key).build().parseSignedClaims(token).getPayload();"),
                      {"jwt_verify"}),
    "jjwt parser field": (JJWT + in_method("return this.parser.parseClaimsJws(token);", "JwtParser parser;"), {"jwt_verify"}),
    "jjwt parser alone": (JJWT + in_method("return Jwts.parser();"), set()),
    "jjwt unsigned parse": (JJWT + in_method("return Jwts.parser().build().parseClaimsJwt(token);"), set()),
    "auth0 verifies": (AUTH0 + in_method("return JWT.require(algorithm).build().verify(token);"), {"jwt_verify"}),
    "auth0 verifier variable": (AUTH0 + in_method("JWTVerifier v = JWT.require(a).build(); return v.verify(token);"),
                                {"jwt_verify"}),
    "auth0 decode only": (AUTH0 + in_method("return JWT.decode(token).getSubject();"), {"jwt_decode"}),
    "spring decoder": (SPRING_JWT + in_method("return decoder.decode(token);", "JwtDecoder decoder;"), {"jwt_verify"}),
    "spring decoder bean": (SPRING_JWT + in_method("return NimbusJwtDecoder.withSecretKey(key).build();"), {"jwt_verify"}),
    "resource server verifies": ("import org.springframework.security.config.annotation.web.builders.HttpSecurity;\n"
                                 + in_method("return http.oauth2ResourceServer(o -> o.jwt(j -> {})).build();",
                                             "HttpSecurity http;"), {"jwt_verify"}),
    "opaque token server": ("import org.springframework.security.config.annotation.web.builders.HttpSecurity;\n"
                            + in_method("return http.oauth2ResourceServer(o -> o.opaqueToken(t -> {})).build();",
                                        "HttpSecurity http;"), set()),
    "unrelated verify": (AUTH0 + in_method("return mail.verify(token);", "MailService mail;"), set()),
    "commented code": (JJWT + in_method("// Jwts.builder().signWith(key).compact()\n return null;"), set()),
    "own class named Jwts": ("import demo.util.Jwts;\n" + in_method("return Jwts.builder().signWith(k).compact();"), set()),
    # HTTP serve
    "rest endpoint": (WEB + '@RestController class C { @GetMapping("/a") String a() { return ""; } }', {"http_server"}),
    "rest controller without route": (WEB + "@RestController class C { String helper() { return null; } }", set()),
    "response entity in controller": (
        "import org.springframework.stereotype.Controller;\n" + WEB
        + "@Controller class C { @PostMapping ResponseEntity<String> a() { return null; } }", {"http_server"}),
    "view controller": ("import org.springframework.stereotype.Controller;\n" + WEB
                        + '@Controller class C { @GetMapping String page() { return "home"; } }', set()),
    # HTTP call
    "rest template exchange": ("import org.springframework.web.client.RestTemplate;\n"
                               + in_method("return http.exchange(token, GET, null, String.class);", "RestTemplate http;"),
                               {"http_client"}),
    "rest template bean": ("import org.springframework.web.client.RestTemplate;\n"
                           + in_method("return new RestTemplate();"), set()),
    "web client": ("import org.springframework.web.reactive.function.client.WebClient;\n"
                   + in_method("return client.get().uri(token).retrieve().bodyToMono(String.class);", "WebClient client;"),
                   {"http_client"}),
    "web client bean": ("import org.springframework.web.reactive.function.client.WebClient;\n"
                        + in_method("return WebClient.builder().baseUrl(token).build();"), set()),
    "feign client is not a server": (
        "import org.springframework.cloud.openfeign.FeignClient;\n" + WEB
        + '@FeignClient("users") interface Users { @GetMapping("/u") ResponseEntity<String> all(); }', {"http_client"}),
    "java http client": ("import java.net.http.HttpClient;\n"
                         + in_method("return HttpClient.newHttpClient().send(request, handler);"), {"http_client"}),
    # Messaging
    "kafka publish": (KAFKA + in_method('kafka.send("t", token); return null;', "KafkaTemplate<String, String> kafka;"),
                      {"message_publish"}),
    "kafka consume": (KAFKA + 'class C { @KafkaListener(topics = "t") void on(String m) {} }', {"message_consume"}),
    "rabbit publish": (RABBIT + in_method("rabbit.convertAndSend(token); return null;", "RabbitTemplate rabbit;"),
                       {"message_publish"}),
    "rabbit consume": (RABBIT + 'class C { @RabbitListener(queues = "q") void on(String m) {} }', {"message_consume"}),
    "mail send beside kafka import": (KAFKA + in_method("mail.send(token); return null;", "JavaMailSender mail;"), set()),
    "websocket template": ("import org.springframework.messaging.simp.SimpMessagingTemplate;\n"
                           + in_method("ws.convertAndSend(token); return null;", "SimpMessagingTemplate ws;"), set()),
    "parameter shadows field": (KAFKA + "class C { KafkaTemplate<String, String> bus; "
                                "void a(MailBus bus) { bus.send(1); } }", set()),
}


@pytest.mark.parametrize("name", CASES)
def test_operation(name):
    source, expected = CASES[name]
    assert found(source) == expected


def test_operations_in_test_code_do_not_count():
    source, _ = CASES["jjwt signs"]
    assert found(source, "src/test/java/demo/SampleTest.java") == set()


def test_span_is_exact_with_crlf_and_long_methods():
    filler = "".join(f"  int v{i} = {i};\n" for i in range(150))
    source = (KAFKA + "class C { KafkaTemplate<String, String> kafka;\n void a() {\n /* gửi */\n" + filler
              + '  kafka.send("t", "m");\n }\n}\n').replace("\n", "\r\n").encode()
    span, = [(a, b) for a, b, tags in java_operations(PATH, source) if "op:message_publish" in tags]
    assert source[slice(*span)] == b'kafka.send("t", "m");'


@pytest.mark.parametrize("case, wanted, opposite", [
    ("jjwt verifies", "jwt_verify", "jwt_sign"),
    ("rest template exchange", "http_client", "http_server"),
    ("kafka consume", "message_consume", "message_publish"),
])
def test_opposite_operation_is_not_located(case, wanted, opposite):
    files = {PATH: ("java", CASES[case][0].encode())}
    assert locate(files, wanted) and not locate(files, opposite)
