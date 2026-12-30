import json

from repo_evidence.tools import Answer, Citation
from repo_evidence.tools.agent import Agent
from repo_evidence.tools.lines import LineCheck
from repo_evidence.tools.llm import Model
from repo_evidence.tools.neutral import neutralize
from repo_evidence.tools.retrieval import OracleLlm


JAVA = b"""package demo;
import io.jsonwebtoken.Jwts;
import org.acme.Client;
/** Issues
 * JWT tokens. */
class JwtTokenService {
    private final Client client = new Client();
    String signToken(String user) {
        // sign the token
        return Jwts.builder().subject(user).signWith(key).compact();
    }
    void send(String token) {
        client.send(signToken(token));
        this.client.send(token);
        helper.send(token);
    }
}
"""
PYTHON = b"""import jwt
from kafka import KafkaProducer

producer = KafkaProducer(acks=1)

class TokenMaker:
    def encode(self, user, acks):
        '''Sign a token.'''
        token = jwt.encode(user, "k", algorithm="HS256")
        producer.send("t", token)
        return self.send(token)

    def send(self, token):
        return self.encode(token, acks=2)
"""


def test_own_names_go_and_library_names_stay():
    files = {"src/JwtTokenService.java": ("java", JAVA), "README.md": ("document", b"JWT")}
    text = neutralize(files, "src/JwtTokenService.java")
    assert text.count("\n") == JAVA.count(b"\n")
    assert "Jwts.builder().subject(" in text and ".signWith(key).compact()" in text and "new Client()" in text
    assert not any(word in text for word in ("JwtTokenService", "signToken", "sign the token", "Issues"))
    lines = text.split("\n")
    assert ".send(" in lines[12] and ".send(" in lines[13] and ".send(" not in lines[14]
    assert neutralize(files, "README.md") is None


def test_python_library_calls_and_their_keywords_stay():
    text = neutralize({"app/maker.py": ("python", PYTHON)}, "app/maker.py")
    lines = text.split("\n")
    assert "jwt.encode(" in text and "algorithm=" in text and "KafkaProducer(acks=1)" in lines[3]
    assert '.send("t"' in lines[9] and ".send(" not in lines[10]
    assert ".encode(" not in lines[13] and "acks" not in lines[13]
    assert "Sign a token" not in text and "TokenMaker" not in text and len(lines) == PYTHON.count(b"\n") + 1
    compile(text, "x", "exec")


def scripted(*replies):
    left, asked = list(replies), []

    def send(name, messages, temperature, seed, **options):
        asked.append([dict(message) for message in messages])
        reply = left.pop(0)
        return (reply if isinstance(reply, dict) else {"role": "assistant", "content": reply}), 1, 1
    return Model("stub", send=send), asked


def first(*citations):
    return lambda operation, files, run: Answer(True, tuple(Citation(*c) for c in citations), log=({"reply": "first"},))


FILES = {"A.java": ("java", JAVA), "README.md": ("document", b"Issues JWT tokens\n")}


def test_a_yes_needs_lines():
    model, asked = scripted('{"lines": [2]}')
    answer = LineCheck(model, first(("README.md", 1, 1), ("A.java", 9, 11)))("jwt_sign", FILES)
    assert answer.present is True and answer.citations == (Citation("A.java", 10, 10),) and len(answer.log) == 2
    prompt = asked[0][0]["content"]
    assert "2:         return Jwts" in prompt and "A.java" not in prompt and "signToken" not in prompt

    model, _ = scripted('{"lines": []}')
    answer = LineCheck(model, first(("A.java", 1, 6)))("jwt_sign", FILES)
    assert answer.present is False and answer.abstained
    model, asked = scripted()
    assert LineCheck(model, first(("README.md", 1, 1)))("jwt_sign", FILES).abstained and not asked


def test_unreadable_lines_are_an_error():
    model, _ = scripted("a", "b", "c")
    assert LineCheck(model, first(("A.java", 1, 6)))("jwt_sign", FILES).present is None


def call(name, **arguments):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": arguments}}]}


def test_agent_explores_and_cites():
    cited = [{"path": "A.java", "start_line": 10, "end_line": 10}, {"path": "B.java", "start_line": 1, "end_line": 1}]
    model, asked = scripted(call("list_files", folder=""), call("search", text="SIGNWITH"),
                            call("read_file", path="../../etc/passwd"), call("read_file", path="A.java", start_line=8),
                            json.dumps({"answer": "yes", "citations": cited}))
    answer = Agent(model)("jwt_sign", FILES)
    results = [message["content"] for message in asked[-1] if message["role"] == "tool"]
    assert results[0] == "A.java\nREADME.md" and results[1].startswith("A.java:10: return Jwts")
    assert results[2] == "There is no such file." and results[3].startswith("8:     String signToken")
    assert answer.present is True and answer.citations == (Citation("A.java", 10, 10),) and answer.error
    assert answer.retrieved == (Citation("A.java", 8, 18),) and len(answer.log) == 5


def test_agent_must_answer_in_the_end():
    model, asked = scripted(*[call("search", text="x")] * 2, '{"answer": "insufficient", "citations": []}')
    answer = Agent(model, steps=2)("jwt_sign", FILES)
    assert answer.present is False and answer.abstained and "Stop exploring" in asked[-1][-1]["content"]
    model, _ = scripted("a", "b", "c")
    assert Agent(model)("jwt_sign", FILES).present is None


def test_oracle_shows_the_labelled_place():
    model, asked = scripted('{"answer": "yes", "excerpts": [1]}')
    code = b"\n".join(b"line%d" % i for i in range(1, 201))
    places = [{"path": "a.py", "start_line": 100, "end_line": 102}]
    answer = OracleLlm(model)("jwt_sign", {"a.py": ("python", code)}, 0, places)
    assert answer.citations == (Citation("a.py", 77, 126),) and "line101\n" in asked[0][0]["content"]
