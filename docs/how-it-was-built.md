# How this was built

[Back to README](../README.md)

I directed the development of this RFC question-answering system, built with AI coding assistants. I
defined the corpus and the evaluation criteria, hand-graded answers, reviewed every change, and used
benchmark results to decide what shipped: the retrieval method, the embedding model, the chunk size
and the answer model.

The AI assistants wrote the code, the tests and the OpenSpec proposals, designs, task lists and
specs:

- GitHub Copilot wrote the first two components, the RFC downloader and the query interface. I
  already used Copilot in my professional work.
- I then switched to Claude, Anthropic's AI model, in Claude Code, to gain experience with it. Claude
  wrote everything since, including `ARCHITECTURE.md`. It also proposed options and their
  trade-offs, ran the measurements the designs rely on, and pointed out problems it found along the
  way.

Directing the work meant deciding what was accepted:

- I set the goals, the scope and the order of the roadmap.
- I reviewed every proposal, design and task list before implementation started, and every resulting
  spec before it was archived, and asked for changes where they didn't match what I wanted.
- I reviewed every pull request and merged each one myself. Branch rules require a pull request for
  every change to `main`.

These decisions were mine, and they shaped the result:

- **A narrow input from the start.** The first RFC downloader specification accepted either an
  integer or a string such as `"RFC 9110"`, `"9110"`, `"0002"` or `"RFC2"`. Before any code was
  written, I narrowed it to one positive integer, the RFC number. That removed string parsing, prefix
  and zero handling from the design, and the number goes straight into the URL and the filename.
- **Never using a partial download.** I asked for the RFC downloader to check each download before
  keeping it and to write files atomically. It rejects an empty body, a body shorter than its
  `Content-Length`, or text that doesn't identify itself as the requested RFC. Then it writes to a
  temporary file and renames it into place. Ingestion reuses any RFC file already in the data directory, so an
  interrupted download never leaves a broken file to be indexed later.
- **The problem worth solving.** I scoped the corpus to HTTP, TLS and TCP, and chose status-aware
  retrieval as the goal, so that answers don't rely on RFCs that have been replaced. That's why the
  corpus deliberately includes obsolete RFCs alongside the ones that replaced them.
- **Building it by hand.** I chose to write the pipeline without a RAG framework, and to run
  open-weight models locally with Ollama, so that each part can be seen and understood.
- **Two entry points.** The split of the system into an offline ingestion step, `rfc-ingest`, and a
  query step, `rfc-query`, came out of my planning discussions with the agents. Separating them means
  the slow work of downloading, parsing and indexing RFCs happens once, and each question works from
  the finished index.
- **Challenging the database choice.** During planning I asked for SQLite to be weighed against
  ChromaDB, and whether the database should sit behind an interface that could be swapped later. The
  comparison was tested rather than assumed. Local Chroma had no BM25 ranking, so SQLite FTS5 stayed.
  Callers reach search through two functions, so the backend can change without touching them, and a
  formal interface waits until a second backend shows what shape it needs.
- **Values tied to the models and the corpus.** Early designs hard-coded values that were only true
  for the current LLM, embedding model and corpus. I judged that short-sighted, because changing any
  of them would mean refactoring. The design was changed so that those values follow what they depend
  on, in configuration. Chunk size comes from the embedding model's token limit and a
  characters-per-token ratio measured on this corpus, and the index records the settings that built
  it. The LLM's context window and answer length are set with the model, and a query that wouldn't
  fit is refused before the model is called.
- **How answers behave.** I decided that when the RFCs don't answer a question, the result is a
  successful "not found" answer, not an error. I chose short passage labels for citations after
  comparing the trade-offs. I also asked for slow first answers, while the model loads, to be flagged,
  so that they won't skew later performance measurements.
- **Compatibility after release.** I decided that error code values could be reused before the first
  release, and must be retired rather than reused after it.
