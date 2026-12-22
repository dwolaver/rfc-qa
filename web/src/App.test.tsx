import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";

import indexHtml from "../index.html?raw";
import { App, PAGE_TITLE, WAITING_MESSAGE } from "./App";
import { UNREACHABLE_MESSAGE } from "./components/ErrorNotice";
import { EXAMPLES } from "./examples";
import { ASK_WITHOUT_RFCS, WITHOUT_RFCS_HEADING, WITHOUT_RFCS_WAITING } from "./components/WithoutRfcs";
import {
  answer,
  comparable,
  DECLINED,
  errorBody,
  holdFetch,
  ID,
  json,
  MEMORY_PATH,
  memoryAnswer,
  stubCorpus,
  stubFetch,
} from "./test/responses";

const box = () => screen.getByRole("textbox", { name: "Your question" });
const askButton = () => screen.getByRole("button", { name: "Ask" });
const result = () => screen.getByRole("region", { name: "Result" });

async function askTyped(question = "What does a 404 status code mean?") {
  await userEvent.type(box(), question);
  await userEvent.click(askButton());
}

test("the page has its heading", () => {
  render(<App />);
  expect(screen.getByRole("heading", { level: 1, name: "RFC Answer Service" })).toBeInTheDocument();
  expect(PAGE_TITLE).toBe("RFC Answer Service");
});

test("the document is titled with the page's name", () => {
  expect(indexHtml).toContain(`<title>${PAGE_TITLE}</title>`);
});

