import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, test } from "vitest";

import { CORPUS, corpusRfc } from "../test/responses";
import { Corpus, corpusSummary, WHICH_RFCS } from "./Corpus";

describe("corpusSummary", () => {
  test("names the count and the families in alphabetical order", () => {
    const rfcs = [
      ...Array.from({ length: 24 }, (_, i) => corpusRfc({ number: 9000 + i, family: "http" })),
      ...Array.from({ length: 17 }, (_, i) => corpusRfc({ number: 8000 + i, family: "tls" })),
      ...Array.from({ length: 18 }, (_, i) => corpusRfc({ number: 7000 + i, family: "tcp" })),
    ];
    expect(corpusSummary(rfcs)).toBe("Answers come from 59 RFCs on HTTP, TCP and TLS.");
  });

  test("one family", () => {
    const rfcs = [9110, 9111, 9112].map((number) => corpusRfc({ number, family: "http" }));
    expect(corpusSummary(rfcs)).toBe("Answers come from 3 RFCs on HTTP.");
  });

  test("two families", () => {
    expect(corpusSummary(CORPUS)).toBe("Answers come from 3 RFCs on HTTP and TCP.");
  });

  test("a single RFC", () => {
    expect(corpusSummary([corpusRfc()])).toBe("Answers come from 1 RFC on HTTP.");
  });
});

describe("the list", () => {
  test("is collapsed at first, and opens to the families in order with their RFCs in order", async () => {
    const rfcs = [
      corpusRfc({ number: 9293, title: "TCP", family: "tcp" }),
      corpusRfc({ number: 9110, title: "HTTP Semantics", family: "http" }),
      corpusRfc({ number: 793, title: "Old TCP", family: "tcp" }),
    ];
    const { container } = render(<Corpus rfcs={rfcs} />);
    const details = container.querySelector("details")!;
    expect(details.open).toBe(false);
    await userEvent.click(screen.getByText(WHICH_RFCS));
    expect(details.open).toBe(true);
    const headings = within(details).getAllByRole("heading", { level: 3 });
    expect(headings.map((h) => h.textContent)).toEqual(["HTTP", "TCP"]);
    const tcp = within(details).getByRole("region", { name: "TCP" });
    expect(
      within(tcp)
        .getAllByRole("link")
        .map((a) => a.textContent),
    ).toEqual(["RFC 793: Old TCP", "RFC 9293: TCP"]);
  });

  test("its control is reached with the keyboard", async () => {
    render(<Corpus rfcs={CORPUS} />);
    await userEvent.tab();
    // jsdom doesn't open details on Enter, as browsers do; the browser check covers that.
    expect(document.activeElement?.textContent).toBe(WHICH_RFCS);
  });

  test("links each RFC to its page in a new tab, without access to the page", () => {
    render(<Corpus rfcs={[corpusRfc()]} />);
    const link = screen.getByRole("link", { name: "RFC 9110: HTTP Semantics" });
    expect(link).toHaveAttribute("href", "https://www.rfc-editor.org/rfc/rfc9110.html");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
  });

  test("a current RFC has no obsolete mark", () => {
    render(<Corpus rfcs={[corpusRfc()]} />);
    expect(screen.queryByText(/Obsolete/)).toBeNull();
  });

  test("an obsolete RFC names what replaces it", () => {
    render(<Corpus rfcs={[corpusRfc({ number: 7230, obsoleted_by: [9110, 9112] })]} />);
    expect(screen.getByText(/Obsolete, replaced by RFC 9110 and RFC 9112\./)).toBeInTheDocument();
  });

  test("a title with markup shows as text", () => {
    const { container } = render(<Corpus rfcs={[corpusRfc({ title: "<b>x</b>" })]} />);
    expect(screen.getByRole("link", { name: "RFC 9110: <b>x</b>" })).toBeInTheDocument();
    expect(container.querySelector("b")).toBeNull();
  });
});
