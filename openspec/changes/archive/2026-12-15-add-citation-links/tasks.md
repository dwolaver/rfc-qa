# Tasks

## 1. The library

- [x] 1.1 Add `citation_url(rfc_number, section_number)` to `src/rfc_qa/query.py` (design: "The RFC
  Editor's HTML page, by a rule"). Add tests of exact URLs in `tests/test_query.py` for:
  - `1`, `15.5.5`, `A` and `B.2`;
  - `abstract` and `security`, with no fragment;
  - an empty value, and values with a space, a quote, `#`, `<`, a trailing newline, a trailing dot
    and a non-ASCII digit, each giving the page with no fragment.

  Verify with `pytest tests/test_query.py`.
- [x] 1.2 Add the required `url` and `obsolete` fields to `Citation`, and fill them in `_answer`
  from `citation_url` and from `keyword_index.obsolete_rfcs`, read before `generate_answer` (design:
  "The index's status, read before the model is called"). Update the `_citation` helper in
  `tests/scripts/test_score_answers.py`. Add tests that:
  - an obsolete and a current citation are marked differently, in the order first cited;
  - an obsolete RFC that the question names is still marked;
  - two chunks of one section have one link;
  - a status read that fails after retrieval gives `INDEX_UNAVAILABLE` with the fake model not
    called;
  - the status is still right with `retriever.STATUS_AWARE` off;
  - the messages and schema the fake model receives hold no link or mark;
  - a run file written by answer scoring holds both fields.

  Verify with `pytest tests/test_query.py tests/scripts/test_score_answers.py` and `mypy`.
- [x] 1.3 In `docs/library.md`, describe a citation's fields under "Asking a question", saying that
  `obsolete` is the corpus's view and that a link may open at the top of the document. Verify with
  `pytest tests/test_docs.py`.

## 2. The command

- [x] 2.1 In `_print_success`, end an obsolete source's line with ` [obsolete]` and print each link
  on the line below, indented four spaces. Test the exact lines for an obsolete and a current
  source, and that a not-found answer prints neither. Verify with `pytest tests/test_query.py`.
- [x] 2.2 Update the sample output in `README.md` and `docs/usage.md`, and explain the mark in
  `docs/usage.md`. The usage sample's RFC 7231 and RFC 2616 sources are both obsolete. Verify with
  `pytest tests/test_docs.py`, and compare the samples' format with the output of task 4.1.

## 3. The API

- [x] 3.1 Add `url: str` and `obsolete: bool` to `CitationBody` and copy them in `answer_response`.
  In `tests/test_api.py`:
  - extend the exact body in `test_answered_question_matches_the_query_interface`;
  - add an answer citing an obsolete and a current RFC;
  - check that the OpenAPI schema requires both fields, with their types.

  Verify with `pytest tests/test_api.py`.
- [x] 3.2 In `docs/api.md`, add both fields to the example and describe them: where a link opens,
  the early RFCs whose sections lack anchors, and that `obsolete` is the corpus's view. Verify with
  `pytest tests/test_docs.py`.

## 4. Integration and project records

- [x] 4.1 Check on the real index, with no paid call: run `query()` and `_print_success` with a fake
  `answer_model` that cites all five passages, for a question naming RFC 2616, one naming RFC 1122
  and one naming no RFC. Check the marks against the index, and open one link of each kind: a
  section, an appendix, an abstract and an RFC 1122 section. Report the output to the owner. A real
  answer is a paid call, so make one only with the owner's approval at the time.

  As done: each link was fetched over HTTP and its fragment looked up in the page returned. The
  owner then opened two in a browser, RFC 9110 section 15.5.5 and RFC 1122 section 4.2.3.2, and
  confirmed that the first lands on its section and the second at the top of the document.
- [x] 4.2 In `docs/roadmap.md`, mark step 5's change 2 complete, update the opening paragraph, and
  take "whether citations link to the RFC text" out of the first page's scope decision, which this
  change settles. Leave how the page shows a stale source to step 6. Verify with
  `pytest tests/test_docs.py`.
- [x] 4.3 Add the changelog entries under `[Unreleased]`: under Added, each citation's link and
  obsolete mark in the library, the API and run files; under Changed, `rfc-query`'s two-line sources
  and that constructing a `Citation` needs the two fields. Verify with `pytest tests/test_docs.py`.
- [x] 4.4 Update `ARCHITECTURE.md` following sections 4 and 5 of the update-architecture skill:
  - the query workflow's status read before the model, and the command's output;
  - `Citation`, `citation_url` and `CitationBody`, which no longer has five fields;
  - a key decision with status `New` and Last reviewed `-`, linking this change's design: links
    follow a rule and aren't stored, and the mark is the index's corpus-only status. Its assumptions
    are the RFC Editor's paths and anchors, and that the corpus holds each member's replacement.

  Leave the check line unchanged. Verify every name the edits add against the code, and run
  `pytest tests/test_docs.py`.
- [x] 4.5 Run `RFC_QA_INSTALL_TESTS=1 pytest`, `pre-commit run --all-files` and `openspec validate
  add-citation-links --strict`, and check that no changed file names a home directory. Verify that
  all pass.

## Workflow follow-up

- Work on the branch `add-citation-links`. Open a pull request. The `test`, `quality` and `secrets`
  checks must pass, and `archive-check` is expected to fail until the archive.
- After apply, the repository owner reviews the code and CI runs on the pull request. Any changes
  are made in this change, before the archive.
- Archive the change on the same branch as the last step, which makes the change complete. The
  archive syncs the delta specs: `answer-generation`, `query-interface` and `http-api`. In the same
  commit, it repoints ARCHITECTURE.md's link to this change's design to the archived design.
- The repository owner then merges as long as CI still passes, so the code, spec and archive land as
  one commit on `main`.
