import type { MemoryAnswer, WithoutRfcsResult } from "../api/client";
import { ErrorNotice } from "./ErrorNotice";

export const ASK_WITHOUT_RFCS = "Ask the same model without the RFCs";
export const WITHOUT_RFCS_WAITING = "Asking the same model without the RFCs…";
export const WITHOUT_RFCS_HEADING = "Without the RFCs";
export const WITHOUT_RFCS_NOTICE =
  "The same model's answer from its memory alone, with no RFC passages and no sources. It isn't " +
  "checked and may be wrong, and is shown only to compare.";
export const CUT_OFF_NOTE = "The model stopped at its length limit.";
export const WITHOUT_RFCS_FAILED = "The answer without the RFCs couldn't be made";

/** Where the request for the answer without the RFCs is: not made, waiting, or done. */
export type Comparison =
  { state: "none" } | { state: "waiting" } | { state: "done"; result: WithoutRfcsResult };

type Props = {
  comparison: Comparison;
  /** Whether anything is being asked, which disables the button. */
  busy: boolean;
  onAsk: () => void;
};

/** The button for a found answer's answer without the RFCs, and what it brings back. */
export function WithoutRfcs({ comparison, busy, onAsk }: Props) {
  const answered = comparison.state === "done" && comparison.result.kind === "memoryAnswer";
  return (
    <div className="without-rfcs">
      {!answered && (
        <button type="button" className="ask-without-rfcs" disabled={busy} onClick={onAsk}>
          {ASK_WITHOUT_RFCS}
        </button>
      )}
      {comparison.state === "waiting" && <p className="waiting">{WITHOUT_RFCS_WAITING}</p>}
      {comparison.state === "done" &&
        (comparison.result.kind === "memoryAnswer" ? (
          <MemoryAnswerView answer={comparison.result.answer} />
        ) : (
          <ErrorNotice failure={comparison.result} heading={WITHOUT_RFCS_FAILED} />
        ))}
    </div>
  );
}

function MemoryAnswerView({ answer }: { answer: MemoryAnswer }) {
  return (
    <article className="memory-answer" aria-labelledby="memory-answer-heading">
      <h2 id="memory-answer-heading">{WITHOUT_RFCS_HEADING}</h2>
      <p className="memory-notice">{WITHOUT_RFCS_NOTICE}</p>
      {/* Plain text, never Markdown or HTML: React renders a string as text, and pre-wrap keeps its
          line breaks. The model had no rules to follow, so anything can be in it. */}
      <p className="memory-text">{answer.answer}</p>
      {answer.cut_off && <p className="cut-off">{CUT_OFF_NOTE}</p>}
    </article>
  );
}
