from repo_evidence.tools.chunking import chunks


def test_windows_overlap_and_cover_every_line():
    raw = "".join(f"dòng {i}\r\n" for i in range(1, 101)).encode()
    found = list(chunks("a.py", raw))
    assert [(chunk.start_line, chunk.end_line) for chunk in found] == [(1, 50), (41, 90), (81, 100)]
    assert found[1].code.startswith("dòng 41\r")


def test_short_and_empty_files():
    assert [(chunk.start_line, chunk.end_line) for chunk in chunks("a.py", b"x = 1")] == [(1, 1)]
    assert list(chunks("a.py", b"")) == list(chunks("a.py", b"\n\n")) == []
