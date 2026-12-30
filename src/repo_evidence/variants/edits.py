"""Byte edits on a file, and what they do to line ranges that were labelled before the edit."""

from typing import NamedTuple


class Edit(NamedTuple):
    start: int
    end: int
    new: bytes = b""


def apply(raw, edits):
    parts, last = [], 0
    for start, end, new in sorted(edits):
        if start < last or end < start:
            raise ValueError("Edits overlap.")
        parts += [raw[last:start], new]
        last = end
    return b"".join((*parts, raw[last:]))


def whole_lines(raw, start, end):
    """Widen a deletion to full lines when nothing else would remain on them."""
    first = raw.rfind(b"\n", 0, start) + 1
    stop = raw.find(b"\n", end)
    stop = len(raw) if stop < 0 else stop + 1
    if raw[first:start].strip() or raw[end:stop].strip():
        return Edit(start, end)
    return Edit(first, stop)


def carry(raw, edits, first, last):
    """Return where lines first..last of the old file are after the edits."""
    lines = raw.split(b"\n")
    start = sum(len(line) + 1 for line in lines[:first - 1])
    end = start + len(b"\n".join(lines[first - 1:last]))
    start += len(raw[start:end]) - len(raw[start:end].lstrip())
    end = start + len(raw[start:end].rstrip())
    before = [edit for edit in edits if edit.end <= start]
    within = [edit for edit in edits if edit.start < end and edit.end > start]
    if any(edit.start <= start and edit.end >= end for edit in within):
        raise ValueError(f"The edits delete labelled lines {first}-{last}.")
    new = apply(raw, edits)
    begin = start + sum(len(edit.new) - (edit.end - edit.start) for edit in before)
    finish = end + sum(len(edit.new) - (edit.end - edit.start) for edit in (*before, *within))
    return new.count(b"\n", 0, begin) + 1, new.count(b"\n", 0, max(begin, finish - 1)) + 1
