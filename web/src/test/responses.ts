// Bodies and a fetch stub for the page's tests. No test reaches a server or a model.
import { vi } from "vitest";

import type { Answer, Citation, CorpusRfc, MemoryAnswer } from "../api/client";

export const ID = "5f0c3a9e2b7d4c1e8a6f9b2d4e7c1a3f";

export function citation(overrides: Partial<Citation> = {}): Citation {
  return {
    chunk_id: "rfc9110-s15.5.5-p0",
    rfc_number: 9110,
    rfc_title: "HTTP Semantics",
    section_number: "15.5.5",
    section_title: "404 Not Found",
    url: "https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5",
    obsolete: false,
    ...overrides,
  };
}

export function answer(overrides: Partial<Answer> = {}): Answer & { timings: Record<string, number | null> } {
  return {
    id: ID,
    found: true,
    answer: "A 404 status code means the server didn't find the resource.",
    citations: [citation()],
    timings: {
      total_ms: 2140,
      retrieval_ms: 180,
      generation_ms: 1950,
      prompt_tokens: 2183,
      answer_tokens: 95,
    },
    without_rfcs_url: null,
    ...overrides,
  };
}

export const MEMORY_PATH = `/api/query/${ID}/without-rfcs`;
export const MEMORY_ID = "c27a9d0e4b1f4a6d8e3b5c7f9a1d2e40";

/** A found answer that offers its answer without the RFCs. */
export function comparable(overrides: Partial<Answer> = {}) {
  return answer({ without_rfcs_url: MEMORY_PATH, ...overrides });
}

export function memoryAnswer(
  overrides: Partial<MemoryAnswer> = {},
): MemoryAnswer & { timings: Record<string, number | null> } {
  return {
    id: MEMORY_ID,
    query_id: ID,
    answer: "A 404 status code means the server couldn't find the requested page.",
    cut_off: false,
    timings: {
      total_ms: 1210,
      retrieval_ms: null,
      generation_ms: 1190,
      prompt_tokens: 18,
      answer_tokens: 142,
    },
    ...overrides,
  };
}

export const DECLINED = answer({
  found: false,
  answer: "The indexed RFCs don't answer this question.",
  citations: [],
});

export function errorBody(code: string, message: string) {
  return { id: ID, error: { code, message } };
}

export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

// The page asks for the corpus as it opens. The stubs below answer that request apart, from
// `corpusFetch`, so a test's queued responses go to its own requests, and `stub.mock.calls` holds only
// those. A test changes the corpus's answer with stubCorpus().
const CORPUS_PATH = "/api/corpus";

export const corpusFetch = vi.fn<typeof fetch>();

/** Answer the page's corpus request with `response`, or never, for "hold". */
export function stubCorpus(response: Response | Error | "hold") {
  corpusFetch.mockReset();
  if (response === "hold") {
    corpusFetch.mockReturnValue(new Promise<Response>(() => undefined));
  } else if (response instanceof Error) {
    corpusFetch.mockRejectedValue(response);
  } else {
    corpusFetch.mockImplementation(() => Promise.resolve(response.clone()));
  }
}

/** The default for each test: the small corpus. */
export function resetCorpus() {
  stubCorpus(json(corpusBody()));
}

function install(stub: ReturnType<typeof vi.fn<typeof fetch>>) {
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) =>
    input === CORPUS_PATH ? corpusFetch(input, init) : stub(input, init),
  );
}

/** Replace fetch with a stub that gives each response in turn, and return the stub. */
export function stubFetch(...responses: (Response | Error)[]) {
  const stub = vi.fn<typeof fetch>();
  for (const response of responses) {
    if (response instanceof Error) {
      stub.mockRejectedValueOnce(response);
    } else {
      stub.mockResolvedValueOnce(response);
    }
  }
  install(stub);
  return stub;
}

/** A fetch that doesn't answer until release() is called. */
export function holdFetch() {
  let release: (response: Response) => void = () => undefined;
  const pending = new Promise<Response>((resolve) => {
    release = resolve;
  });
  const stub = vi.fn<typeof fetch>().mockReturnValue(pending);
  install(stub);
  return { stub, release: (response: Response) => release(response) };
}

export function corpusRfc(overrides: Partial<CorpusRfc> = {}): CorpusRfc {
  const number = overrides.number ?? 9110;
  return {
    number,
    title: "HTTP Semantics",
    family: "http",
    url: `https://www.rfc-editor.org/rfc/rfc${number}.html`,
    obsoleted_by: [],
    ...overrides,
  };
}

/** A small corpus in two families, with one obsolete RFC. */
export const CORPUS = [
  corpusRfc({ number: 793, title: "Transmission Control Protocol", family: "tcp", obsoleted_by: [9293] }),
  corpusRfc({ number: 9110, title: "HTTP Semantics", family: "http" }),
  corpusRfc({ number: 9293, title: "Transmission Control Protocol (TCP)", family: "tcp" }),
];

export function corpusBody(rfcs: CorpusRfc[] = CORPUS) {
  return { id: ID, rfcs };
}
