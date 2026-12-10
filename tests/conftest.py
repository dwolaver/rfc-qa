import json
import logging
import os
import re

import pytest

from rfc_qa import embedding, paths
from rfc_qa.embedding import EmbeddingService
from rfc_qa.retrieval.keyword_index import build_index
from tests.fake_ollama import DIMENSIONS, FAKE_DIGEST, FakeOllama, fake_vector

# The repository checkout that holds these tests. The package itself doesn't know about it.
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The real lookup, before the fixture below replaces it.
REAL_DEFAULT_DATA_DIR = paths.default_data_dir

# Variables the service reads. Cleared for every test so the developer's shell can't change results;
# a test that needs one sets it itself.
SERVICE_ENVIRONMENT = ("RFC_QA_CONFIG_DIR", "RFC_QA_DATA_DIR", "OLLAMA_BASE_URL")


@pytest.fixture(autouse=True)
def _clear_service_environment(monkeypatch):
    for name in SERVICE_ENVIRONMENT:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def isolated_default_data_dir(tmp_path_factory, monkeypatch):
    """Point the default data directory at a temporary one, so no test reads or writes the real one."""
    directory = str(tmp_path_factory.mktemp("default-data") / "rfc-qa")
    monkeypatch.setattr(paths, "default_data_dir", lambda: directory)
    return directory


# Where tests send embedding calls. The fake_ollama fixture answers them.
TEST_SERVICE = EmbeddingService("http://ollama.test:11434", 30)

# What an index built by build_vector_index records, as ingestion would record it.
VECTOR_METADATA = {
    "embedding_model_name": "nomic-embed-text",
    "embedding_model_digest": FAKE_DIGEST,
    "embedding_dimensions": DIMENSIONS,
    "embedding_max_tokens": 2048,
    "document_prefix": "search_document: ",
    "query_prefix": "search_query: ",
    "embedding_heading": "line",
    "chars_per_token": 1.6,
    "max_chunk_chars": 1760,
}


def build_vector_index(chunks, path, metadata=None, obsolete=None):
    """Build an index at ``path`` with the fake Ollama's vectors, as ingestion would, and return its path.

    ``metadata`` adds to or replaces :data:`VECTOR_METADATA`, and a value of ``None`` leaves a key out.
    ``obsolete`` maps each obsolete RFC to the RFCs that obsolete it.
    """
    chunks = list(chunks)
    vectors = [
        embedding.normalize(
            fake_vector(embedding.document_text(c, "search_document: ", embedding.HEADING_LINE))
        )
        for c in chunks
    ]
    recorded = {
        key: value for key, value in {**VECTOR_METADATA, **(metadata or {})}.items() if value is not None
    }
    build_index(chunks, recorded, str(path), vectors, obsolete)
    return str(path)


@pytest.fixture(autouse=True)
def fake_ollama(monkeypatch):
    """Answer every embedding call with the fake Ollama, so that no test needs Ollama or a model."""
    fake = FakeOllama()
    monkeypatch.setattr(embedding, "_get_json", fake.get_json)
    monkeypatch.setattr(embedding, "_post_json", fake.post_json)
    return fake


@pytest.fixture
def real_default_data_dir(monkeypatch):
    """Restore the real default lookup, for tests that only compare its paths and never write there."""
    monkeypatch.setattr(paths, "default_data_dir", REAL_DEFAULT_DATA_DIR)


@pytest.fixture(autouse=True)
def _restore_package_logger():
    """Undo any level, handler or propagation change a test or a command makes to the rfc_qa logger."""
    logger = logging.getLogger("rfc_qa")
    saved = (logger.level, list(logger.handlers), logger.propagate)
    yield
    logger.setLevel(saved[0])
    logger.handlers[:] = saved[1]
    logger.propagate = saved[2]


LOG_LINE = re.compile(r"(INFO|DEBUG|WARNING) rfc_qa(\.\w+)*: .+")


def split_stderr(err):
    """Split a command's stderr into its log-record levels and its other lines."""
    levels, other = [], []
    for line in err.splitlines():
        match = LOG_LINE.fullmatch(line)
        if match:
            levels.append(match.group(1))
        else:
            other.append(line)
    return levels, other


def _toml_value(value):
    """Write ``value`` as an inline TOML value: a string, boolean, number, list or inline table."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        # A JSON string is a valid TOML basic string for the values these tests use.
        return json.dumps(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_value(item) for item in value) + "]"
    if isinstance(value, dict):
        return (
            "{ "
            + ", ".join(f"{key} = {_toml_value(item)}" for key, item in value.items() if item is not None)
            + " }"
        )
    raise TypeError(f"Can't write {value!r} as TOML")


def write_toml(path, data):
    """Write ``data`` to ``path`` as TOML and return the path as a string.

    Each top-level key becomes ``key = <inline value>``, so a nested dict is an inline table. TOML has
    no null, so a ``None`` value is left out, which the loaders report the same way as a missing key.
    """
    lines = [f"{key} = {_toml_value(value)}" for key, value in data.items() if value is not None]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)
