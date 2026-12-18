"""Build and search the index: chunks, their keyword index and their vectors, in one SQLite file.

All SQL in the project stays in this module.
"""

import logging
import os
import pathlib
import re
import sqlite3
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass

import sqlite_vec

from rfc_qa.chunk import Chunk
from rfc_qa.errors import IndexBuildError, IndexUnavailableError

logger = logging.getLogger(__name__)

DEFAULT_LIMIT = 5

# BM25 weight of a match in each FTS column, so section titles count more than body text.
_TITLE_WEIGHT = 10.0
_TEXT_WEIGHT = 1.0
_EXCERPT_CHARS = 160

_SCHEMA = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE chunks (
    id INTEGER PRIMARY KEY,
    chunk_id TEXT NOT NULL UNIQUE,
    rfc_number INTEGER NOT NULL,
    rfc_title TEXT NOT NULL,
    family TEXT NOT NULL,
    section_number TEXT NOT NULL,
    section_title TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE VIRTUAL TABLE chunks_fts USING fts5(
    section_title,
    text,
    content='chunks',
    content_rowid='id',
    tokenize='porter unicode61'
);
CREATE TABLE obsolete_rfcs (
    rfc INTEGER NOT NULL,
    obsoleted_by INTEGER NOT NULL,
    PRIMARY KEY (rfc, obsoleted_by)
);
"""

# Each chunk's vector, at unit length, as 32-bit floats. Written only when ingestion embeds the chunks.
_VECTOR_SCHEMA = """
CREATE TABLE chunk_vectors (id INTEGER PRIMARY KEY REFERENCES chunks(id), embedding BLOB NOT NULL);
"""

_SEARCH_SQL = """
SELECT c.chunk_id, c.rfc_number, c.rfc_title, c.family, c.section_number, c.section_title, c.text,
       bm25(chunks_fts, ?, ?) AS rank
FROM chunks_fts
JOIN chunks AS c ON c.id = chunks_fts.rowid
WHERE chunks_fts MATCH ?
ORDER BY rank, c.chunk_id
LIMIT ?
"""

# An exact scan, so that ties break by chunk ID and a deeper search extends a shallower one.
_VECTOR_SEARCH_SQL = """
SELECT c.chunk_id, c.rfc_number, c.rfc_title, c.family, c.section_number, c.section_title, c.text,
       vec_distance_cosine(v.embedding, ?) AS distance
FROM chunk_vectors AS v
JOIN chunks AS c ON c.id = v.id
ORDER BY distance, c.chunk_id
LIMIT ?
"""


@dataclass(frozen=True)
class SearchResult:
    """A matching chunk and its relevance. A higher ``score`` is a better match."""

    chunk: Chunk
    score: float


def _write_index(
    path: str,
    chunks: Sequence[Chunk],
    metadata: Mapping[str, object],
    vectors: Sequence[Sequence[float]] | None,
    obsolete: Mapping[int, Iterable[int]],
) -> None:
    connection = sqlite3.connect(path)
    try:
        # The file is only moved into place once complete, so a journal adds nothing.
        connection.execute("PRAGMA journal_mode=OFF")
        connection.executescript(_SCHEMA)
        connection.executemany(
            "INSERT INTO metadata (key, value) VALUES (?, ?)",
            [(key, str(value)) for key, value in sorted(metadata.items())],
        )
        connection.executemany(
            "INSERT INTO chunks (chunk_id, rfc_number, rfc_title, family, section_number,"
            " section_title, text) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                (c.chunk_id, c.rfc_number, c.rfc_title, c.family, c.section_number, c.section_title, c.text)
                for c in chunks
            ],
        )
        connection.execute("INSERT INTO chunks_fts (chunks_fts) VALUES ('rebuild')")
        connection.executemany(
            "INSERT INTO obsolete_rfcs (rfc, obsoleted_by) VALUES (?, ?)",
            sorted((rfc, by) for rfc, replacing in obsolete.items() for by in set(replacing)),
        )
        if vectors is not None:
            connection.executescript(_VECTOR_SCHEMA)
            connection.executemany(
                "INSERT INTO chunk_vectors (id, embedding) SELECT id, ? FROM chunks WHERE chunk_id = ?",
                [
                    (sqlite_vec.serialize_float32(list(vector)), chunk.chunk_id)
                    for chunk, vector in zip(chunks, vectors, strict=True)
                ],
            )
        connection.commit()
    finally:
        connection.close()


def build_index(
    chunks: Iterable[Chunk],
    metadata: Mapping[str, object],
    path: str,
    vectors: Sequence[Sequence[float]] | None = None,
    obsolete: Mapping[int, Iterable[int]] | None = None,
) -> None:
    """Write ``chunks``, ``metadata`` and, if given, each chunk's vector to a new index at ``path``,
    replacing it atomically.

    ``vectors`` must hold one unit-length vector for each chunk, in the same order. An index built
    without them supports keyword search only. ``obsolete`` maps each obsolete RFC to the RFCs that
    obsolete it, and is recorded even when empty, so that the index says which RFCs are current.
    Raises :class:`~rfc_qa.errors.IndexBuildError` on failure, leaving any existing index unchanged
    and no temporary file behind.
    """
    chunks = list(chunks)
    if vectors is not None and len(vectors) != len(chunks):
        raise ValueError(f"Got {len(vectors)} vectors for {len(chunks)} chunks.")
    logger.info("Writing %d chunks to the index at %r", len(chunks), path)
    tmp_path: str | None = None
    try:
        tmp_fd, tmp_path = tempfile.mkstemp(
            dir=os.path.dirname(os.path.abspath(path)), prefix=".index.", suffix=".tmp"
        )
        os.close(tmp_fd)
        _write_index(tmp_path, chunks, metadata, vectors, obsolete or {})
        os.replace(tmp_path, path)
    except (OSError, sqlite3.Error) as exc:
        if tmp_path is not None and os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise IndexBuildError(f"Failed to build index {path!r}: {exc}") from exc


def _unreadable(action: str, path: str, exc: sqlite3.Error) -> IndexUnavailableError:
    return IndexUnavailableError(f"Failed to {action} index {path!r}: {exc}. Rebuild it with rfc-ingest.")


def _connect_read_only(path: str) -> sqlite3.Connection:
    """Open an existing index. SQLite would otherwise create an empty file at a missing path."""
    if not os.path.isfile(path):
        raise IndexUnavailableError(f"Index not found: {path!r}. Run rfc-ingest to build it.")
    uri = pathlib.Path(path).resolve().as_uri() + "?mode=ro"
    try:
        return sqlite3.connect(uri, uri=True)
    except sqlite3.Error as exc:
        raise _unreadable("open", path, exc) from exc


def read_metadata(path: str) -> dict[str, str]:
    """Return the index's build configuration as a dict.

    Raises :class:`~rfc_qa.errors.IndexUnavailableError` if the index is missing or can't be read.
    """
    connection = _connect_read_only(path)
    try:
        return dict(connection.execute("SELECT key, value FROM metadata"))
    except sqlite3.Error as exc:
        raise _unreadable("read", path, exc) from exc
    finally:
        connection.close()


def obsolete_rfcs(path: str) -> dict[int, frozenset[int]]:
    """Return each obsolete RFC in the index, mapped to the corpus RFCs that obsolete it.

    Raises :class:`~rfc_qa.errors.IndexUnavailableError` if the index is missing, can't be read, or
    was built before it recorded which RFCs are obsolete.
    """
    connection = _connect_read_only(path)
    try:
        has_status = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'obsolete_rfcs'"
        ).fetchone()
        if has_status is None:
            raise IndexUnavailableError(
                f"The index at {path!r} doesn't record which RFCs are obsolete, because it was built "
                "before status-aware ranking. Run rfc-ingest again to rebuild it."
            )
        rows = connection.execute("SELECT rfc, obsoleted_by FROM obsolete_rfcs").fetchall()
    except sqlite3.Error as exc:
        raise _unreadable("read", path, exc) from exc
    finally:
        connection.close()
    status: dict[int, set[int]] = {}
    for rfc, by in rows:
        status.setdefault(int(rfc), set()).add(int(by))
    return {rfc: frozenset(replacing) for rfc, replacing in status.items()}


def list_sections(path: str) -> set[tuple[int, str]]:
    """Return each ``(rfc_number, section_number)`` that has at least one chunk in the index.

    Raises :class:`~rfc_qa.errors.IndexUnavailableError` if the index is missing or can't be read.
    """
    connection = _connect_read_only(path)
    try:
        rows = connection.execute("SELECT DISTINCT rfc_number, section_number FROM chunks").fetchall()
    except sqlite3.Error as exc:
        raise _unreadable("read", path, exc) from exc
    finally:
        connection.close()
    return {(int(number), str(section)) for number, section in rows}


def list_rfcs(path: str) -> list[tuple[int, str, str]]:
    """Return ``(rfc_number, rfc_title, family)`` for each RFC with at least one chunk in the index,
    in ascending order of number.

    Raises :class:`~rfc_qa.errors.IndexUnavailableError` if the index is missing or can't be read.
    """
    connection = _connect_read_only(path)
    try:
        rows = connection.execute(
            "SELECT rfc_number, MIN(rfc_title), MIN(family) FROM chunks"
            " GROUP BY rfc_number ORDER BY rfc_number"
        ).fetchall()
    except sqlite3.Error as exc:
        raise _unreadable("read", path, exc) from exc
    finally:
        connection.close()
    return [(int(number), str(title), str(family)) for number, title, family in rows]


def read_section_texts(path: str) -> dict[tuple[int, str], str]:
    """Return each section's text, keyed by ``(rfc_number, section_number)``.

    A section split into several chunks gets their texts joined by newlines, in the order they were
    indexed. Raises :class:`~rfc_qa.errors.IndexUnavailableError` if the index is missing or can't be
    read.
    """
    connection = _connect_read_only(path)
    try:
        rows = connection.execute(
            "SELECT rfc_number, section_number, text FROM chunks ORDER BY id"
        ).fetchall()
    except sqlite3.Error as exc:
        raise _unreadable("read", path, exc) from exc
    finally:
        connection.close()
    parts: dict[tuple[int, str], list[str]] = {}
    for number, section, text in rows:
        parts.setdefault((int(number), str(section)), []).append(str(text))
    return {key: "\n".join(texts) for key, texts in parts.items()}


def read_chunks(path: str) -> list[Chunk]:
    """Return every chunk in the index, in the order they were indexed.

    Raises :class:`~rfc_qa.errors.IndexUnavailableError` if the index is missing or can't be read.
    """
    connection = _connect_read_only(path)
    try:
        rows = connection.execute(
            "SELECT chunk_id, rfc_number, rfc_title, family, section_number, section_title, text"
            " FROM chunks ORDER BY id"
        ).fetchall()
    except sqlite3.Error as exc:
        raise _unreadable("read", path, exc) from exc
    finally:
        connection.close()
    return [Chunk(*row) for row in rows]


def _to_match_expression(query_text: str) -> str:
    """Quote each token, so that user text can't be read as FTS query syntax."""
    tokens = re.findall(r"\w+", query_text)
    return " OR ".join(f'"{token}"' for token in tokens)


def search(path: str, query_text: str, limit: int = DEFAULT_LIMIT) -> list[SearchResult]:
    """Return up to ``limit`` chunks matching ``query_text``, best first.

    Returns an empty list when nothing matches. Raises :class:`~rfc_qa.errors.IndexUnavailableError`
    if the index is missing or can't be read.
    """
    connection = _connect_read_only(path)
    try:
        expression = _to_match_expression(query_text)
        results: list[SearchResult] = []
        if expression and limit > 0:
            rows = connection.execute(_SEARCH_SQL, (_TITLE_WEIGHT, _TEXT_WEIGHT, expression, limit))
            # bm25() is more negative for better matches.
            results = [SearchResult(Chunk(*row[:7]), -row[7]) for row in rows]
    except sqlite3.Error as exc:
        raise _unreadable("search", path, exc) from exc
    finally:
        connection.close()
    # The length, never the text: under rfc-serve it's a visitor's question.
    logger.debug(
        "Searched %r for %d characters (limit %d): %d results", path, len(query_text), limit, len(results)
    )
    return results


def _load_vector_extension(connection: sqlite3.Connection) -> None:
    try:
        connection.enable_load_extension(True)
        sqlite_vec.load(connection)
        connection.enable_load_extension(False)
    except (AttributeError, sqlite3.Error) as exc:
        raise IndexUnavailableError(
            "Vector search needs the sqlite-vec extension, which this Python's sqlite3 module "
            f"can't load: {exc}"
        ) from exc


def vector_search(path: str, vector: Sequence[float], limit: int) -> list[SearchResult]:
    """Return up to ``limit`` chunks whose vectors are most similar to ``vector``, best first.

    ``vector`` must be unit length, with as many dimensions as the index's vectors. Each result's score
    is the cosine similarity, and ties are broken by chunk ID. Raises
    :class:`~rfc_qa.errors.IndexUnavailableError` if the index is missing, can't be read, or has no
    vectors.
    """
    connection = _connect_read_only(path)
    try:
        has_vectors = connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'chunk_vectors'"
        ).fetchone()
        if has_vectors is None:
            raise no_vectors(path)
        _load_vector_extension(connection)
        results: list[SearchResult] = []
        if limit > 0:
            rows = connection.execute(_VECTOR_SEARCH_SQL, (sqlite_vec.serialize_float32(list(vector)), limit))
            results = [SearchResult(Chunk(*row[:7]), 1.0 - row[7]) for row in rows]
    except sqlite3.Error as exc:
        raise _unreadable("search", path, exc) from exc
    finally:
        connection.close()
    logger.debug("Searched %r by vector (limit %d): %d results", path, limit, len(results))
    return results


def no_vectors(path: str) -> IndexUnavailableError:
    """The error for an index built before vector search, which has no vectors."""
    return IndexUnavailableError(
        f"The index at {path!r} has no vectors, because it was built before vector search. "
        "Run rfc-ingest again to rebuild it."
    )


def excerpt(text: str) -> str:
    flattened = " ".join(text.split())
    if len(flattened) <= _EXCERPT_CHARS:
        return flattened
    return flattened[:_EXCERPT_CHARS].rstrip() + "..."
