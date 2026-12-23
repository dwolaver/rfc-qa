# Roadmap

[Back to README](../README.md)

Basic CI, the walking skeleton, the golden set, the move to vector search and step 4 are complete,
so a question gets a cited answer from vector search with status-aware ranking and Claude Haiku 5.5,
and [the v0.5.0 baseline](baselines.md#v050) records how well it does. Steps 5 and 6 are complete
too, released as v0.6.0: the HTTP API, citations a page can use, an answer without the RFCs, which
ships switched off, for information, and a web page, "RFC Answer Service", served by
`rfc-serve --web-dir`, that says which RFCs it answers from and shows each answer with its linked
sources. Step 7 is complete, released as v0.7.0: one private Docker image holding the page, the API,
the index with the RFCs it was built from, and Ollama with the embedding model, which scores the
golden set as the v0.5.0 baseline does. The steps below improve and measure it, deploy it to two
cloud providers with a public link in this project's README, and end with an MCP server that uses
it.

```
 [0] Basic CI (complete)
  |
 [1] Walking skeleton: parse + chunk + keyword search + LLM + citations (complete)
  |
 [2] Small golden question set, including stale-citation traps (complete)
  |
 [3] Embeddings / hybrid search, then status-aware retrieval (complete)
  |
 [4] Larger golden set, cloud LLM choice, abstention and grounding (complete)
  |
 [5] HTTP API, with minimal observability (complete)  --+
  |                                                     |
 [6] Web UI (complete)                                  |
  |                                                     |
 [7] Docker (complete)                                  |
  |                                                     |  Deep evaluation, from the
 [8] Cloud + CD                                         |  end of step 4 onward
  |                                                     |
 [9] Observability                                      |
  |                                                     |
[10] MCP server                                       --+
```

The golden set comes early so that each retrieval change can be measured against it. Deep
evaluation starts at the end of step 4 and continues from then on. By then the larger golden set and
the tuned model give it something stable to measure, and it keeps measuring as the system is served
and deployed.

## Step 3: embeddings, hybrid search and status-aware retrieval

Step 3 is six changes, each measured against the golden set, and each changing one thing:

1. **Compare embedding models** (complete). A script scores embedding models, and their hybrid with
   keyword search, on the golden set. It chose `nomic-embed-text`, with its task prefixes and each
   chunk's section heading, and `sqlite-vec` to keep the vectors in the index. The
   [comparison](evaluation.md#comparing-embedding-models) explains how to run it again.
2. **A shared retrieval entry point** (complete) for `query()` and both scoring scripts, so the
   scripts measure what a query runs. Its scores reproduced the v0.3.0 baseline.
3. **Embeddings at ingestion and vector search** (complete). `rfc-ingest` embeds each chunk with
   `nomic-embed-text`, which makes Ollama a requirement for ingestion, and queries rank by vector
   similarity. Tests and CI use fake embeddings.
4. **Hybrid search** (complete), fusing vector and keyword rankings. Of four settings fixed in
   advance, the best, k = 10 and w = 2, reached hit@5 23/33 against vector search's 22/33, short of
   the 3-question margin the rule asked for. So vector search stays the default, and hybrid search
   is available as `--method hybrid`. The [result](evaluation.md#hybrid-search) explains how to run
   it again.
5. **Status-aware ranking** (complete). `rfc-ingest` records which RFCs are obsolete from their
   `Obsoletes:` headers, and retrieval moves passages from obsolete RFCs below current ones unless the
   question names the RFC. It was judged on a new measure, stale exposure: the trap questions with an
   obsolete passage among the five sent. Under a rule fixed in advance, exposure fell from 9/9 to 2/9,
   hit@5 rose from 22/33 to 25/33 and `version-specific` hit@5 held at 7/8, so it is on by default.
   The [result](evaluation.md#status-aware-ranking) explains how to run it again.
6. **A release and its baseline** (complete). [The v0.4.0 baseline](baselines.md#v040) compares
   step 3's result with v0.3.0's. Retrieval, citations and abstention improved: hit@5 rose from
   17/33 to 25/33, answers citing an expected section from 15/33 to 22/33, and out-of-corpus
   questions declined from 1/7 to 5/7, while no answer cites one of its question's labelled obsolete
   sections, against 4/9. Correctness, from the owner's hand grades of all 88 key facts, didn't
   improve: 2/33 answers state every key fact, against 4/33, a difference this set can't tell from
   noise.

## Step 4: golden set, cloud model, abstention and grounding

Step 4 comes before the HTTP API, so the API serves answers that have been measured on a larger set,
from the model it will run, and that decline when the passages don't support them. Its changes are
in this order, because each depends on the ones before it:

1. **Grow the golden set** (complete). The set grew from 40 questions to 100: 16 of each answerable
   kind, including a new `partial` kind whose gap the answer should say the RFCs don't cover, and 20
   out-of-corpus questions. With about 8 questions of each kind, a difference of one or two was
   noise, and 7 out-of-corpus questions were too few to measure abstention. This comes first because
   every later change in the step is measured on the larger set.
   [v0.4.0, rescored on 100 questions](baselines.md#v040-rescored-on-100-questions) is the starting
   point: hit@5 53/80, 44/80 answers citing an expected section, 14/20 out-of-corpus questions
   declined, and 51 of 259 facts stated. No partial answer says what the RFCs don't cover.
2. **Repeat the embeddings comparison** (complete) on the larger set, to confirm `nomic-embed-text`
   or replace it, and measure hybrid search again against vector search alone. It depended on
   change 1, because on the old set the models, and the two methods, differed by about as much as the
   noise. A challenger now has to beat the current choice by more than the noise of the questions the
   two disagree on, with [a test](evaluation.md#telling-a-difference-from-noise) fixed beforehand.
   [`nomic-embed-text` stays](evaluation.md#measured-again-on-80-questions): `embeddinggemma` came
   closest, 2 questions short. [Vector search stays the default](evaluation.md#the-grid-on-80-questions):
   the best hybrid setting is 1 question ahead of it, where the test needs 6. Neither rule passed, so
   nothing switched. Change 3 tests the candidates it left out.
3. **Test more embedding candidates** (complete), as queries run, with status-aware ranking on.
   [`embeddinggemma` with each chunk's heading in its title field passes](evaluation.md#testing-more-candidates),
   and the owner accepted its guardrail. It finds 8 questions in the first 5 that `nomic-embed-text`
   doesn't and loses 1 (hit@5 60/80 against 53/80, p = 0.020), though its trap rate is 2/16 against
   1/16.
   - The test is now [an exact sign test](evaluation.md#telling-a-difference-from-noise), with three
     candidates tested in a fixed order and the rest measured for information.
   - `embeddinggemma-2:270m`, second, failed, so the fusion of `nomic-embed-text` and
     `embeddinggemma` wasn't tested.
   - Change 4 switches the index to it.
4. **Switch the index to `embeddinggemma`** (complete), with each chunk's heading in its prompt's
   title field, as change 3 measured it. Ingestion has a new `embedding_model.heading` setting,
   `line` or `title`, and the index was rebuilt with the same chunks.
   [The rebuilt index reproduces the comparison](evaluation.md#switching-to-embeddinggemma) rank
   for rank: hit@5 60/80, MRR 0.52, trap rate 2/16. In one `llama3.2` answer run, 52/80 answers cite
   an expected section, against 44/80 in the v0.4.0 rescore, but only 9/20 out-of-corpus questions
   are declined, against 14/20. Change 9 tunes abstention, on the model change 7 chose and change 8
   switches to.
5. **Choose the chunk size** (complete), comparing five sizes from 880 to 2,640 characters, each in
   its own index, with the exact sign test in a fixed order. [1,760 characters
   stays](evaluation.md#five-sizes-on-80-questions): 880, tested first, found 2 questions in the
   first 5 that 1,760 missed and lost 6 (p = 0.96), which ended the test before 2,640.
   - Counting every chunk with each model's tokenizer showed that the longest chunk is 1,166
     `embeddinggemma` tokens, in RFC 7541's Huffman code table, about twice the figure reported
     before.
   - Each model now has its own characters-per-token ratio, measured at all five sizes: 1.4 for
     `embeddinggemma` in `ingest.toml`, and 1.9 for `llama3.2` in `query.toml`, which the prompt
     budget uses. `max_chunk_chars` sets the chunk size directly.
   - One `llama3.2` answer run for each tested size moved within the run-to-run noise. Overlap and
     section merging are left for later.
6. **Calibrate a hosted judge** (complete), so that change 7 can score every candidate's answers
   with one judge that has passed. No local judge had passed. The judge comes from a fourth family,
   so it never grades its own vendor, and it is called directly, as its vendor ships it. Each judge
   had to pass twice on the v0.4.0 rescore's 259 hand-graded facts, with the same reported version.
   [Mistral's `mistral-large-4-0` passed](evaluation.md#calibration-results), first of three in a
   fixed order: agreement 224/259 and 227/259, contradiction recall 21/24 in both runs. It is now the
   default judge. 23 of the 259 verdicts changed between its two runs.
7. **Compare the cloud models** (complete): a hosted API. A GPU node is ruled out by cost, and a
   small CPU model was dropped by choice, not measured. Three candidates, each vendor's small, fast
   tier at its lowest reasoning setting, were called through their vendor's own SDK, so what was
   measured is what would be served. A rule fixed beforehand picked the candidate stating the most
   facts if a two-sided exact sign test showed it beats the others, and otherwise the cheapest.
   [Anthropic's Claude Haiku 5.5 wins on quality](evaluation.md#choosing-claude-haiku-55): 131 of 274
   facts stated, against 96 for `gpt-5.4-mini` and 77 for `gemini-3.5-flash-lite` (p = 0.0005 and
   p < 0.0001). The owner's hand grades of the deciding questions confirmed it. It is also the
   cheapest, at about $0.0003 a question, and it declined all 20 out-of-corpus questions. It
   depended on change 1, so the choice was measured on the larger set; on change 5, because the
   chunk size sets how long each prompt is, which sets the cost; and on change 6, whose judge scored
   every candidate.
8. **Switch the package to Claude Haiku 5.5** (complete), so that `query()` answers with it in
   place of `llama3.2`. Its backend moved into the package behind `llm.provider` in `query.toml`,
   `anthropic` by default, with `ollama` kept to answer locally. The Anthropic SDK is a dependency,
   and the model ID is its own pin, since Anthropic offers no dated version of it.
   - The key is read only from `ANTHROPIC_API_KEY`. The SDK's two retries handle a busy API, and a
     declined answer fails as an invalid response.
   - Its prompt budget isn't measured: `llm.anthropic.chars_per_token = 1.0` bounds every token at
     one character or more, and `max_prompt_tokens = 100000` keeps each prompt within the model's
     lower price tier. Five passages come to about 10,000 tokens.
   - It works from any cloud through Anthropic's own API. [Step 8](#step-8-cloud--cd)
     decided not to serve it through Bedrock or Vertex.
   - A default scoring run through the package matched change 7's request question for question
     and [stated 147 of 274 facts](evaluation.md#choosing-claude-haiku-55), against 131, with all 20
     out-of-corpus questions declined and no errors. 63 of the 100 answers differed from change 7's,
     so a single run of Haiku is one sample of a noticeably varying result.
   - It depended on change 7, which chose it.
9. **Answering partly answered questions** (complete), so that a question the passages answer only
   in part gets an answer to that part, saying which part they don't answer, instead of not found.
   It was planned as abstention and grounding, but Haiku 5.5 already declined all 20 out-of-corpus
   questions in every run, against 1 of 7 for `llama3.2` in the v0.3.0 baseline. What was left was
   the partly answered question, which the old prompt declined whenever the missing part was its
   main point.
   - One prompt wording, fixed beforehand, was tested with three runs per setting against a bar
     rather than a significance test, because Haiku's answers vary from run to run.
   - [It passed](evaluation.md#partly-answered-questions): with the owner's hand grades, 14 of 16
     `partial` questions state their gap, against 10, with no losses. Every run declined all 20
     out-of-corpus questions, and key facts stated didn't fall (6 questions more, 6 fewer).
   - Only the prompt changed. The part the passages don't answer is said in the answer's prose, not
     in a field of the response.
   - The grounding check is left to deep evaluation.
   - It depended on change 8, because whether a model abstains depends on the model, so it was
     tuned on the one that serves answers.
10. **A release and its baseline** (complete). [The v0.5.0 baseline](baselines.md#v050) made three
    answer runs, since Haiku's answers vary, and reports their medians, with correctness from
    `mistral-large-4-0` and the owner's hand check of every verdict it graded contradicted. On the
    78 answerable questions both golden sets share, it compares with the v0.4.0 rescore:
    - hit@5 59/78 against 52/78, and 58/78 answers citing an expected section against 43/78;
    - 20/20 out-of-corpus questions declined against 14/20, and every partial question answered
      states its gap, against none;
    - 25/78 answers state every key fact against 2/78, and 65% of facts are stated against 20%, by
      the judge rather than by hand.

    The hand check kept 1 of the judge's 11 contradicted verdicts. It depends on changes 1 to 9, and
    it is where deep evaluation starts.

## Step 5: HTTP API

Step 5 serves the measured system over HTTP, with a minimal slice of observability. The web UI is
its first client, so its responses are shaped for a browser: an answer a page can render, citations
it can link to, and abstaining as a normal answer rather than an error. Its changes are in this
order, because each depends on the ones before it:

1. **The API around `query()`** (complete). `rfc-serve`, in the `api` extra, answers
   `POST /api/query` with `query()` unchanged, and [The HTTP API](api.md) describes it. A declined
   question is an answer, and an error is a status, a code and a fixed message, with the detail
   only in the request log. Every request has an ID, every question a deadline, and at most a set
   number of questions are worked on at once, so a hung dependency can't stop the server from
   answering. It comes first because the other two changes add to it.
2. **Citations a page can use** (complete). Each citation has a link to the RFC's text and whether
   the RFC is obsolete, in the library, `rfc-query` and the API, so a page can link a source and mark
   a stale one. A link opens at the cited section where the RFC Editor's page has an anchor for it,
   and otherwise at the top of the document. Obsolete means that another RFC in the corpus replaces
   it. What the model is sent didn't change, so the v0.5.0 baseline still describes the answers.
3. **The answer without the RFCs, on a click** (complete). A visitor who has a found answer can ask
   to see the configured model answer the same question from memory alone, with no system prompt and
   no passages. It ships switched off, for information: `rfc-serve --memory-answers N` turns it on
   for at most N calls in one run of the server, and nothing grades what it says. The request names
   the earlier answer by its ID, never the question's text, and the server remembers recent IDs for
   a limited time. The ID and the limit narrow this path but don't prevent open chat on the owner's
   bill, since a question that mixes an RFC topic with another request can get a found answer.
   [Step 6](#step-6-web-ui) decided to show it on the page, labelled. It depends on change 1's IDs.

## Step 6: Web UI

Step 6 gives the API a page, a single-page application in React with TypeScript, built with Vite,
in `web/`. It is deliberately simple, to be enhanced later. Its changes are in this order, because
each depends on the ones before it:

1. **The page** (complete). A question box with four example questions from the golden set, the
   answer as text, its sources as links with an obsolete RFC marked, a declined answer shown as an
   answer, and each error's message with its request ID. [The web page](web.md) describes it.
   - **Served by the API.** `rfc-serve --web-dir web/dist` serves the built page at `/`, beside the
     API on one origin, so it needs no CORS. The page isn't in the Python wheel, so installing the
     package never needs Node; step 7's image builds it with Node and points the flag at it.
   - **Its toolchain:** Node 26, the active LTS line, pinned in `web/.nvmrc`; npm with exact
     versions and a lockfile; ESLint, Prettier, TypeScript and Vitest. Its checks are two CI jobs of
     their own, `web-quality` and `web-test`. Browser end-to-end tests are left for later, when
     there's an image to run them against. Step 7's browser test is the first.
   - **Its API types** are generated from a committed copy of the server's schema, and checks fail
     when either falls behind, so the page can't drift from the API unnoticed.
   - **Its versions:** the page has none of its own. It's released with the package, and
     CHANGELOG.md covers both.
2. **The answer without the RFCs on the page** (complete). A found answer gets a button that shows
   the same model's answer from memory alone, labelled as unchecked and shown as plain text, with any
   Markdown left as written. [The web page](web.md) describes it. The API says when one is
   available, through a new field in each answer, `without_rfcs_url`: the path to ask, or `null`
   when the server runs without `--memory-answers` or the answer wasn't found. It doesn't reflect
   the limit, since an answer already made is returned again at no cost. The route stays off by
   default, and its real spending cap is one of step 8's guardrails.
3. **The corpus and the page's name** (complete). A visitor couldn't tell which RFCs "the indexed
   RFCs" were, so the page now says, under the intro: "Answers come from 59 RFCs on HTTP, TCP and
   TLS.", with a closed "Which RFCs?" list by family, each RFC linked and an obsolete one naming its
   replacements. It reads the list from a new route, `GET /api/corpus`, which reads the index the
   server uses on each request and calls no model. The page is now called "RFC Answer Service"; the
   project, the package and the commands keep the name rfc-qa.
4. **A release**, v0.6.0 (complete). It records no baseline of its own: steps 5 and 6 changed
   neither retrieval, chunking nor the answer model or its prompt, so
   [the v0.5.0 baseline](baselines.md#v050) still stands.

## Step 7: Docker

Step 7 puts the page, the API and everything a question needs, apart from Anthropic, in one image.
It was scoped on 2026-12-16:

- **One private image:** the page built with Node, the package at locked versions, the index with
  the RFCs it was built from, and Ollama, for the CPU only, with `embeddinggemma`'s weights. It's
  private because it holds the RFCs' text. Privacy doesn't settle the weights' terms, the Gemma
  Terms of Use, which the project follows as a hosted service. The Dockerfile and the site are
  public. Letting others pull the image isn't a goal.
- **The index is built before the image,** where there's a GPU, and copied in. The build fails
  unless the weights' digest is the one the index records. Queries embed on the CPU, and nothing is
  downloaded when the container runs.
- **Its defaults:** `linux/amd64` only; a user other than root; the key passed only when the
  container runs; Ollama reachable only inside the container; the model loaded before serving and
  kept loaded; the container stops if either process dies; `/healthz` for liveness and `/readyz`
  for readiness; port 8000 published on `127.0.0.1` until step 8's guardrails exist; no local
  answer model; and answers without the RFCs off.

Its changes are in this order, because each depends on the ones before it:

1. **Pin the runtime dependencies** (complete): every package the server needs, at an exact
   version in `requirements.txt`, so that the image runs what the tests ran.
2. **The image** (complete), starting with proof that Ollama works without its GPU libraries. CI
   builds it with an index of the test fixtures, runs it with no internet beside a fake Anthropic,
   and never publishes, uploads or caches it.
3. **One browser test** (complete) against that image: a visitor asks a question and sees a linked
   source. It runs in Chromium from a pinned Playwright image, on the image test's network with no
   internet.
4. **Credit the RFCs** (complete): the image ships each RFC its index holds, whole and unmodified
   with its copyright notice and authors, checked against committed hashes. The page credits the
   IETF, and the repository lists the notices of the RFCs its fixtures and golden set quote.
5. **A release,** v0.7.0 (complete), with the golden set's retrieval scored inside an image built
   with the real index on the owner's machine, with no network. It matched
   [the v0.5.0 baseline](baselines.md#v050): hit@1 31/80, hit@5 61/80, MRR 0.53, stale exposure
   0/16 and trap rate 1/16. Two questions moved by one rank outside the first five, as the CPU
   embeds a question slightly differently from the GPU. That image isn't pushed to any registry.

## Step 8: Cloud + CD

Step 8 deploys step 7's image and puts a public link in this project's README. It was scoped on
2026-12-17:

- **Two providers.** Google Cloud Run serves the public link, at its `run.app` address. Azure
  Container Apps is a proof that the system runs there: CD deploys each release to it, asks one
  question and tears it down. It's never public, and its failure doesn't block the public deploy.
  There's no AWS, no Arm build, and no Bedrock or Vertex: answers come from Anthropic's own API,
  as measured.
- **The US and Canada.** The app answers questions from visitors in the US, territories excluded,
  and in Canada, where the intended audience is, and refuses an address it can't place. More places
  can be added to the list later. The page and the list of RFCs are readable everywhere. The
  check is off by default, and the public deploy turns it on.
- **The budget:** $5 a month for public questions, and about $17 in a bad month overall, besides
  a cap's lag and small uncapped items.
- **The guardrails:** the public key's workspace has that $5 limit and 10 requests a minute; each
  visitor gets 5 questions a minute and 30 a day; Cloud Run has one instance and a $10 spend cap;
  the two test keys have $1 a month each; credit is prepaid $10 at a time, with no auto-reload.
  Answers without the RFCs stay off.
- **Alerts and abuse:** before the link is public, the public key's workspace emails the owner at
  $2 and $4, and Cloud Run's cap at 50%, 80% and 100%. On abuse, the owner disables the public
  key, which stops answers and leaves the page up, or sets the service's ingress to internal, which
  takes it all offline. The runbook gives both.
- **The server in public:** the SDK's wait between tries is capped at 8 seconds, the request log
  keeps a question's length only, `/docs` and `/redoc` are off, and the health checks are `/health`
  and `/ready`, paths that don't end in `z`. Cloud Run's 10 seconds to stop are accepted, and Azure
  is given 45.
- **Terms:** all 59 RFCs stay, and the owner accepts the small risk of RFC 793, which carries no
  notice. The image, the index and the RFC files go only to registries and buckets in the owner's
  accounts, readable only by the owner, the deploy workflow, the runtimes and the providers'
  service agents for those registries and runtimes, as [Docker](docker.md) says. Nobody else is
  given the image until the source of its GPL and LGPL parts can be given with it.
  A short terms page makes Gemma's use restrictions binding on visitors and links its terms and
  policy. It says that a language model writes the answers and that they must be checked, that
  questions are answered in the US and Canada only and what is logged, and that access may be
  limited or withdrawn for abuse. It credits the country data.
- **CD:** a release tag deploys, through an approved environment, with OIDC and no stored cloud
  credential. The index comes from a private bucket, checked by hash. One build is copied by
  digest. A private smoke service answers a question before the public service changes. Cloud Run
  comes first, in change 6, and the Azure proof joins the same workflow in change 7.
- **The end:** 2027-12-31, or earlier if Claude Haiku 5.5 is retired first, which can be from
  2027-10-07. The service then ends rather than moving to a model that hasn't been measured.

Its changes are in this order, because each depends on the ones before it:

1. **Harden the server:** the capped wait, the log, `/docs` and the health paths. Done.
2. **Settle the terms:** the decision on the RFCs, what private means, and the notices of what's
   compiled in. The review found Ollama's Go notices nearly complete, and gaps in the Rust in two
   Python packages, CPython, `mongo-driver` and source files' headers, which the image now fills as
   far as that recorded review went. It also dropped Ollama's `libgomp`. Done.
3. **The first private deploy,** by hand. Before anything is pushed or uploaded, it checks every
   read grant on each registry and bucket, inherited ones included. The deploy is to learn what the
   platform really does: the visitor's address, that `/health` and `/ready` reach the container from a probe and from outside, the CPU,
   the cold start, and work after a timeout, a paid retry included, with CPU given only during
   requests. Change 1 also left it to measure a hung or trickling model call, and whether that
   needs a hard deadline, and the wait Anthropic really asks for at 10 requests a minute, if the
   deploy meets one. Done, with the fixture image in a project of its own, and
   [the Cloud Run guide](cloud-run.md) gives what it found:
   - **The address:** Cloud Run appends the visitor's address as the last entry of
     `X-Forwarded-For` and `Forwarded`, and only that entry can be trusted. Change 5 relies on it.
   - **The health paths:** the startup check on `/health` works, and both `/health` and `/ready`
     reach the container from outside.
   - **Work after a 504:** an idle instance keeps working, and a hung call freed its slot after
     182 s. A trickling reply held it for 624 s, so change 4 was added.
   - **The cold start:** 38 to 53 s from an idle service to an answer, most of it in the first
     readiness check, so a visitor's first question after 15 quiet minutes may time out. Startup
     CPU boost didn't help, and is off. Ollama gets 3 threads at 2 vCPU, and uses under 0.8 GiB.
   - **Idle cost:** none. Nothing probes an idle instance, and an idle hour billed 2 s.
   - **The request log:** Cloud Run logs every visitor's address and user agent, which the server
     can't turn off, and keeps them 30 days. The terms page in change 8 says so.
   - **The spend cap:** the console shows no launch stage. Free usage seems to count toward it.
     Set below the month's spend, it stopped the service about 5 minutes later, and every visitor
     got Google's bare 503 page until the cap was lifted, about 6 minutes after the owner asked.
     Usage that only reached the cap stopped nothing for 20 minutes, since billing data lags.
   - **Anthropic's wait:** no call met a 429.
4. **A hard deadline on a model call.** Change 3 found that a reply from Anthropic that trickles
   holds a question's slot for as long as it trickles, because the SDK's timeout limits each wait
   on the connection, not the call. On Cloud Run, with the instance idle, a reply trickled over
   600 s held its slot for 624 s, past the 436 s bound the server states. The fix bounds the whole
   call, so that every slot is freed within a known time before the link is public. Done:
   `llm.anthropic.deadline_seconds`, 30 s, covers every try and wait, each try's timeout is 15 s,
   and the bound is 270 s. Ollama's calls keep their timeouts, as the public service answers
   through Anthropic.
5. **Guard the link:** the check of where a visitor is and the visitor limits, on the address
   change 3 found, and the alerts. Done: `rfc-serve` takes the address from the last entry of a
   single `X-Forwarded-For` header with `--behind-proxy`, answers only the US and Canada with
   `--region-list`, from a list built from DB-IP's free country database and committed to the
   repository, and limits each visitor with `--visitor-limits`. The image's `RFC_QA_PUBLIC=1` turns
   all three on, and `/ready` reports them. The public key's workspace has its $5 limit, 10 requests
   a minute and emails at $2 and $4. It was proven in tests, then on Cloud Run by change 6.
6. **CD to Cloud Run,** proven with a prerelease tag. A `v*` tag on `main`, approved in the
   `release` environment, deploys through Workload Identity Federation, with no stored credential.
   The index and its RFCs come from a private bucket in a project of its own, and the image is built
   on GitHub's runner. A smoke service, with the guards off and the smoke key, must answer with a
   citation first. The public service then gets `RFC_QA_PUBLIC=1` and its own key, and each new
   revision is checked with no traffic before it serves. Every check that doesn't depend on where
   the caller is runs on the runner, in every deploy: `/ready`'s `guards` are all true, and a forged
   leading entry changes nothing, in one `X-Forwarded-For` header or in two. GitHub doesn't
   promise where its runners are, so the checks that do depend on it run from the owner's US
   address, when the deploy is proven and at each release: a question is answered, and the sixth in
   a minute gets 429. The change checks every read grant, inherited ones included, on the registry
   and the bucket. It merges before it's archived, as a deploy can only be proven after merge.
   Done: proven with `v0.8.0-rc.1` to `rc.3`, which found that Cloud Run passes two
   `X-Forwarded-For` headers on as one, and showed that a deploy stops when the service is shut
   down.
7. **The Azure proof:** CD also deploys each release to Azure Container Apps, asks one question and
   tears it all down. It's never public, and its failure doesn't block the public deploy. It was
   split from change 6 so that each stays small enough to review.
8. **Prepare to go public:** the terms page, a recorded demo that outlives the link, and the
   runbook for abuse and teardown.
9. **A release,** v0.8.0, deployed by CD. It checks again whether TLP 6.0, the IETF's draft terms,
   is final and still applies only to later documents. Once its guardrails are proven there,
   public access is opened and the link goes in the README.

## Steps 9 and 10: observability, then an MCP server

These steps watch the service, then open it to MCP clients:

- **Step 9, Observability**, the rest of it, beyond step 5's minimal slice. Step 8's emails warn
  of spending, but `/ready` still reports ready when the budget is spent or the key is disabled,
  so step 9's monitoring has to show that the service can't answer.
- **Step 10, MCP server**, a Model Context Protocol server that uses the RFC QA service, so that
  AI assistants and other MCP clients can get cited answers from the RFCs.

## Decisions for later

Each of these is decided by the step it names, so that none is forgotten:

- **When the answer prompt next changes, or a run shows rejected partial answers: citations for
  partial answers.** The rule for partly answered questions doesn't ask the model to cite the
  passages it used, while `generate_answer` rejects a found answer with no valid citation. Haiku
  cites them anyway, so change 9 shipped the wording it tested. The fix is to ask for citations in
  every found answer, for example as a rule of its own, measured with the next prompt change.
- **Later: Markdown in answers.** Answers without the RFCs usually come as Markdown, and the page
  shows its symbols as written, such as `##`, `**` and `-`. Rendering it would apply to both answers
  at once, so the unchecked answer never looks more finished than the checked one, and would keep
  HTML switched off, as the answers come from a language model.
- **Later: overlap between chunks.** Chunks split with no overlap, so a passage that crosses a split
  is cut in two. Overlap would repeat text at each split, adding near-duplicate passages, and needs
  its own comparison on the golden set.
- **Later: section merging.** Several chunks of one long section can fill the first 5 passages,
  crowding out other sections. Merging them, or keeping one chunk per section in the first 5, would
  change what the model is sent, and needs its own comparison. The chunk-size comparison's
  "sections in first 5" column measures the crowding.
- **In deep evaluation, after step 4: confirming a winner on new questions.** On 80 questions, a
  ranking that really finds 8 more answers in the first 5 passes only about two times in three. A result that 80
  questions single out, such as an information-only ranking that does well, can't be tested again on
  them. Questions written after the choice, and not used to make it, could confirm it and show
  smaller gains.
- **In deep evaluation, after step 4: a grounding check.** Change 9 made answers say which part of a
  question the passages don't answer, but nothing checks that each sentence of an answer is
  supported by the passages it cites. A citation proves retrieval, not support. Measuring it needs
  its own judge prompt and a calibration on hand grades.
- **By step 10: how the MCP server reaches the service,** through the HTTP API, which keeps the
  index, the models and the key on the server, or by calling `query()` itself, which needs no
  server but needs all three where it runs.
- **By step 10: where the MCP server runs,** on the user's machine or hosted. A hosted one can make
  the system call the model, as the public link can, so step 8's guardrails would apply to it too.
  It would also reach the API from its own address, whoever uses it, so step 8's check of where a
  visitor is and its visitor limits wouldn't see the user: it would need its own.
- **By step 10: the MCP server's tools:** asking a question only, or also listing the corpus or
  searching the passages without calling the answer model.
