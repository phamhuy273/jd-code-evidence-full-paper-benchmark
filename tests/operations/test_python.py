import pytest

from repo_evidence.operations import locate
from repo_evidence.operations.python import python_operations


PATH = "app/sample.py"
FASTAPI = "from fastapi import APIRouter, FastAPI\nrouter = APIRouter()\n"
FLASK = "from flask import Flask, jsonify, render_template\napp = Flask(__name__)\n"
PIKA = "import pika\nchannel = pika.BlockingConnection(params).channel()\n"
AIO_PIKA = ("import aio_pika\nasync def run():\n    connection = await aio_pika.connect_robust(url)\n"
            "    channel = await connection.channel()\n")


def found(source, path=PATH):
    return {tag[3:] for _, _, tags in python_operations(path, source.encode()) for tag in tags if tag.startswith("op:")}


CASES = {
    # JWT issue
    "pyjwt signs": ("import jwt\ntoken = jwt.encode(payload, key, algorithm='HS256')\n", {"jwt_sign"}),
    "imported function signs": ("from jwt import encode as make\ntoken = make(payload, key)\n", {"jwt_sign"}),
    "jose signs": ("from jose import jwt\ndef create(data):\n    return jwt.encode(data, KEY, ALG)\n", {"jwt_sign"}),
    "flask extension signs": ("from flask_jwt_extended import create_access_token\nt = create_access_token(identity=1)\n",
                              {"jwt_sign"}),
    "unsigned token": ("import jwt\ntoken = jwt.encode(payload, None, algorithm='none')\n", set()),
    "import alone": ("import jwt\nfrom jose import JWTError\n", set()),
    "other encode": ("import jwt\ndata = text.encode('utf-8')\n", set()),
    "algorithm from settings": ("import jwt\nfrom .settings import ALG\nt = jwt.encode(payload, key, algorithm=ALG)\n", {"jwt_sign"}),
    "client reassigned from itself": ("import requests\ns = requests.Session()\ns = wrap(s)\ns.get(url)\n", {"http_client"}),
    "own module named jwt": ("from .security import jwt\ntoken = jwt.encode(payload, key)\n", set()),
    "commented code": ("import jwt\n# jwt.encode(payload, key)\n", set()),
    # JWT verify
    "pyjwt verifies": ("import jwt\ndata = jwt.decode(token, key, algorithms=['HS256'])\n", {"jwt_verify"}),
    "jose verifies": ("from jose import jwt\ndata = jwt.decode(token, KEY, algorithms=[ALG])\n", {"jwt_verify"}),
    "signature check disabled": ("import jwt\nd = jwt.decode(token, options={'verify_signature': False})\n", {"jwt_decode"}),
    "options in a constant": ("import jwt\nOPTS = {'verify_signature': False}\nd = jwt.decode(token, options=OPTS)\n",
                              {"jwt_decode"}),
    "old verify flag": ("import jwt\nd = jwt.decode(token, verify=False)\n", {"jwt_decode"}),
    "unverified claims": ("from jose import jwt\nd = jwt.get_unverified_claims(token)\n", {"jwt_decode"}),
    "flask extension verifies": ("from flask_jwt_extended import jwt_required\n@jwt_required()\ndef me():\n    pass\n",
                                 {"jwt_verify"}),
    # HTTP serve
    "fastapi route": (FASTAPI + "@router.get('/a')\nasync def a():\n    return {}\n", {"http_server"}),
    "router without route": (FASTAPI + "def a():\n    return {}\n", set()),
    "flask data route": (FLASK + "@app.route('/a')\ndef a():\n    return jsonify(x=1)\n", {"http_server"}),
    "flask page route": (FLASK + "@app.route('/')\ndef home():\n    return render_template('home.html')\n", set()),
    "flask page and data route": (FLASK + "@app.route('/')\ndef home():\n    if x:\n        return jsonify(x=1)\n"
                                  "    return render_template('home.html')\n", {"http_server"}),
    "route on a blueprint from another file": ("from app.main import bp\n@bp.route('/a')\ndef a():\n    return {}\n",
                                               {"http_server"}),
    "django rest view": ("from rest_framework.views import APIView\nclass Users(APIView):\n    def get(self, request):\n"
                         "        return Response([])\n", {"http_server"}),
    "django rest viewset": ("from rest_framework import viewsets\nclass Users(viewsets.ModelViewSet):\n    queryset = q\n",
                            {"http_server"}),
    "django rest function": ("from rest_framework.decorators import api_view\n@api_view(['GET'])\ndef a(request):\n"
                             "    return Response([])\n", {"http_server"}),
    "unrelated get decorator": ("from cachetools import cache\n@cache.get('/a')\ndef a():\n    return 1\n", set()),
    # HTTP call
    "requests call": ("import requests\nr = requests.post(url, json={})\n", {"http_client"}),
    "requests session field": ("import requests\nclass C:\n    def __init__(self):\n        self.s = requests.Session()\n"
                               "    def go(self):\n        return self.s.get(url)\n", {"http_client"}),
    "httpx context": ("import httpx\nasync def f():\n    async with httpx.AsyncClient() as client:\n"
                      "        r = await client.get(url)\n", {"http_client"}),
    "httpx parameter": ("import httpx\nasync def f(client: httpx.AsyncClient):\n    return await client.post(url)\n",
                        {"http_client"}),
    "aiohttp context": ("import aiohttp\nasync def f():\n    async with aiohttp.ClientSession() as s:\n"
                        "        async with s.get(url) as r:\n            return await r.json()\n", {"http_client"}),
    "session created only": ("import requests\ns = requests.Session()\n", set()),
    "flask request object": ("from flask import request\nx = request.args.get('a')\n", set()),
    "dictionary get": ("import requests\nx = settings.get('url')\n", set()),
    # Messaging
    "kafka publish": ("from kafka import KafkaProducer\np = KafkaProducer()\np.send('t', b'')\n", {"message_publish"}),
    "kafka producer set later": ("from kafka import KafkaProducer\nclass B:\n    def __init__(self):\n        self.p = None\n"
                                 "    def start(self):\n        self.p = KafkaProducer()\n    def go(self):\n"
                                 "        self.p.send('t', b'')\n", {"message_publish"}),
    "kafka producer alone": ("from kafka import KafkaProducer\np = KafkaProducer()\n", set()),
    "kafka consume loop": ("from kafka import KafkaConsumer\nc = KafkaConsumer('t')\nfor m in c:\n    print(m)\n",
                           {"message_consume"}),
    "kafka consumer alone": ("from kafka import KafkaConsumer\nc = KafkaConsumer('t')\n", set()),
    "confluent publish": ("from confluent_kafka import Producer\np = Producer(conf)\np.produce('t', b'')\n",
                          {"message_publish"}),
    "confluent consume": ("from confluent_kafka import Consumer\nc = Consumer(conf)\nwhile True:\n    m = c.poll(1.0)\n",
                          {"message_consume"}),
    "confluent delivery poll": ("from confluent_kafka import Producer\np = Producer(conf)\np.poll(0)\n", set()),
    "aiokafka publish": ("from aiokafka import AIOKafkaProducer\nasync def f():\n    p = AIOKafkaProducer()\n"
                         "    await p.send_and_wait('t', b'')\n", {"message_publish"}),
    "aiokafka consume": ("from aiokafka import AIOKafkaConsumer\nasync def f():\n    c = AIOKafkaConsumer('t')\n"
                         "    async for m in c:\n        print(m)\n", {"message_consume"}),
    "pika publish": (PIKA + "channel.basic_publish('', 'q', b'')\n", {"message_publish"}),
    "pika consume": (PIKA + "channel.basic_consume('q', on_message)\n", {"message_consume"}),
    "pika reply in callback": ("import pika\ndef on_message(ch, method, props, body):\n    ch.basic_publish('', 'r', b'')\n",
                               {"message_publish"}),
    "pika queue only": (PIKA + "channel.queue_declare('q')\n", set()),
    "aio-pika publish": (AIO_PIKA + "    await channel.default_exchange.publish(aio_pika.Message(b''), routing_key='q')\n",
                         {"message_publish"}),
    "aio-pika consume": (AIO_PIKA + "    queue = await channel.declare_queue('q')\n    await queue.consume(handle)\n",
                         {"message_consume"}),
    "websocket send": ("from kafka import KafkaProducer\nasync def f(ws):\n    await ws.send('x')\n", set()),
    "parameter shadows global": ("from kafka import KafkaProducer\np = KafkaProducer()\ndef f(p):\n    p.send('x')\n", set()),
    "invalid syntax": ("import jwt\nprint 'x'\njwt.encode(a, b)\n", set()),
}


