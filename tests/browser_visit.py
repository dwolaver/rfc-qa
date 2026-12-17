"""A visitor's browser: open the page, ask a question, and report what the page showed.

Run inside the browser image built from ``docker/browser/``, on the image tests' internal network:

    python3 browser_visit.py http://<container>:8000/ "<question>"

It prints one JSON report on stdout, and ``tests/test_image.py`` makes the assertions on it, so a
failure there shows what the browser saw. It never clicks a source link: the network has no
internet, and the link's target is what the test checks. If the page can't be used, for example
when no answer appears, it still prints the report, adds Playwright's message under ``failure``,
and exits 1.
"""

import json
import sys
from urllib.parse import urlsplit

from playwright.sync_api import ConsoleMessage, Error, Request, sync_playwright

# The image tests' bound on an answer, in milliseconds.
ANSWER_TIMEOUT_MS = 90_000


def origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def visit(url: str, question: str, report: dict[str, object]) -> None:
    """Fill ``report`` with what the page shows, so that a failure part way still reports the rest."""
    errors: list[str] = []
    foreign: list[str] = []
    report.update(errors=errors, foreign_requests=foreign)
    home = origin(url)

    def on_console(message: ConsoleMessage) -> None:
        if message.type == "error":
            errors.append(message.text)

    def on_request(request: Request) -> None:
        if origin(request.url) != home:
            foreign.append(request.url)

    with sync_playwright() as playwright:
        # Docker's /dev/shm is 64 MB by default, which Chromium can outgrow.
        browser = playwright.chromium.launch(args=["--disable-dev-shm-usage"])
        try:
            page = browser.new_page()
            page.on("console", on_console)
            page.on("pageerror", lambda error: errors.append(f"page error: {error}"))
            page.on("request", on_request)

            page.goto(url)
            page.get_by_label("Your question").fill(question)
            page.get_by_role("button", name="Ask", exact=True).click()

            answer = page.get_by_role("article", name="Answer", exact=True)
            answer.wait_for(timeout=ANSWER_TIMEOUT_MS)
            report["heading"] = answer.get_by_role("heading").first.inner_text()
            report["paragraphs"] = answer.locator(".answer-text").all_inner_texts()
            links = answer.get_by_role("region", name="Sources", exact=True).get_by_role("link")
            report["sources"] = [
                {
                    "text": link.inner_text(),
                    "href": link.get_attribute("href"),
                    "target": link.get_attribute("target"),
                    "rel": link.get_attribute("rel"),
                }
                for link in links.all()
            ]
        finally:
            browser.close()


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: browser_visit.py URL QUESTION", file=sys.stderr)
        return 2
    report: dict[str, object] = {}
    status = 0
    try:
        url, question = argv
        visit(url, question, report)
    except Error as exc:
        # Playwright's message says what it was waiting for; the report says what the page did.
        report["failure"] = exc.message
        status = 1
    print(json.dumps(report))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
