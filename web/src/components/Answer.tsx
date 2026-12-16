import type { Answer as AnswerBody } from "../api/client";
import { Sources } from "./Sources";

/** The answer's paragraphs: its text split at blank lines, each kept as plain text. */
export function paragraphs(text: string): string[] {
  return text
    .split(/\n\s*\n/)
    .map((paragraph) => paragraph.trim())
    .filter((paragraph) => paragraph !== "");
}

export function Answer({ answer }: { answer: AnswerBody }) {
  return (
    <article className={answer.found ? "answer" : "answer answer-declined"} aria-labelledby="answer-heading">
      <h2 id="answer-heading">{answer.found ? "Answer" : "No answer in the indexed RFCs"}</h2>
      {/* React renders strings as text, never as markup: an answer comes from a language model. */}
      {paragraphs(answer.answer).map((paragraph, index) => (
        <p key={index} className="answer-text">
          {paragraph}
        </p>
      ))}
      {answer.found && answer.citations.length > 0 && <Sources citations={answer.citations} />}
    </article>
  );
}
