"""The committed copy of the API's schema, which the web page's types are generated from, matches the
schema the server publishes with answers without the RFCs on, and the default schema is that copy
without their route."""

import json

from scripts import export_openapi


def test_the_committed_schema_copy_is_current():
    current = export_openapi.SCHEMA_COPY.read_text(encoding="utf-8")
    assert current == export_openapi.render_schema(), (
        f"web/openapi.json differs from the server's schema: run {export_openapi.COMMAND}, "
        "then npm run gen:api in web/"
    )


def test_the_copy_is_the_published_schema():
    from fastapi.testclient import TestClient

    from rfc_qa.api import create_app

    published = TestClient(create_app(memory_answers=1)).get("/openapi.json").json()
    assert json.loads(export_openapi.render_schema()) == published


def test_the_default_schema_is_the_copy_without_the_route():
    from fastapi.testclient import TestClient

    from rfc_qa.api import create_app

    copy = json.loads(export_openapi.SCHEMA_COPY.read_text(encoding="utf-8"))
    del copy["paths"]["/api/query/{query_id}/without-rfcs"]
    for name in ("MemoryAnswerBody", "MemoryErrorBody", "MemoryErrorDetail"):
        del copy["components"]["schemas"][name]
    assert TestClient(create_app()).get("/openapi.json").json() == copy


def test_check_passes_on_a_current_copy(capsys):
    assert export_openapi.main(["--check"]) == 0


def test_check_fails_on_a_stale_copy(tmp_path, monkeypatch, capsys):
    stale = tmp_path / "openapi.json"
    stale.write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(export_openapi, "SCHEMA_COPY", stale)
    monkeypatch.setattr(export_openapi, "REPO_ROOT", tmp_path)
    assert export_openapi.main(["--check"]) == 1
    assert export_openapi.COMMAND in capsys.readouterr().err
    assert stale.read_text(encoding="utf-8") == "{}\n"


def test_writing_is_stable(tmp_path, monkeypatch):
    target = tmp_path / "web" / "openapi.json"
    monkeypatch.setattr(export_openapi, "SCHEMA_COPY", target)
    monkeypatch.setattr(export_openapi, "REPO_ROOT", tmp_path)
    assert export_openapi.main([]) == 0
    first = target.read_bytes()
    assert export_openapi.main([]) == 0
    assert target.read_bytes() == first
    assert first.endswith(b"}\n")