@pytest.mark.parametrize("name", CASES)
def test_operation(name):
    source, expected = CASES[name]
    assert found(source) == expected


@pytest.mark.parametrize("path", ["tests/helpers.py", "app/test_auth.py", "app/auth_test.py", "conftest.py"])
def test_operations_in_test_code_do_not_count(path):
    assert found(CASES["pyjwt signs"][0], path) == set()


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_span_is_exact_with_unicode(newline):
    source = "import jwt\n\ndef tạo():\n    ghi = 'khóa'; return jwt.encode(\n        'đ', key)\n".replace("\n", newline).encode()
    span, = [(a, b) for a, b, tags in python_operations(PATH, source) if "op:jwt_sign" in tags]
    assert source[slice(*span)].decode() == "return jwt.encode(\n        'đ', key)".replace("\n", newline)


def test_route_span_covers_decorator_and_function_name():
    source = CASES["fastapi route"][0].encode()
    span, = [(a, b) for a, b, tags in python_operations(PATH, source) if "op:http_server" in tags]
    assert source[slice(*span)] == b"@router.get('/a')\nasync def a"


@pytest.mark.parametrize("case, wanted, opposite", [
    ("pyjwt verifies", "jwt_verify", "jwt_sign"),
    ("requests call", "http_client", "http_server"),
    ("kafka consume loop", "message_consume", "message_publish"),
])
def test_opposite_operation_is_not_located(case, wanted, opposite):
    files = {PATH: ("python", CASES[case][0].encode())}
    assert locate(files, wanted) and not locate(files, opposite)
