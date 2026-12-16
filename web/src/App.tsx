import { useState } from "react";

import { ask, type AskResult } from "./api/client";
import { Answer } from "./components/Answer";
import { ErrorNotice } from "./components/ErrorNotice";
import { QuestionForm } from "./components/QuestionForm";

type Status = { state: "idle" } | { state: "waiting" } | { state: "done"; result: AskResult };

export const WAITING_MESSAGE = "Looking through the RFCs…";

export function App() {
  const [question, setQuestion] = useState("");
  const [status, setStatus] = useState<Status>({ state: "idle" });
  const waiting = status.state === "waiting";

  async function askQuestion(text: string) {
    // One question at a time; the form is disabled too, so this only guards a double submit.
    if (waiting) {
      return;
    }
    setStatus({ state: "waiting" });
    const result = await ask(text);
    setStatus({ state: "done", result });
  }

  return (
    <>
      <header>
        <h1>rfc-qa</h1>
        <p className="intro">
          Ask a question about the indexed RFCs, and get an answer with the sections it comes from.
        </p>
      </header>
      <main>
        <QuestionForm
          question={question}
          waiting={waiting}
          onChange={setQuestion}
          onAsk={(text) => void askQuestion(text)}
        />
        <p className="caution">
          Answers are written by a language model from the indexed RFCs. They can be wrong, so check them
          against their sources.
        </p>
        <section className="result" aria-live="polite" aria-busy={waiting} aria-label="Result">
          {status.state === "waiting" && <p className="waiting">{WAITING_MESSAGE}</p>}
          {status.state === "done" && <Result result={status.result} />}
        </section>
      </main>
    </>
  );
}

function Result({ result }: { result: AskResult }) {
  switch (result.kind) {
    case "answer":
      return <Answer answer={result.answer} />;
    case "apiError":
    case "unreachable":
      return <ErrorNotice failure={result} />;
  }
}
