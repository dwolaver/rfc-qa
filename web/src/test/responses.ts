// Bodies and a fetch stub for the page's tests. No test reaches a server or a model.
import { vi } from "vitest";

import type { Answer, Citation } from "../api/client";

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
  vi.stubGlobal("fetch", stub);
  return stub;
}

/** A fetch that doesn't answer until release() is called. */
export function holdFetch() {
  let release: (response: Response) => void = () => undefined;
  const pending = new Promise<Response>((resolve) => {
    release = resolve;
  });
  const stub = vi.fn<typeof fetch>().mockReturnValue(pending);
  vi.stubGlobal("fetch", stub);
  return { stub, release: (response: Response) => release(response) };
}
