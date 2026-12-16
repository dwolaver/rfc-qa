// The page's one way to ask the API a question. ask() never rejects: every outcome is one of three
// results, and the page switches on them.
import type { components } from "./schema";

type Schemas = components["schemas"];

export type Citation = Schemas["CitationBody"];
export type ErrorCode = Schemas["ErrorDetail"]["code"];

/** The fields of an answer the page reads. */
export type Answer = Pick<Schemas["AnswerBody"], "id" | "found" | "answer" | "citations">;

export type AskResult =
  | { kind: "answer"; answer: Answer }
  | { kind: "apiError"; id: string; code: string; message: string }
  | { kind: "unreachable" };

export const QUERY_URL = "/api/query";
/** The API's limit on a question, counted as Python counts it: in code points. */
export const MAX_QUESTION_CHARS = 500;

export function questionLength(question: string): number {
  return [...question].length;
}

/** Whether the API would accept the question: not blank, and within the limit. */
export function canAsk(question: string): boolean {
  return question.trim() !== "" && questionLength(question) <= MAX_QUESTION_CHARS;
}

const UNREACHABLE: AskResult = { kind: "unreachable" };

export async function ask(question: string): Promise<AskResult> {
  let response: Response;
  try {
    response = await fetch(QUERY_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ question }),
    });
  } catch {
    return UNREACHABLE;
  }
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    // Not JSON, such as a proxy's HTML page: nothing of it is shown.
    return UNREACHABLE;
  }
  if (response.ok && isAnswer(body)) {
    return { kind: "answer", answer: body };
  }
  if (!response.ok && isErrorBody(body)) {
    return { kind: "apiError", id: body.id, code: body.error.code, message: body.error.message };
  }
  return UNREACHABLE;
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
    value.citations.every(isCitation)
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

// CI probe (task 5.1): an unhandled promise, which only the lint catches.
export function probe(): void {
  Promise.resolve(1);
}
