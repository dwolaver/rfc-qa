import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";

import { App, WAITING_MESSAGE } from "./App";
import { UNREACHABLE_MESSAGE } from "./components/ErrorNotice";
import { EXAMPLES } from "./examples";
import { answer, DECLINED, errorBody, holdFetch, ID, json, stubFetch } from "./test/responses";

const box = () => screen.getByRole("textbox", { name: "Your question" });
const askButton = () => screen.getByRole("button", { name: "Ask" });
const result = () => screen.getByRole("region", { name: "Result" });

async function askTyped(question = "What does a 404 status code mean?") {
  await userEvent.type(box(), question);
  await userEvent.click(askButton());
}

test("the page has its heading", () => {
  render(<App />);
  expect(screen.getByRole("heading", { level: 1, name: "CI probe: a failing test" })).toBeInTheDocument();
});

test("the page says that answers can be wrong before anything is asked", () => {
  render(<App />);
  expect(screen.getByText(/written by a language model from the indexed RFCs/)).toBeVisible();
  expect(screen.getByText(/They can be wrong, so check them against their sources/)).toBeVisible();
});

describe("asking", () => {
  test("a found answer is shown with its sources", async () => {
    stubFetch(json(answer()));
    render(<App />);
    await askTyped();
    expect(await within(result()).findByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(within(result()).getByRole("link", { name: /RFC 9110, section 15\.5\.5/ })).toBeInTheDocument();
  });

  test("an example is asked in one click", async () => {
    const stub = stubFetch(json(DECLINED));
    render(<App />);
    const example = EXAMPLES[3]!;
    await userEvent.click(screen.getByRole("button", { name: example.question }));
    await within(result()).findByText("The indexed RFCs don't answer this question.");
    expect(JSON.parse(stub.mock.calls[0]![1]?.body as string)).toEqual({ question: example.question });
  });
});

describe("one question at a time", () => {
  test("while waiting, the page says so, disables asking, and keeps the question", async () => {
    const held = holdFetch();
    render(<App />);
    await askTyped("What is TCP?");
    expect(within(result()).getByText(WAITING_MESSAGE)).toBeInTheDocument();
    expect(result()).toHaveAttribute("aria-busy", "true");
    expect(askButton()).toBeDisabled();
    for (const example of EXAMPLES) {
      expect(screen.getByRole("button", { name: example.question })).toBeDisabled();
    }
    expect(box()).toHaveValue("What is TCP?");
    await userEvent.type(box(), "{Enter}");
    expect(held.stub).toHaveBeenCalledOnce();

    held.release(json(answer()));
    expect(await within(result()).findByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(within(result()).queryByText(WAITING_MESSAGE)).toBeNull();
    expect(result()).toHaveAttribute("aria-busy", "false");
    expect(result()).toHaveAttribute("aria-live", "polite");
    expect(askButton()).toBeEnabled();
  });

  test("a new result replaces the previous one", async () => {
    stubFetch(json(answer()), json(DECLINED));
    render(<App />);
    await askTyped();
    await within(result()).findByRole("heading", { name: "Answer" });
    await userEvent.click(askButton());
    await within(result()).findByText("The indexed RFCs don't answer this question.");
    expect(within(result()).queryByRole("heading", { name: "Answer" })).toBeNull();
  });
});

describe("a declined answer", () => {
  test("is shown as an answer, not as an error", async () => {
    stubFetch(json(DECLINED));
    render(<App />);
    await askTyped("How does a client send a DNS query over HTTPS?");
    expect(
      await within(result()).findByText("The indexed RFCs don't answer this question."),
    ).toBeInTheDocument();
    expect(within(result()).queryByRole("heading", { name: "The question couldn't be answered" })).toBeNull();
    expect(within(result()).queryByRole("link")).toBeNull();
    expect(result().querySelector(".error-notice")).toBeNull();
  });
});

describe("errors", () => {
  test("BUSY shows its message and the request ID, and isn't retried", async () => {
    const stub = stubFetch(
      json(errorBody("BUSY", "The server is busy. Try again in a moment."), 503, { "Retry-After": "5" }),
    );
    render(<App />);
    await askTyped();
    expect(
      await within(result()).findByText("The server is busy. Try again in a moment."),
    ).toBeInTheDocument();
    expect(within(result()).getByText(ID)).toBeInTheDocument();
    expect(within(result()).getByText(/Quote it if you report this problem/)).toBeInTheDocument();
    expect(
      within(result()).getByRole("heading", { name: "The question couldn't be answered" }),
    ).toBeInTheDocument();
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(stub).toHaveBeenCalledOnce();
  });

  test("CONFIG_INVALID shows its message and the request ID", async () => {
    stubFetch(json(errorBody("CONFIG_INVALID", "The server isn't configured correctly."), 500));
    render(<App />);
    await askTyped();
    expect(await within(result()).findByText("The server isn't configured correctly.")).toBeInTheDocument();
    expect(within(result()).getByText(ID)).toBeInTheDocument();
  });

  test("an unreachable server shows the fixed message, with no request ID", async () => {
    stubFetch(new TypeError("Failed to fetch"));
    render(<App />);
    await askTyped();
    expect(await within(result()).findByText(UNREACHABLE_MESSAGE)).toBeInTheDocument();
    expect(within(result()).queryByText(/Request ID/)).toBeNull();
  });

  test("a proxy's HTML page shows the fixed message and none of the HTML", async () => {
    stubFetch(new Response("<html><body><h1>502 Bad Gateway</h1></body></html>", { status: 502 }));
    render(<App />);
    await askTyped();
    await waitFor(() => expect(within(result()).getByText(UNREACHABLE_MESSAGE)).toBeInTheDocument());
    expect(result()).not.toHaveTextContent("Bad Gateway");
  });
});
