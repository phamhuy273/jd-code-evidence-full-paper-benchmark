"""Overlapping 50-line windows, the excerpts that every retrieval tool searches."""

from typing import NamedTuple


class Chunk(NamedTuple):
    path: str
    start_line: int
    end_line: int
    code: str

    def text(self):
        return f"// File: {self.path}\n// Lines: {self.start_line}-{self.end_line}\n{self.code}"


def chunks(path, raw, size=50, overlap=10):
    # Only "\n" ends a line, so that numbers agree with Git and with the labels.
    lines = raw.decode("utf-8").split("\n")
    if lines[-1] == "":
        lines.pop()
    for start in range(0, len(lines), size - overlap):
        stop = min(start + size, len(lines))
        code = "\n".join(lines[start:stop])
        if code.strip():
            yield Chunk(path, start + 1, stop, code)
        if stop == len(lines):
            break
