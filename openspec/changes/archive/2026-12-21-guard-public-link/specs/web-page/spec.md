## ADDED Requirements

### Requirement: Credit DB-IP for where visitors are placed

The page SHALL show, beside its credit to the IETF, the link "IP Geolocation by DB-IP" to
`https://db-ip.com`, opening in a new tab without giving that page access to this one, since the
server uses DB-IP's data to decide whether to answer a visitor.

#### Scenario: Page opened

- **WHEN** a visitor opens the page
- **THEN** the link "IP Geolocation by DB-IP" to `https://db-ip.com` is visible without asking a question, and opens in a new tab with no access to the page

## MODIFIED Requirements

### Requirement: Load nothing from other origins

The page SHALL load its scripts, styles, fonts and images only from its own origin, and SHALL send
requests only to its own origin's API. Only following a link SHALL leave the origin: a source, an
RFC in the list, or the credit to DB-IP.

#### Scenario: Page loaded and question asked

- **WHEN** a visitor opens the page and asks a question
- **THEN** every request the browser makes is to the page's own origin
