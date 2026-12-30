"""The six operations, and where they occur in a set of files."""

from typing import NamedTuple

from .java import java_operations
from .python import python_operations


class Operation(NamedTuple):
    technology: str
    statement: str
    opposite: str


OPERATIONS = {
    "jwt_sign": Operation("jwt", "issues signed JWT tokens", "jwt_verify"),
    "jwt_verify": Operation("jwt", "verifies the signature of JWT tokens", "jwt_sign"),
    "http_server": Operation("http", "serves HTTP API endpoints", "http_client"),
    "http_client": Operation("http", "calls HTTP APIs of other services", "http_server"),
    "message_publish": Operation("messaging", "publishes messages to Kafka or RabbitMQ", "message_consume"),
    "message_consume": Operation("messaging", "consumes messages from Kafka or RabbitMQ", "message_publish"),
}
_DETECTORS = {"java": java_operations, "python": python_operations}


def locate(files, operation):
    """List (path, first line, last line) of every detected occurrence, for a person to confirm."""
    if operation not in OPERATIONS:
        raise ValueError(f"Unknown operation: {operation}")
    places = set()
    for path, (language, raw) in files.items():
        if language in _DETECTORS:
            for start, end, tags in _DETECTORS[language](path, raw):
                if "op:" + operation in tags:
                    places.add((path, raw.count(b"\n", 0, start) + 1, raw.count(b"\n", 0, end - 1) + 1))
    return sorted(places)
