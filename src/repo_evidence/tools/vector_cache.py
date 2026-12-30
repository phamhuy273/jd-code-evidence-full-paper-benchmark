"""Keep embedding vectors on disk, so that unchanged excerpts are embedded once across all versions."""

from array import array
import hashlib
import sqlite3


class VectorCache:
    """A mapping from text to vector that belongs to one exact model build."""

    def __init__(self, path, fingerprint):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.fingerprint = fingerprint
        self.database = sqlite3.connect(path)
        self.database.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, value BLOB)")

    def _key(self, text):
        return hashlib.sha256(f"{self.fingerprint}\0{text}".encode()).hexdigest()

    def __contains__(self, text):
        return self.database.execute("SELECT 1 FROM vectors WHERE key=?", (self._key(text),)).fetchone() is not None

    def __getitem__(self, text):
        row = self.database.execute("SELECT value FROM vectors WHERE key=?", (self._key(text),)).fetchone()
        if row is None:
            raise KeyError(text)
        return tuple(array("d", row[0]))

    def __setitem__(self, text, vector):
        with self.database:
            self.database.execute("INSERT OR REPLACE INTO vectors VALUES (?, ?)",
                                  (self._key(text), array("d", vector).tobytes()))
