import type { CorpusRfc } from "../api/client";

export const WHICH_RFCS = "Which RFCs?";

/** Words joined as a reader would list them: "A", "A and B", "A, B and C". */
function listed(words: readonly string[]): string {
  if (words.length <= 1) {
    return words.join("");
  }
  return `${words.slice(0, -1).join(", ")} and ${words[words.length - 1]!}`;
}

/** The corpus's families, in alphabetical order. */
export function families(rfcs: readonly CorpusRfc[]): string[] {
  return [...new Set(rfcs.map((rfc) => rfc.family))].sort();
}

/** A family's name as the page shows it: in capitals, as protocol names are written. */
export function familyName(family: string): string {
  return family.toUpperCase();
}

/** The one-line summary: how many RFCs, and on which families. */
export function corpusSummary(rfcs: readonly CorpusRfc[]): string {
  const count = rfcs.length === 1 ? "1 RFC" : `${rfcs.length} RFCs`;
  return `Answers come from ${count} on ${listed(families(rfcs).map(familyName))}.`;
}

function rfcNames(numbers: readonly number[]): string {
  return listed(numbers.map((number) => `RFC ${number}`));
}

/** What the page answers from: a summary, and the RFCs by family behind a closed disclosure. */
export function Corpus({ rfcs }: { rfcs: readonly CorpusRfc[] }) {
  return (
    <section className="corpus" aria-label="What the answers come from">
      <p className="corpus-summary">{corpusSummary(rfcs)}</p>
      <details>
        <summary>{WHICH_RFCS}</summary>
        {families(rfcs).map((family, index) => (
          <section key={family} className="corpus-family" aria-labelledby={`corpus-family-${index}`}>
            <h3 id={`corpus-family-${index}`}>{familyName(family)}</h3>
            <ul>
              {rfcs
                .filter((rfc) => rfc.family === family)
                .sort((a, b) => a.number - b.number)
                .map((rfc) => (
                  <li key={rfc.number}>
                    <a href={rfc.url} target="_blank" rel="noopener noreferrer">
                      RFC {rfc.number}: {rfc.title}
                    </a>
                    {rfc.obsoleted_by.length > 0 && (
                      <span className="corpus-obsolete">
                        {" "}
                        Obsolete, replaced by {rfcNames(rfc.obsoleted_by)}.
                      </span>
                    )}
                  </li>
                ))}
            </ul>
          </section>
        ))}
      </details>
    </section>
  );
}
