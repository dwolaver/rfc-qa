import { useEffect, useRef, useState } from "react";

import {
  ask,
  askWithoutRfcs,
  type AskResult,
  type CorpusRfc,
  fetchCorpus,
  withoutRfcsPath,
} from "./api/client";
import { Answer } from "./components/Answer";
import { Corpus } from "./components/Corpus";
import { ErrorNotice } from "./components/ErrorNotice";
import { QuestionForm } from "./components/QuestionForm";
import { type Comparison, WithoutRfcs } from "./components/WithoutRfcs";

type Status = { state: "idle" } | { state: "waiting" } | { state: "done"; result: AskResult };

export const WAITING_MESSAGE = "Looking through the RFCs…";
/** The page's name, in its heading; index.html's <title> says the same. */
export const PAGE_TITLE = "RFC Answer Service";

export function App() {
  const [question, setQuestion] = useState("");
  const [status, setStatus] = useState<Status>({ state: "idle" });
  const [comparison, setComparison] = useState<Comparison>({ state: "none" });
  // The corpus, once it arrives; null while loading or when it can't be had, and then left out.
  const [corpus, setCorpus] = useState<CorpusRfc[] | null>(null);
  // The ID of the answer on show, so a late answer without the RFCs for another one is dropped.
  const shownId = useRef<string | null>(null);
  const waiting = status.state === "waiting";
  const comparing = comparison.state === "waiting";
  const busy = waiting || comparing;

  useEffect(() => {
    const controller = new AbortController();
    void fetchCorpus(controller.signal).then((rfcs) => {
      if (!controller.signal.aborted) {
        setCorpus(rfcs);
      }
    });
    return () => controller.abort();
  }, []);

  async function askQuestion(text: string) {
    // One request at a time; the form is disabled too, so this only guards a double submit.
    if (busy) {
      return;
    }
    shownId.current = null;
    setComparison({ state: "none" });
    setStatus({ state: "waiting" });
    const result = await ask(text);
    shownId.current = result.kind === "answer" ? result.answer.id : null;
    setStatus({ state: "done", result });
  }

  async function compare(path: string, queryId: string) {
    if (busy) {
      return;
    }
    setComparison({ state: "waiting" });
    const result = await askWithoutRfcs(path, queryId);
    if (shownId.current === queryId) {
      setComparison({ state: "done", result });
    }
  }

  return (
    <>
      <header>
        <h1>{PAGE_TITLE}</h1>
        <p className="intro">
          Ask a question about the Internet&apos;s protocol standards, the RFCs, and get an answer with the
          sections it comes from.
        </p>
      </header>
      <main>
        {corpus !== null && corpus.length > 0 && <Corpus rfcs={corpus} />}
        <QuestionForm
          question={question}
          waiting={busy}
          onChange={setQuestion}
          onAsk={(text) => void askQuestion(text)}
        />
        <p className="caution">
          Answers are written by a language model from the indexed RFCs. They can be wrong, so check them
          against their sources. The passages behind them come from RFCs published by the IETF. Each RFC is
          under its own copyright notice, which the linked RFC carries. The country a visitor is in comes from{" "}
          <a href="https://db-ip.com" target="_blank" rel="noopener noreferrer">
            IP Geolocation by DB-IP
          </a>
          .
        </p>
        <section className="result" aria-live="polite" aria-busy={busy} aria-label="Result">
          {status.state === "waiting" && <p className="waiting">{WAITING_MESSAGE}</p>}
          {status.state === "done" && (
            <Result
              result={status.result}
              comparison={comparison}
              busy={busy}
              onCompare={(path, queryId) => void compare(path, queryId)}
            />
          )}
        </section>
      </main>
    </>
  );
}

type ResultProps = {
  result: AskResult;
  comparison: Comparison;
  busy: boolean;
  onCompare: (path: string, queryId: string) => void;
};

function Result({ result, comparison, busy, onCompare }: ResultProps) {
  switch (result.kind) {
    case "answer": {
      const answer = result.answer;
      const path = withoutRfcsPath(answer);
      return (
        <>
          <Answer answer={answer} />
          {path !== null && (
            <WithoutRfcs comparison={comparison} busy={busy} onAsk={() => onCompare(path, answer.id)} />
          )}
        </>
      );
    }
    case "apiError":
    case "unreachable":
      return <ErrorNotice failure={result} />;
  }
}