- **The review process.** I asked for every change to go through a pull request, and decided that a
  change is archived on its branch before it merges, so that the code, spec and archive land as one
  commit. Early on, I merged a pull request before archiving its change. Rather than rely on
  remembering next time, I judged that the order should be enforced, and asked for a required check
  that fails until the change is archived, with a label for genuine exceptions.
- **ARCHITECTURE.md.** The idea of a definitive architecture document, and the method for producing
  it, were mine. The source code is the ground truth, not the plans. The file goes from a high-level
  overview down to the interfaces, and is generated once and then updated, with every claim checked
  against the code. I decided that updating it is part of each release, not an OpenSpec change,
  because it describes the code as released rather than proposing anything.
- **A pinned model.** I set the goal that one model, pinned in the skill, produces the file, and that
  a run refuses to go ahead on any other. Switching models should be a deliberate decision that gets
  a more thorough review. Claude Code skills can't yet refuse to run on the wrong model, so I asked
  for a small script to enforce it, with comments saying it can be removed once they can.
- **Reversing the pin.** After three releases I judged the process too heavy, and the pin
  impractical in the long term: model IDs change every few months, and each change meant a full
  regeneration and review. I decided to remove the script and the pin, and to have each change update
  `ARCHITECTURE.md` in its own pull request, like the other documents, so that the file stays close to
  the code and is reviewed with the code that changed it. The release step became a drift check, which
  any model can run. A rule adds a task for the file to every change, which says so when a change
  doesn't affect it, so that a forgotten update can't pass for one that wasn't needed.
- **Key decisions to revisit.** I asked for a table of key decisions, each with the assumption that
  could make it wrong, so that they can be reviewed as things change. Only I mark a decision as
  reviewed, and I reviewed and marked all 15 for v0.1.0.
- **The evaluation criteria.** A golden set of questions measures each choice. Each question is
  labeled with the RFC sections that answer it, and each answerable one lists the key facts a correct
  answer states. The set includes stale-citation traps and questions the corpus can't answer. I review
  every question, its labels, key facts and quotes, and wrote some of the questions myself. Each
  comparison fixes its candidates and the rule that decides it before anything is measured.
- **Hand grading.** I graded answers by hand for several runs: all 88 key facts of the v0.4.0
  baseline, all 259 when v0.4.0 was rescored on the 100-question set, and the 346 deciding facts of
  the answer model comparison. A hosted judge had to agree with my 259 grades to pass calibration, so
  the judge that now scores every run was checked against them.
- **The retrieval method.** Hybrid search, fusing keyword and vector rankings, had to beat vector
  search alone by a margin set beforehand. Its best setting fell 2 questions short, so vector search
  shipped as the default, and hybrid remains an option.
- **The embedding model.** `embeddinggemma`, with each passage's heading in its title field, passed
  an exact sign test against `nomic-embed-text`: it found an expected section in the first 5 passages
  for 60 of 80 questions, against 53 (p = 0.020). It fell for one more stale-citation trap, 2 of 16
  against 1, and I accepted that trade before it shipped.
- **The chunk size.** Five sizes from 880 to 2,640 characters were compared, each in its own index.
  880, tested first, found 2 questions that 1,760 missed and lost 6, which ended the test, so 1,760
  characters stayed.
- **The answer model.** Three hosted models, each vendor's small, fast tier from Anthropic, OpenAI
  and Google, were compared under a rule fixed beforehand: the one stating the most key facts wins if
  a sign test shows it beats the others, and otherwise the cheapest. Claude Haiku 5.5 stated 131 of
  274 facts, against 96 and 77, and I hand-graded the 346 deciding facts to confirm the judge's
  verdict. It is also the cheapest, and it replaced the local `llama3.2` as the default answer model,
  with Ollama kept to answer locally.

The record is public. The proposals and designs in [openspec/changes/archive/](../openspec/changes/archive/)
show each decision with its reasons and the alternatives that were rejected, and the
[pull requests](https://github.com/dwolaver/rfc-qa/pulls?q=is%3Apr) show the reviews.
