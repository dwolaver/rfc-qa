import { beforeEach, describe, expect, test } from "vitest";

import {
  answer,
  citation,
  comparable,
  CORPUS,
  corpusBody,
  corpusFetch,
  corpusRfc,
  DECLINED,
  errorBody,
  ID,
  json,
  MEMORY_PATH,
  memoryAnswer,
  stubCorpus,
  stubFetch,
} from "../test/responses";
import {
  ask,
  askWithoutRfcs,
  canAsk,
  CORPUS_URL,
  fetchCorpus,
  MAX_QUESTION_CHARS,
  QUERY_URL,
  questionLength,
  withoutRfcsPath,
} from "./client";

describe("ask", () => {
  test("posts the question as JSON to the API on the page's own origin", async () => {
    const stub = stubFetch(json(answer()));
    await ask("What does a 404 status code mean?");
    expect(stub).toHaveBeenCalledOnce();
    const [url, init] = stub.mock.calls[0]!;
    expect(url).toBe(QUERY_URL);
    expect(url).toBe("/api/query");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(init?.body as string)).toEqual({ question: "What does a 404 status code mean?" });
  });

  test("an answer", async () => {
    const body = answer({ citations: [citation(), citation({ rfc_number: 7540, obsolete: true })] });
    stubFetch(json(body));
    const result = await ask("q");
    expect(result).toEqual({ kind: "answer", answer: body });
  });

  test("a declined answer is an answer", async () => {
    stubFetch(json(DECLINED));
    expect(await ask("q")).toEqual({ kind: "answer", answer: DECLINED });
  });

  test.each([
    [503, "BUSY", "The server is busy. Try again in a moment."],
    [500, "CONFIG_INVALID", "The server isn't configured correctly."],
    [504, "TIMED_OUT", "The answer took too long. Try again later."],
    [403, "REGION_NOT_SERVED", "Questions are answered only for visitors in the United States and Canada."],
    [429, "RATE_LIMITED", "You've asked too many questions. Try again later."],
  ])("an error body with status %i and code %s", async (status, code, message) => {
    const headers: Record<string, string> =
      code === "BUSY" || code === "RATE_LIMITED" ? { "Retry-After": "5" } : {};
    const stub = stubFetch(json(errorBody(code, message), status, headers));
    expect(await ask("q")).toEqual({ kind: "apiError", id: ID, code, message });
    expect(stub).toHaveBeenCalledOnce();
  });

  test("a request that fails without a response", async () => {
    stubFetch(new TypeError("Failed to fetch"));
    expect(await ask("q")).toEqual({ kind: "unreachable" });
  });

  test("a response that isn't JSON, such as a proxy's page", async () => {
    stubFetch(new Response("<html><body>Bad gateway</body></html>", { status: 502 }));
    expect(await ask("q")).toEqual({ kind: "unreachable" });
  });

  test("a 200 whose body isn't an answer", async () => {
    const body: Record<string, unknown> = { ...answer() };
    delete body.citations;
    stubFetch(json(body));
    expect(await ask("q")).toEqual({ kind: "unreachable" });
  });

  test("a citation missing a field", async () => {
    const withoutUrl: Record<string, unknown> = { ...citation() };
    delete withoutUrl.url;
    stubFetch(json({ ...answer(), citations: [withoutUrl] }));
    expect(await ask("q")).toEqual({ kind: "unreachable" });
  });

  test("an error status without the API's error body", async () => {
    stubFetch(json({ detail: "Not Found" }, 404));
    expect(await ask("q")).toEqual({ kind: "unreachable" });
  });
});

describe("canAsk", () => {
  test.each(["", "   ", "\n\t"])("a blank question can't be asked: %j", (question) => {
    expect(canAsk(question)).toBe(false);
  });

  test("the limit is counted in code points, as the API counts it", () => {
    const emoji = "\u{1F600}";
    expect(questionLength(emoji.repeat(MAX_QUESTION_CHARS))).toBe(500);
    expect(canAsk(emoji.repeat(500))).toBe(true);
    expect(canAsk(emoji.repeat(501))).toBe(false);
    expect(canAsk("a".repeat(500))).toBe(true);
    expect(canAsk("a".repeat(501))).toBe(false);
  });
});

describe("an answer's without_rfcs_url", () => {
  test("is read as a string, null or missing", async () => {
    for (const body of [comparable(), answer()]) {
      stubFetch(json(body));
      expect(await ask("q")).toEqual({ kind: "answer", answer: body });
    }
    const missing: Record<string, unknown> = { ...answer() };
    delete missing.without_rfcs_url;
    stubFetch(json(missing));
    expect(await ask("q")).toEqual({ kind: "answer", answer: missing });
  });

  test("of another type makes the body not an answer", async () => {
    stubFetch(json({ ...answer(), without_rfcs_url: 7 }));
    expect(await ask("q")).toEqual({ kind: "unreachable" });
  });
});

