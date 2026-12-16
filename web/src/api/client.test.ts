import { describe, expect, test } from "vitest";

import { answer, citation, DECLINED, errorBody, ID, json, stubFetch } from "../test/responses";
import { ask, canAsk, MAX_QUESTION_CHARS, QUERY_URL, questionLength } from "./client";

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
  ])("an error body with status %i and code %s", async (status, code, message) => {
    const headers: Record<string, string> = code === "BUSY" ? { "Retry-After": "5" } : {};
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
