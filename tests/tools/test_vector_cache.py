from repo_evidence.tools.retrieval import Embedding
from repo_evidence.tools.vector_cache import VectorCache


def test_vectors_are_reused_only_for_the_same_model(tmp_path):
    calls = []

    def encode(texts):
        calls.extend(texts)
        return [[3.0, 4.0]] * len(texts)

    files = {"a.py": ("python", b"x = 1\n")}
    for fingerprint in ("one", "one", "two"):
        tool = Embedding(encode=encode, vectors=VectorCache(tmp_path / "cache" / "v.sqlite", fingerprint))
        assert tool("jwt_sign", files).present
    assert len(calls) == 4  # Query and excerpt, for each of the two model builds.
