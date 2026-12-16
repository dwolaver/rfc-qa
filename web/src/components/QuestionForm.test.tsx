import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, test, vi } from "vitest";

import { EXAMPLES } from "../examples";
import { QuestionForm } from "./QuestionForm";

/** The form with its own question state, as the page holds it. */
function Form({ waiting = false, onAsk = vi.fn(), initial = "" }) {
  const [question, setQuestion] = useState(initial);
  return <QuestionForm question={question} waiting={waiting} onChange={setQuestion} onAsk={onAsk} />;
}

const box = () => screen.getByRole("textbox", { name: "Your question" });
const askButton = () => screen.getByRole("button", { name: "Ask" });

describe("asking a question", () => {
  test("the typed question is asked when the button is pressed", async () => {
    const onAsk = vi.fn();
    render(<Form onAsk={onAsk} />);
    await userEvent.type(box(), "What does a 404 status code mean?");
    await userEvent.click(askButton());
    expect(onAsk).toHaveBeenCalledExactlyOnceWith("What does a 404 status code mean?");
  });

  test("Enter asks, and Shift+Enter starts a new line", async () => {
    const onAsk = vi.fn();
    render(<Form onAsk={onAsk} />);
    await userEvent.type(box(), "First line{Shift>}{Enter}{/Shift}second line");
    expect(onAsk).not.toHaveBeenCalled();
    await userEvent.type(box(), "{Enter}");
    expect(onAsk).toHaveBeenCalledExactlyOnceWith("First line\nsecond line");
  });

  test.each(["", "    "])("a blank question can't be asked: %j", (text) => {
    const onAsk = vi.fn();
    render(<Form onAsk={onAsk} initial={text} />);
    expect(askButton()).toBeDisabled();
    fireEvent.submit(askButton().closest("form")!);
    expect(onAsk).not.toHaveBeenCalled();
  });
});

describe("the limit of 500 characters", () => {
  test("no hint far from the limit", () => {
    render(<Form initial={"a".repeat(449)} />);
    expect(screen.queryByText(/characters? left/)).toBeNull();
  });

  test("the characters left are shown near the limit", () => {
    render(<Form initial={"a".repeat(450)} />);
    expect(screen.getByText("50 characters left.")).toBeInTheDocument();
    expect(box()).toHaveAccessibleDescription("50 characters left.");
  });

  test("500 characters can be asked", () => {
    render(<Form initial={"a".repeat(500)} />);
    expect(screen.getByText("0 characters left.")).toBeInTheDocument();
    expect(askButton()).toBeEnabled();
  });

  test("501 characters can't be asked, and the page says why", () => {
    const onAsk = vi.fn();
    render(<Form onAsk={onAsk} initial={"a".repeat(501)} />);
    expect(askButton()).toBeDisabled();
    expect(
      screen.getByText("The question is too long: it can have at most 500 characters."),
    ).toBeInTheDocument();
    fireEvent.submit(askButton().closest("form")!);
    expect(onAsk).not.toHaveBeenCalled();
  });

  test("characters are counted as the API counts them, so 500 emoji can be asked", () => {
    render(<Form initial={"\u{1F600}".repeat(500)} />);
    expect(askButton()).toBeEnabled();
  });

  test("501 emoji can't be asked", () => {
    render(<Form initial={"\u{1F600}".repeat(501)} />);
    expect(askButton()).toBeDisabled();
  });
});

describe("example questions", () => {
  test("there are four, one of each kind", () => {
    render(<Form />);
    expect(EXAMPLES.map((example) => example.kind)).toEqual(["found", "obsolete", "partial", "declined"]);
    for (const example of EXAMPLES) {
      expect(screen.getByRole("button", { name: example.question })).toBeInTheDocument();
    }
  });

  test("choosing one puts it in the box and asks it", async () => {
    const onAsk = vi.fn();
    render(<Form onAsk={onAsk} />);
    const example = EXAMPLES[3]!;
    await userEvent.click(screen.getByRole("button", { name: example.question }));
    expect(box()).toHaveValue(example.question);
    expect(onAsk).toHaveBeenCalledExactlyOnceWith(example.question);
  });
});

describe("while waiting", () => {
  test("the button and the examples are disabled, and the box keeps its text", () => {
    const onAsk = vi.fn();
    render(<Form waiting onAsk={onAsk} initial="What is TCP?" />);
    expect(askButton()).toBeDisabled();
    for (const example of EXAMPLES) {
      expect(screen.getByRole("button", { name: example.question })).toBeDisabled();
    }
    expect(box()).toHaveValue("What is TCP?");
    fireEvent.submit(askButton().closest("form")!);
    expect(onAsk).not.toHaveBeenCalled();
  });
});
