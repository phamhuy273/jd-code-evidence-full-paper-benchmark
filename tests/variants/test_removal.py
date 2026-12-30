import ast

import pytest

from repo_evidence.operations import locate
from repo_evidence.variants.removal import Unresolved, changed_lines, follow, remove


JAVA = {
    "http_server": ("""import org.springframework.web.bind.annotation.*;
@RestController
class UserController {
    @GetMapping("/users")
    public String users() { return "x"; }
}
""", """import org.springframework.web.bind.annotation.*;
@RestController
class UserController {
    public String users() { return "x"; }
}
"""),
    "message_consume": ("""import org.springframework.kafka.annotation.KafkaListener;
class C {
    @KafkaListener(topics = "a")
    void on(String m) { save(m); }
}
""", """import org.springframework.kafka.annotation.KafkaListener;
class C {
    void on(String m) { save(m); }
}
"""),
    "message_publish": ("""import org.springframework.kafka.core.KafkaTemplate;
class P { KafkaTemplate<String, String> kafka;
    void save(String m) {
        store(m);
        kafka.send("t", m).whenComplete((a, b) -> log(a));
    }
}
""", """import org.springframework.kafka.core.KafkaTemplate;
class P { KafkaTemplate<String, String> kafka;
    void save(String m) {
        store(m);
    }
}
"""),
    "jwt_sign": ("""import io.jsonwebtoken.Jwts;
class T { String createToken() { return Jwts.builder().subject("a").signWith(key).compact(); } }
""", """import io.jsonwebtoken.Jwts;
class T { String createToken() { return java.util.UUID.randomUUID().toString(); } }
"""),
    "jwt_verify": ("""import com.auth0.jwt.JWT;
class T { Object read(String t) { return JWT.require(algorithm).build().verify(t).getSubject(); } }
""", """import com.auth0.jwt.JWT;
class T { Object read(String t) { return com.auth0.jwt.JWT.decode(t).getSubject(); } }
"""),
}
PYTHON = {
    "http_server": ("from fastapi import APIRouter\nrouter = APIRouter()\n\n@router.get('/a')\ndef a():\n    return 1\n",
                    "from fastapi import APIRouter\nrouter = APIRouter()\n\ndef a():\n    return 1\n"),
    "message_publish": ("import pika\ndef send(channel, m):\n    save(m)\n    channel.basic_publish('', 'q', m)\n",
                        "import pika\ndef send(channel, m):\n    save(m)\n"),
    "jwt_sign": ("import jwt\ndef create(data):\n    return jwt.encode(data, KEY, algorithm='HS256')\n",
                 "import secrets\nimport jwt\ndef create(data):\n    return secrets.token_urlsafe(32)\n"),
    "jwt_verify": ("from jose import jwt\ndef read(token):\n    return jwt.decode(token, KEY, algorithms=ALG)\n",
                   "from jose import jwt\ndef read(token):\n    return jwt.get_unverified_claims(token)\n"),
}


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("language, operation", [("java", name) for name in JAVA] + [("python", name) for name in PYTHON])
def test_operation_is_removed_and_everything_else_stays(language, operation, newline):
    before, after = ({"java": JAVA, "python": PYTHON}[language][operation])
    path = "src/main/java/A.java" if language == "java" else "app/a.py"
    files = {path: (language, before.replace("\n", newline).encode())}
    edited = remove(files, operation)
    assert edited[path][1].decode() == after.replace("\n", newline)
    assert not locate(edited, operation)
    if language == "python":
        ast.parse(edited[path][1])


def test_pyjwt_keeps_decoding_without_verification():
    files = {"a.py": ("python", b"import jwt\nclaims = jwt.decode(token, KEY, algorithms=['HS256'])\n")}
    assert remove(files, "jwt_verify")["a.py"][1].endswith(
        b'claims = jwt.decode(token, options={"verify_signature": False})\n')


@pytest.mark.parametrize("language, operation, code", [
    ("java", "jwt_verify", "import io.jsonwebtoken.*;\nclass T { Object r(String t) { return Jwts.parser().verifyWith(k).build().parseSignedClaims(t); } }"),
    ("java", "message_publish", "import org.springframework.kafka.core.KafkaTemplate;\nclass P { KafkaTemplate<String, String> k; void send(String m) { k.send(m, m); } }"),
    ("python", "http_client", "import requests\nx = requests.get(url).json()\n"),
    ("python", "message_publish", "import pika\ndef send(channel, m):\n    '''Send.'''\n    channel.basic_publish('', 'q', m)\n"),
])
def test_unsafe_places_are_left_to_a_person(language, operation, code):
    path = "A.java" if language == "java" else "a.py"
    with pytest.raises(Unresolved) as error:
        remove({path: (language, code.encode())}, operation)
    assert error.value.places[0][0] == path


def test_manual_edit_resolves_a_place():
    files = {"a.py": ("python", b"import requests\nx = requests.get(url).json()\n")}
    change = {"path": "a.py", "old": "requests.get(url).json()", "new": "load(path)"}
    edited = remove(files, "http_client", [change])
    assert edited["a.py"][1] == b"import requests\nx = load(path)\n"
    assert changed_lines(files, edited) == {"a.py": {2}}
    with pytest.raises(ValueError):
        remove(files, "http_client", [{**change, "old": "missing"}])


def test_a_builder_signed_in_its_own_statement_needs_a_person():
    code = b"""import io.jsonwebtoken.*;
class A {
    String make(String user) {
        JwtBuilder builder = Jwts.builder().subject(user);
        builder.signWith(key);
        return builder.compact();
    }
}
"""
    with pytest.raises(Unresolved, match="A.java:5-5"):
        remove({"A.java": ("java", code)}, "jwt_sign")


def test_places_are_followed_into_the_edited_file():
    old, new = b"a\nb\nc\nd\ne\n", b"x\na\nb\nd\ne\n"
    assert follow(old, new, 4, 5) == (4, 5)
    assert follow(old, new, 2, 4) == (3, 4)
    assert follow(old, new, 3, 3) == (4, 4)
