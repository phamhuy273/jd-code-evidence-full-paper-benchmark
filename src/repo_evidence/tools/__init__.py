"""Every audited tool takes an operation name and a repository's files, and returns an Answer."""

from typing import NamedTuple


class Citation(NamedTuple):
    path: str
    start_line: int
    end_line: int


class Answer(NamedTuple):
    present: bool | None  # None when the tool failed to give a valid answer.
    citations: tuple = ()
    score: float | None = None
    error: str | None = None
