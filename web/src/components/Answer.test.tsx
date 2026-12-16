import { render, screen, within } from "@testing-library/react";
import { describe, expect, test } from "vitest";

import { answer, citation, DECLINED } from "../test/responses";
import { Answer } from "./Answer";
import { sourceLabel } from "./Sources";

describe("a found answer", () => {
  test("markup in the answer is shown as text, and no element is made from it", () => {
    const text = "<img src=x onerror=alert(1)>";
    const { container } = render(<Answer answer={answer({ answer: text })} />);
    expect(screen.getByText(text)).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });

  test("paragraphs separated by a blank line are two paragraphs", () => {
    const { container } = render(
      <Answer answer={answer({ answer: "The first paragraph.\n\nThe second paragraph." })} />,
    );
    const shown = [...container.querySelectorAll("p.answer-text")].map((p) => p.textContent);
    expect(shown).toEqual(["The first paragraph.", "The second paragraph."]);
  });
});

describe("sources", () => {
  test("each source links to its section, in a new tab with no opener and no referrer", () => {
    render(<Answer answer={answer()} />);
    const link = screen.getByRole("link", { name: "RFC 9110, section 15.5.5: 404 Not Found" });
    expect(link).toHaveAttribute("href", "https://www.rfc-editor.org/rfc/rfc9110.html#section-15.5.5");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link.getAttribute("rel")?.split(" ").sort()).toEqual(["noopener", "noreferrer"]);
  });

  test("sources are listed in the order given", () => {
    const citations = [
      citation({ chunk_id: "b", rfc_number: 9293, section_number: "3.5", section_title: "Establishing" }),
      citation({ chunk_id: "a", rfc_number: 9110, section_number: "1", section_title: "Introduction" }),
    ];
    render(<Answer answer={answer({ citations })} />);
    const links = within(screen.getByRole("list")).getAllByRole("link");
    expect(links.map((link) => link.textContent)).toEqual([
      "RFC 9293, section 3.5: Establishing",
      "RFC 9110, section 1: Introduction",
    ]);
  });

  test.each([
    ["15.5.5", "404 Not Found", "RFC 9110, section 15.5.5: 404 Not Found"],
    ["B.2", "Changes", "RFC 9110, appendix B.2: Changes"],
    ["abstract", "Abstract", "RFC 9110, abstract"],
    ["abstract", "Status of This Memo", "RFC 9110, abstract: Status of This Memo"],
    ["security", "Security Considerations", "RFC 9110, security: Security Considerations"],
  ])("section %s titled %s reads %j", (section_number, section_title, label) => {
    expect(sourceLabel(citation({ section_number, section_title }))).toBe(label);
  });
});

describe("the obsolete mark", () => {
  test("an obsolete source is marked and explained, and a current one isn't", () => {
    const citations = [
      citation({
        chunk_id: "rfc7540-s5.3-p0",
        rfc_number: 7540,
        section_number: "5.3",
        section_title: "Stream Priority",
        obsolete: true,
      }),
      citation({
        chunk_id: "rfc9113-s5.3-p0",
        rfc_number: 9113,
        section_number: "5.3",
        section_title: "Prioritization",
        obsolete: false,
      }),
    ];
    render(<Answer answer={answer({ citations })} />);
    const [old, current] = within(screen.getByRole("list")).getAllByRole("listitem");
    expect(old).toHaveTextContent("Obsolete.");
    expect(old).toHaveTextContent("Another RFC in the corpus replaces RFC 7540.");
    expect(old).toHaveTextContent("A question that names RFC 7540 can rightly cite it.");
    expect(current).not.toHaveTextContent("Obsolete");
  });
});

describe("a declined answer", () => {
  test("is shown as an answer, with no sources", () => {
    render(<Answer answer={DECLINED} />);
    expect(screen.getByText("The indexed RFCs don't answer this question.")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Sources" })).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });
});
