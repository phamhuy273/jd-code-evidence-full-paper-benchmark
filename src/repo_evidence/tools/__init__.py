"""Every audited tool takes an operation name, a repository's files and a run number, and returns an Answer."""

from typing import NamedTuple


class Citation(NamedTuple):
    path: str
    start_line: int
    end_line: int


class Answer(NamedTuple):
    present: bool | None  # None only when no decision can be read.
    citations: tuple = ()
    abstained: bool = False  # "Not enough evidence": not a claim, but reported apart from a no.
    score: float | None = None
    error: str | None = None  # Kept beside a readable decision too, such as a yes with impossible citations.
    retrieved: tuple = ()  # What the decision was based on, to separate search misses from reading mistakes.
    log: tuple = ()  # Every model reply, with its tokens and seconds.
