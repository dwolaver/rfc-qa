import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test, vi } from "vitest";

import type { WithoutRfcsResult } from "../api/client";
import { errorBody, ID, memoryAnswer } from "../test/responses";
import { UNREACHABLE_MESSAGE } from "./ErrorNotice";
import {
  ASK_WITHOUT_RFCS,
  type Comparison,
  CUT_OFF_NOTE,
  WITHOUT_RFCS_FAILED,
  WITHOUT_RFCS_HEADING,
  WITHOUT_RFCS_NOTICE,
  WITHOUT_RFCS_WAITING,
  WithoutRfcs,
} from "./WithoutRfcs";

const button = () => screen.queryByRole("button", { name: ASK_WITHOUT_RFCS });

function show(comparison: Comparison, busy = false) {
  const onAsk = vi.fn();
  const { container } = render(<WithoutRfcs comparison={comparison} busy={busy} onAsk={onAsk} />);
  return { onAsk, container };
}

function done(result: WithoutRfcsResult): Comparison {
  return { state: "done", result };
}

function shown(text: string, cutOff = false): Comparison {
  return done({ kind: "memoryAnswer", answer: memoryAnswer({ answer: text, cut_off: cutOff }) });
}

function apiError(code: string, message: string): Comparison {
  const body = errorBody(code, message);
  return done({ kind: "apiError", id: body.id, code, message });
}

describe("the button", () => {
  test("asks when pressed", async () => {
    const { onAsk } = show({ state: "none" });
    await userEvent.click(button()!);
    expect(onAsk).toHaveBeenCalledOnce();
  });

  test("is disabled while anything is asked, with the waiting message", () => {
    show({ state: "waiting" }, true);
    expect(button()).toBeDisabled();
    expect(screen.getByText(WITHOUT_RFCS_WAITING)).toBeInTheDocument();
  });

  test("goes away once the answer is shown", () => {
    show(shown("An answer."));
    expect(button()).toBeNull();
  });
});

describe("the answer without the RFCs", () => {
  test("has its heading and notice, and no sources", () => {
    show(shown("An answer."));
    const article = screen.getByRole("article", { name: WITHOUT_RFCS_HEADING });
    expect(within(article).getByText(WITHOUT_RFCS_NOTICE)).toBeInTheDocument();
    expect(WITHOUT_RFCS_NOTICE).toMatch(/memory alone/);
    expect(WITHOUT_RFCS_NOTICE).toMatch(/no sources/);
    expect(WITHOUT_RFCS_NOTICE).toMatch(/isn't checked and may be wrong/);
    expect(WITHOUT_RFCS_NOTICE).toMatch(/only to compare/);
    expect(within(article).queryByRole("link")).toBeNull();
    expect(within(article).queryByRole("list")).toBeNull();
  });

  test("shows markup as text", () => {
    const { container } = show(shown("<img src=x onerror=alert(1)>"));
    expect(screen.getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });

  test("shows Markdown as written, on its lines", () => {
    const text = "## Status codes\nA **404** means:\n- not found";
    const { container } = show(shown(text));
    const paragraph = container.querySelector(".memory-text")!;
    expect(paragraph.textContent).toBe(text);
    expect(paragraph.children).toHaveLength(0);
    const article = screen.getByRole("article");
    expect(within(article).getAllByRole("heading")).toHaveLength(1);
    expect(container.querySelector("strong, ul, li, h1, h3")).toBeNull();
  });

  test("keeps its line breaks", () => {
    const { container } = show(shown("one\ntwo"));
    expect(container.querySelector(".memory-text")).toHaveClass("memory-text");
    expect(container.querySelector(".memory-text")!.textContent).toBe("one\ntwo");
  });

  test("a cut-off answer gets the note after its text", () => {
    const { container } = show(shown("As far as it got", true));
    const note = screen.getByText(CUT_OFF_NOTE);
    expect(container.querySelector(".memory-text")!.nextElementSibling).toBe(note);
  });

  test("a whole answer gets no note", () => {
    show(shown("All of it"));
    expect(screen.queryByText(CUT_OFF_NOTE)).toBeNull();
  });
});

describe("its failures", () => {
  test.each([
    ["MEMORY_LIMIT_REACHED", "The server has used up its answers without the RFCs."],
    ["ANSWER_NOT_AVAILABLE", "There's no recent answer with that ID to compare."],
    ["BUSY", "The server is busy. Try again in a moment."],
  ])("%s shows its message and ID, and keeps the button", (code, message) => {
    show(apiError(code, message));
    expect(screen.getByRole("heading", { name: WITHOUT_RFCS_FAILED })).toBeInTheDocument();
    expect(screen.getByText(message)).toBeInTheDocument();
    expect(screen.getByText(ID)).toBeInTheDocument();
    expect(button()).toBeEnabled();
  });

  test("a server it can't use shows the fixed message with no ID, and keeps the button", () => {
    show(done({ kind: "unreachable" }));
    expect(screen.getByText(UNREACHABLE_MESSAGE)).toBeInTheDocument();
    expect(screen.queryByText(/Request ID/)).toBeNull();
    expect(button()).toBeEnabled();
  });
});