describe("withoutRfcsPath", () => {
  test("gives the path for a found answer's own ID", () => {
    expect(withoutRfcsPath(comparable())).toBe(MEMORY_PATH);
    expect(MEMORY_PATH).toBe(`/api/query/${ID}/without-rfcs`);
  });

  test("gives nothing when the server offers none", () => {
    expect(withoutRfcsPath(answer({ without_rfcs_url: null }))).toBeNull();
    const missing = answer();
    delete missing.without_rfcs_url;
    expect(withoutRfcsPath(missing)).toBeNull();
  });

  test("gives nothing for a declined answer", () => {
    expect(withoutRfcsPath({ ...DECLINED, without_rfcs_url: MEMORY_PATH })).toBeNull();
  });

  test.each([
    "https://example.com/x",
    `https://example.com${MEMORY_PATH}`,
    "//example.com/api/query/x/without-rfcs",
    "/elsewhere",
    "/api/query/other/without-rfcs",
    `${MEMORY_PATH}?question=x`,
    `/api/query/${ID}/without-rfcs/`,
    "",
  ])("gives nothing for %j", (path) => {
    expect(withoutRfcsPath(comparable({ without_rfcs_url: path }))).toBeNull();
  });

  test("encodes the ID as a path segment", () => {
    const id = "a/b";
    expect(withoutRfcsPath(comparable({ id, without_rfcs_url: "/api/query/a/b/without-rfcs" }))).toBeNull();
    const path = "/api/query/a%2Fb/without-rfcs";
    expect(withoutRfcsPath(comparable({ id, without_rfcs_url: path }))).toBe(path);
  });
});

describe("askWithoutRfcs", () => {
  test("posts to the path with no body", async () => {
    const stub = stubFetch(json(memoryAnswer()));
    await askWithoutRfcs(MEMORY_PATH, ID);
    expect(stub).toHaveBeenCalledOnce();
    const [url, init] = stub.mock.calls[0]!;
    expect(url).toBe(MEMORY_PATH);
    expect(init?.method).toBe("POST");
    expect(init?.body).toBeUndefined();
  });

  test("an answer without the RFCs", async () => {
    const body = memoryAnswer({ cut_off: true });
    stubFetch(json(body));
    expect(await askWithoutRfcs(MEMORY_PATH, ID)).toEqual({ kind: "memoryAnswer", answer: body });
  });

  test("an answer for another question", async () => {
    stubFetch(json(memoryAnswer({ query_id: "0".repeat(32) })));
    expect(await askWithoutRfcs(MEMORY_PATH, ID)).toEqual({ kind: "unreachable" });
  });

  test("an answer missing cut_off", async () => {
    const body: Record<string, unknown> = { ...memoryAnswer() };
    delete body.cut_off;
    stubFetch(json(body));
    expect(await askWithoutRfcs(MEMORY_PATH, ID)).toEqual({ kind: "unreachable" });
  });

  test.each([
    [503, "MEMORY_LIMIT_REACHED", "The server has used up its answers without the RFCs."],
    [404, "ANSWER_NOT_AVAILABLE", "There's no recent answer with that ID to compare."],
    [503, "BUSY", "The server is busy. Try again in a moment."],
    [403, "REGION_NOT_SERVED", "Questions are answered only for visitors in the United States and Canada."],
  ])("an error body with status %i and code %s", async (status, code, message) => {
    const stub = stubFetch(json(errorBody(code, message), status));
    expect(await askWithoutRfcs(MEMORY_PATH, ID)).toEqual({ kind: "apiError", id: ID, code, message });
    expect(stub).toHaveBeenCalledOnce();
  });

  test("a proxy's HTML page", async () => {
    stubFetch(new Response("<html><body>Bad gateway</body></html>", { status: 502 }));
    expect(await askWithoutRfcs(MEMORY_PATH, ID)).toEqual({ kind: "unreachable" });
  });

  test("a request that fails without a response", async () => {
    stubFetch(new TypeError("Failed to fetch"));
    expect(await askWithoutRfcs(MEMORY_PATH, ID)).toEqual({ kind: "unreachable" });
  });
});

describe("fetchCorpus", () => {
  beforeEach(() => {
    stubFetch();
  });

  test("gets the corpus from the API on the page's own origin", async () => {
    stubCorpus(json(corpusBody()));
    expect(await fetchCorpus()).toEqual(CORPUS);
    expect(corpusFetch).toHaveBeenCalledOnce();
    const [url, init] = corpusFetch.mock.calls[0]!;
    expect(url).toBe(CORPUS_URL);
    expect(url).toBe("/api/corpus");
    expect(init?.method ?? "GET").toBe("GET");
  });

  test("an error body", async () => {
    stubCorpus(
      json(errorBody("INDEX_UNAVAILABLE", "The RFC index isn't available right now. Try again later."), 503),
    );
    expect(await fetchCorpus()).toBeNull();
  });

  test("a proxy's HTML page", async () => {
    stubCorpus(new Response("<html><body>Bad gateway</body></html>", { status: 502 }));
    expect(await fetchCorpus()).toBeNull();
  });

  test("a 200 that isn't JSON", async () => {
    stubCorpus(new Response("not json", { status: 200 }));
    expect(await fetchCorpus()).toBeNull();
  });

  test("a request that fails without a response", async () => {
    stubCorpus(new TypeError("Failed to fetch"));
    expect(await fetchCorpus()).toBeNull();
  });

  test("a body without rfcs", async () => {
    stubCorpus(json({ id: ID }));
    expect(await fetchCorpus()).toBeNull();
  });

  test.each(["number", "title", "family", "url", "obsoleted_by"])("an entry missing %s", async (field) => {
    const entry: Record<string, unknown> = { ...corpusRfc() };
    delete entry[field];
    stubCorpus(json({ id: ID, rfcs: [entry] }));
    expect(await fetchCorpus()).toBeNull();
  });

  test("an empty corpus is a corpus", async () => {
    stubCorpus(json(corpusBody([])));
    expect(await fetchCorpus()).toEqual([]);
  });
});
