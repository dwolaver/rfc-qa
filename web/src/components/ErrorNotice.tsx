import type { AskResult } from "../api/client";

export const UNREACHABLE_MESSAGE =
  "The page couldn't get an answer from the server. Check your connection and try again.";

type Failure = Exclude<AskResult, { kind: "answer" }>;

export function ErrorNotice({ failure }: { failure: Failure }) {
  return (
    <div className="error-notice">
      <h2>The question couldn&apos;t be answered</h2>
      {failure.kind === "apiError" ? (
        <>
          {/* The API's message is fixed for its code, and never holds a detail of the failure. */}
          <p>{failure.message}</p>
          <p className="request-id">
            Request ID <code>{failure.id}</code>. Quote it if you report this problem.
          </p>
        </>
      ) : (
        <p>{UNREACHABLE_MESSAGE}</p>
      )}
    </div>
  );
}
