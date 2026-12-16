import type { Citation } from "../api/client";

const NUMBERED = /^\d+(\.\d+)*$/;
const APPENDIX = /^[A-Z](\.\d+)*$/;

/** A source's link text: the RFC, the section and its title. */
export function sourceLabel(citation: Citation): string {
  const { rfc_number: rfc, section_number: section, section_title: title } = citation;
  if (NUMBERED.test(section)) {
    return `RFC ${rfc}, section ${section}: ${title}`;
  }
  if (APPENDIX.test(section)) {
    return `RFC ${rfc}, appendix ${section}: ${title}`;
  }
  // An unnumbered section, such as the abstract: its name, then its title when that says more.
  const named = `RFC ${rfc}, ${section}`;
  return title.trim().toLowerCase() === section.toLowerCase() ? named : `${named}: ${title}`;
}

export function Sources({ citations }: { citations: readonly Citation[] }) {
  return (
    <section className="sources" aria-labelledby="sources-heading">
      <h3 id="sources-heading">Sources</h3>
      <ol>
        {citations.map((citation) => (
          <li key={citation.chunk_id}>
            <a href={citation.url} target="_blank" rel="noopener noreferrer">
              {sourceLabel(citation)}
            </a>
            {citation.obsolete && (
              <p className="obsolete">
                <strong className="obsolete-mark">Obsolete.</strong> Another RFC in the corpus replaces RFC{" "}
                {citation.rfc_number}. A question that names RFC {citation.rfc_number} can rightly cite it.
              </p>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
