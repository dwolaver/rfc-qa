import type { ApiError, Unreachable } from "../api/client";

export const UNREACHABLE_MESSAGE =
  "The page couldn't get an answer from the server. Check your connection and try again.";

export const QUESTION_FAILED = "The question couldn't be answered";

type Props = {
  failure: ApiError | Unreachable;
  /** What failed, as the notice's heading. */
  heading?: string;
};

export function ErrorNotice({ failure, heading = QUESTION_FAILED }: Props) {
  return (
    <div className="error-notice">
      <h2>{heading}</h2>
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
