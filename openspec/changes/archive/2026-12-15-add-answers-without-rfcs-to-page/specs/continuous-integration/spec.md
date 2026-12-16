## MODIFIED Requirements

### Requirement: Check the page's API types against the server's schema

The repository SHALL hold a copy of the server's OpenAPI schema as the server publishes it with
answers without the RFCs enabled, and the page's API types SHALL be generated from that copy. The
Python tests SHALL fail when the copy differs from that schema, and the page's code quality check
SHALL fail when the committed types differ from those the copy generates.

#### Scenario: API changed without updating the copy

- **WHEN** a pull request adds a field to the answer body and doesn't update the schema copy
- **THEN** the Python tests fail, naming the copy and how to write it again

#### Scenario: Route for answers without the RFCs changed without updating the copy

- **WHEN** a pull request adds a field to the body of an answer without the RFCs and doesn't update the schema copy
- **THEN** the Python tests fail, naming the copy and how to write it again

#### Scenario: Copy updated without the types

- **WHEN** a pull request updates the schema copy and doesn't generate the page's types again
- **THEN** the page's code quality check fails, naming the types file

#### Scenario: Copy and types up to date

- **WHEN** the copy matches the server's schema with answers without the RFCs enabled, and the types match the copy
- **THEN** both checks pass