test("the intro says what the page answers from", () => {
  render(<App />);
  expect(screen.getByText(/Ask a question about the Internet's protocol standards, the RFCs/)).toBeVisible();
});

test("the page says that answers can be wrong before anything is asked", () => {
  render(<App />);
  expect(screen.getByText(/written by a language model from the indexed RFCs/)).toBeVisible();
  expect(screen.getByText(/They can be wrong, so check them against their sources/)).toBeVisible();
});

test("the page credits the IETF as the RFCs' source beside that notice, before anything is asked", () => {
  render(<App />);
  const notice = screen.getByText(/They can be wrong/);
  expect(notice).toHaveTextContent(/The passages behind them come from RFCs published by the IETF\./);
  expect(notice).toHaveTextContent(
    /Each RFC is under its own copyright notice, which the linked RFC carries\./,
  );
  expect(notice).toBeVisible();
});

test("the page credits DB-IP beside the IETF, in a new tab without access to the page", () => {
  render(<App />);
  const notice = screen.getByText(/They can be wrong/);
  expect(notice).toHaveTextContent(/The country a visitor is in comes from IP Geolocation by DB-IP\./);
  const credit = within(notice).getByRole("link", { name: "IP Geolocation by DB-IP" });
  expect(credit).toBeVisible();
  expect(credit).toHaveAttribute("href", "https://db-ip.com");
  expect(credit).toHaveAttribute("target", "_blank");
  expect(credit).toHaveAttribute("rel", "noopener noreferrer");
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

  test.each([
    [
      403,
      "REGION_NOT_SERVED",
      "Questions are answered only for visitors in the United States and Canada.",
      {},
    ],
    [429, "RATE_LIMITED", "You've asked too many questions. Try again later.", { "Retry-After": "60" }],
  ])("a %i %s shows its message and the request ID", async (status, code, message, headers) => {
    const stub = stubFetch(json(errorBody(code, message), status, headers));
    render(<App />);
    await askTyped();
    expect(await within(result()).findByText(message)).toBeInTheDocument();
    expect(within(result()).getByText(ID)).toBeInTheDocument();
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

describe("the answer without the RFCs", () => {
  const compareButton = () => within(result()).queryByRole("button", { name: ASK_WITHOUT_RFCS });
  const memoryArticle = () => within(result()).queryByRole("article", { name: WITHOUT_RFCS_HEADING });

  test("a found answer with the path gets the button after its sources", async () => {
    stubFetch(json(comparable()));
    render(<App />);
    await askTyped();
    const sources = await within(result()).findByRole("link", { name: /RFC 9110/ });
    const button = compareButton()!;
    expect(sources.compareDocumentPosition(button) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  test.each([
    ["a null path", answer()],
    ["a declined answer", { ...DECLINED, without_rfcs_url: MEMORY_PATH }],
    ["a path elsewhere", comparable({ without_rfcs_url: "https://example.com/x" })],
    ["a path for another ID", comparable({ without_rfcs_url: "/api/query/other/without-rfcs" })],
  ])("%s gets no button", async (_name, body) => {
    const stub = stubFetch(json(body));
    render(<App />);
    await askTyped();
    await within(result()).findByRole("heading", { name: /Answer|No answer/ });
    expect(compareButton()).toBeNull();
    expect(stub).toHaveBeenCalledOnce();
  });

  test("pressing it posts to the path with no body, and shows the answer once", async () => {
    const stub = stubFetch(json(comparable()), json(memoryAnswer({ answer: "From memory." })));
    render(<App />);
    await askTyped();
    await userEvent.click(await within(result()).findByRole("button", { name: ASK_WITHOUT_RFCS }));
    expect(await within(result()).findByText("From memory.")).toBeInTheDocument();
    const [url, init] = stub.mock.calls[1]!;
    expect(url).toBe(MEMORY_PATH);
    expect(init?.method).toBe("POST");
    expect(init?.body).toBeUndefined();
    expect(memoryArticle()).toBeInTheDocument();
    expect(compareButton()).toBeNull();
    expect(within(result()).getByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(within(result()).getByRole("link", { name: /RFC 9110/ })).toBeInTheDocument();
  });

  test("while waiting, the page says so and disables asking, keeping the answer", async () => {
    stubFetch(json(comparable()));
    render(<App />);
    await askTyped();
    const button = await within(result()).findByRole("button", { name: ASK_WITHOUT_RFCS });
    const held = holdFetch();
    await userEvent.click(button);
    expect(within(result()).getByText(WITHOUT_RFCS_WAITING)).toBeInTheDocument();
    expect(compareButton()).toBeDisabled();
    expect(askButton()).toBeDisabled();
    for (const example of EXAMPLES) {
      expect(screen.getByRole("button", { name: example.question })).toBeDisabled();
    }
    expect(within(result()).getByRole("heading", { name: "Answer" })).toBeInTheDocument();
    await userEvent.type(box(), "{Enter}");
    expect(held.stub).toHaveBeenCalledOnce();

    held.release(json(memoryAnswer()));
    expect(await within(result()).findByRole("article", { name: WITHOUT_RFCS_HEADING })).toBeInTheDocument();
    expect(within(result()).queryByText(WITHOUT_RFCS_WAITING)).toBeNull();
    expect(askButton()).toBeEnabled();
  });

  test("a new question clears it", async () => {
    stubFetch(json(comparable()), json(memoryAnswer()));
    render(<App />);
    await askTyped();
    await userEvent.click(await within(result()).findByRole("button", { name: ASK_WITHOUT_RFCS }));
    await within(result()).findByRole("article", { name: WITHOUT_RFCS_HEADING });
    const held = holdFetch();
    await userEvent.click(askButton());
    expect(memoryArticle()).toBeNull();
    held.release(
      json(comparable({ id: "1".repeat(32), without_rfcs_url: `/api/query/${"1".repeat(32)}/without-rfcs` })),
    );
    expect(await within(result()).findByRole("button", { name: ASK_WITHOUT_RFCS })).toBeEnabled();
    expect(memoryArticle()).toBeNull();
  });

  test("MEMORY_LIMIT_REACHED shows its message and ID below the sources, and keeps the button", async () => {
    const message = "The server has used up its answers without the RFCs.";
    stubFetch(json(comparable()), json(errorBody("MEMORY_LIMIT_REACHED", message), 503));
    render(<App />);
    await askTyped();
    await userEvent.click(await within(result()).findByRole("button", { name: ASK_WITHOUT_RFCS }));
    expect(await within(result()).findByText(message)).toBeInTheDocument();
    expect(within(result()).getByText(ID)).toBeInTheDocument();
    expect(within(result()).getByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(compareButton()).toBeEnabled();
  });

  test("an answer for another question shows the fixed message and none of it", async () => {
    stubFetch(json(comparable()), json(memoryAnswer({ query_id: "0".repeat(32), answer: "Not this one." })));
    render(<App />);
    await askTyped();
    await userEvent.click(await within(result()).findByRole("button", { name: ASK_WITHOUT_RFCS }));
    expect(await within(result()).findByText(UNREACHABLE_MESSAGE)).toBeInTheDocument();
    expect(within(result()).queryByText("Not this one.")).toBeNull();
    expect(compareButton()).toBeEnabled();
  });

  test("an unreachable server shows the fixed message with no ID", async () => {
    stubFetch(json(comparable()), new TypeError("Failed to fetch"));
    render(<App />);
    await askTyped();
    await userEvent.click(await within(result()).findByRole("button", { name: ASK_WITHOUT_RFCS }));
    expect(await within(result()).findByText(UNREACHABLE_MESSAGE)).toBeInTheDocument();
    expect(within(result()).getByRole("heading", { name: "Answer" })).toBeInTheDocument();
  });
});

describe("the corpus", () => {
  const summary = () => screen.queryByText(/^Answers come from/);

  test("its summary appears before the question box", async () => {
    stubFetch();
    render(<App />);
    const line = await screen.findByText("Answers come from 3 RFCs on HTTP and TCP.");
    expect(line.compareDocumentPosition(box()) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(screen.getByText("Which RFCs?")).toBeInTheDocument();
  });

  test("nothing shows while it loads, and a question can be asked", async () => {
    stubCorpus("hold");
    stubFetch(json(answer()));
    render(<App />);
    expect(summary()).toBeNull();
    await askTyped();
    expect(await within(result()).findByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(summary()).toBeNull();
  });

  test.each([
    [
      "INDEX_UNAVAILABLE",
      json(errorBody("INDEX_UNAVAILABLE", "The RFC index isn't available right now. Try again later."), 503),
    ],
    ["a body that isn't a corpus", json({ id: ID })],
    ["a network failure", new TypeError("Failed to fetch")],
  ])("after %s, nothing shows, no error, and asking works", async (_name, response) => {
    stubCorpus(response);
    stubFetch(json(answer()));
    render(<App />);
    await askTyped();
    expect(await within(result()).findByRole("heading", { name: "Answer" })).toBeInTheDocument();
    expect(summary()).toBeNull();
    expect(screen.queryByText("Which RFCs?")).toBeNull();
    expect(screen.queryByText(/isn't available/)).toBeNull();
  });
});
