// Four questions from the golden set, eval/golden.toml, one of each kind the page shows. Answers vary
// from run to run, so the page claims nothing about what each will say.
export interface Example {
  kind: "found" | "obsolete" | "partial" | "declined";
  question: string;
}

export const EXAMPLES: readonly Example[] = [
  // tcp-data-in-syn (direct): a found answer with current sources.
  { kind: "found", question: "How can a TCP client send data in its SYN so it doesn't wait a round trip?" },
  // http2-rfc7540-priority (version-specific): a source from an obsolete RFC, rightly cited.
  {
    kind: "obsolete",
    question:
      "In the original HTTP/2 specification, RFC 7540, how could a client say which streams depend on others?",
  },
  // cookies-cross-site-samesite (partial): an answer saying which part the RFCs don't answer.
  {
    kind: "partial",
    question:
      "Why do cookies make cross-site request forgery possible, and how does the SameSite attribute prevent it?",
  },
  // dns-over-https (out-of-corpus): a declined answer.
  { kind: "declined", question: "How does a client send a DNS query over HTTPS?" },
];
