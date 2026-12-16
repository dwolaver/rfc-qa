// The page's ways to ask the API: ask() for a question, askWithoutRfcs() for a found answer's
// question without the RFCs. Neither rejects: every outcome is one of three results, and the page
// switches on them.
import type { components } from "./schema";

type Schemas = components["schemas"];

export type Citation = Schemas["CitationBody"];
export type ErrorCode = Schemas["ErrorDetail"]["code"];

/** The fields of an answer the page reads. A missing `without_rfcs_url` counts as `null`. */
export type Answer = Pick<Schemas["AnswerBody"], "id" | "found" | "answer" | "citations"> & {
  without_rfcs_url?: Schemas["AnswerBody"]["without_rfcs_url"];
};

/** An RFC in the corpus: its number, title, family, link, and the corpus RFCs that obsolete it. */
export type CorpusRfc = Schemas["CorpusRfcBody"];

/** The fields of an answer without the RFCs the page reads. */
export type MemoryAnswer = Pick<Schemas["MemoryAnswerBody"], "id" | "query_id" | "answer" | "cut_off">;

export type ApiError = { kind: "apiError"; id: string; code: string; message: string };
export type Unreachable = { kind: "unreachable" };

export type AskResult = { kind: "answer"; answer: Answer } | ApiError | Unreachable;
export type WithoutRfcsResult = { kind: "memoryAnswer"; answer: MemoryAnswer } | ApiError | Unreachable;

export const QUERY_URL = "/api/query";
export const CORPUS_URL = "/api/corpus";
/** The API's limit on a question, counted as Python counts it: in code points. */
export const MAX_QUESTION_CHARS = 500;

export function questionLength(question: string): number {
  return [...question].length;
}

/** Whether the API would accept the question: not blank, and within the limit. */
export function canAsk(question: string): boolean {
  return question.trim() !== "" && questionLength(question) <= MAX_QUESTION_CHARS;
}

const UNREACHABLE: Unreachable = { kind: "unreachable" };

/** Post to the API and read its JSON body, or `null` when there's no response or it isn't JSON. */
async function post(url: string, init: RequestInit): Promise<{ ok: boolean; body: unknown } | null> {
  let response: Response;
  try {
    response = await fetch(url, { ...init, method: "POST" });
  } catch {
    return null;
  }
  try {
    return { ok: response.ok, body: (await response.json()) as unknown };
  } catch {
    // Not JSON, such as a proxy's HTML page: nothing of it is shown.
    return null;
  }
}

/** The API's error body as a result, for a failed response, or `null` when it isn't one. */
function apiError(response: { ok: boolean; body: unknown }): ApiError | null {
  const body = response.body;
  if (response.ok || !isErrorBody(body)) {
    return null;
  }
  return { kind: "apiError", id: body.id, code: body.error.code, message: body.error.message };
}

export async function ask(question: string): Promise<AskResult> {
  const response = await post(QUERY_URL, {
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ question }),
  });
  if (response === null) {
    return UNREACHABLE;
  }
  if (response.ok && isAnswer(response.body)) {
    return { kind: "answer", answer: response.body };
  }
  return apiError(response) ?? UNREACHABLE;
}

/**
 * The RFCs the server answers from, or `null` when they can't be had: no response, an error, or a
 * body that isn't a corpus. Never rejects; the page leaves the corpus out on `null`.
 */
export async function fetchCorpus(signal?: AbortSignal): Promise<CorpusRfc[] | null> {
  let response: Response;
  try {
    response = await fetch(CORPUS_URL, { headers: { Accept: "application/json" }, signal });
  } catch {
    return null;
  }
  if (!response.ok) {
    return null;
  }
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    return null;
  }
  return isCorpus(body) ? body.rfcs : null;
}

/**
 * The path to ask a found answer's question without the RFCs, or `null` when the page offers none.
 * The page trusts the API's path only when it is the route for this answer's own ID.
 */
export function withoutRfcsPath(answer: Answer): string | null {
  const path = answer.without_rfcs_url;
  if (!answer.found || typeof path !== "string") {
    return null;
  }
  return path === `${QUERY_URL}/${encodeURIComponent(answer.id)}/without-rfcs` ? path : null;
}

/** Ask the question of the answer with ID `queryId` without the RFCs, at the path from withoutRfcsPath. */
export async function askWithoutRfcs(path: string, queryId: string): Promise<WithoutRfcsResult> {
  // No body: the server answers the question it remembered under the ID.
  const response = await post(path, { headers: { Accept: "application/json" } });
  if (response === null) {
    return UNREACHABLE;
  }
  if (response.ok && isMemoryAnswer(response.body) && response.body.query_id === queryId) {
    return { kind: "memoryAnswer", answer: response.body };
  }
  return apiError(response) ?? UNREACHABLE;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isCitation(value: unknown): value is Citation {
  return (
    isRecord(value) &&
    typeof value.chunk_id === "string" &&
    typeof value.rfc_number === "number" &&
    typeof value.rfc_title === "string" &&
    typeof value.section_number === "string" &&
    typeof value.section_title === "string" &&
    typeof value.url === "string" &&
    typeof value.obsolete === "boolean"
  );
}

export function isAnswer(value: unknown): value is Answer {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.found === "boolean" &&
    typeof value.answer === "string" &&
    Array.isArray(value.citations) &&
    value.citations.every(isCitation) &&
    (value.without_rfcs_url === undefined ||
      value.without_rfcs_url === null ||
      typeof value.without_rfcs_url === "string")
  );
}

function isCorpusRfc(value: unknown): value is CorpusRfc {
  return (
    isRecord(value) &&
    typeof value.number === "number" &&
    typeof value.title === "string" &&
    typeof value.family === "string" &&
    typeof value.url === "string" &&
    Array.isArray(value.obsoleted_by) &&
    value.obsoleted_by.every((number) => typeof number === "number")
  );
}

export function isCorpus(value: unknown): value is { id: string; rfcs: CorpusRfc[] } {
  return isRecord(value) && Array.isArray(value.rfcs) && value.rfcs.every(isCorpusRfc);
}

export function isMemoryAnswer(value: unknown): value is MemoryAnswer {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    typeof value.query_id === "string" &&
    typeof value.answer === "string" &&
    typeof value.cut_off === "boolean"
  );
}

function isErrorBody(value: unknown): value is { id: string; error: { code: string; message: string } } {
  return (
    isRecord(value) &&
    typeof value.id === "string" &&
    isRecord(value.error) &&
    typeof value.error.code === "string" &&
    typeof value.error.message === "string"
  );
}
