## ADDED Requirements

### Requirement: Serve the licences of bundled packages

The page's production build SHALL include `licenses.txt`, holding the name, version and licence
text of each package bundled into it, and the server SHALL serve it with the page.

#### Scenario: Licences requested

- **WHEN** `/licenses.txt` is requested from a server of the built page
- **THEN** it returns the licence texts of React, React DOM and every other bundled package
