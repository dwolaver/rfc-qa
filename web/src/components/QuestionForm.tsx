import { useId, type FormEvent, type KeyboardEvent } from "react";

import { canAsk, MAX_QUESTION_CHARS, questionLength } from "../api/client";
import { EXAMPLES } from "../examples";

/** How near the limit the characters-left hint appears. */
export const HINT_FROM_CHARS_LEFT = 50;

interface Props {
  question: string;
  waiting: boolean;
  onChange: (question: string) => void;
  onAsk: (question: string) => void;
}

export function QuestionForm({ question, waiting, onChange, onAsk }: Props) {
  const boxId = useId();
  const hintId = useId();
  const left = MAX_QUESTION_CHARS - questionLength(question);
  const askable = canAsk(question) && !waiting;

  function submit(event: FormEvent) {
    event.preventDefault();
    if (askable) {
      onAsk(question);
    }
  }

  // Enter asks, as in a search box; Shift+Enter starts a new line.
  function keyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      submit(event);
    }
  }

  let hint: string | null = null;
  if (left < 0) {
    hint = `The question is too long: it can have at most ${MAX_QUESTION_CHARS} characters.`;
  } else if (left <= HINT_FROM_CHARS_LEFT) {
    hint = `${left} ${left === 1 ? "character" : "characters"} left.`;
  }

  return (
    <form className="question-form" onSubmit={submit}>
      <label htmlFor={boxId}>Your question</label>
      <textarea
        id={boxId}
        value={question}
        rows={3}
        aria-describedby={hint === null ? undefined : hintId}
        aria-invalid={left < 0}
        onChange={(event) => onChange(event.target.value)}
        onKeyDown={keyDown}
      />
      {hint !== null && (
        <p id={hintId} className={left < 0 ? "hint hint-over" : "hint"}>
          {hint}
        </p>
      )}
      <button type="submit" disabled={!askable}>
        Ask
      </button>
      <div className="examples">
        <p id={`${boxId}-examples`}>Or try an example:</p>
        <ul aria-labelledby={`${boxId}-examples`}>
          {EXAMPLES.map((example) => (
            <li key={example.kind}>
              <button
                type="button"
                disabled={waiting}
                onClick={() => {
                  onChange(example.question);
                  onAsk(example.question);
                }}
              >
                {example.question}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </form>
  );
}
