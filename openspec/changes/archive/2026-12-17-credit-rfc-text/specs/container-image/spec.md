## ADDED Requirements

### Requirement: Ship the RFCs the index was built from

The image SHALL hold, read-only, each RFC its index holds, as one whole file exactly as the RFC
Editor published it, beside a README that credits the IETF and says each RFC stays under the notice
it carries.

#### Scenario: RFCs in the image

- **WHEN** the image's RFC folder is listed
- **THEN** it holds one file for each RFC number in the index, and the README

#### Scenario: RFC unchanged

- **WHEN** a shipped RFC file is compared with the RFC Editor's plain text of that RFC
- **THEN** the two are byte for byte the same, copyright notice and authors included

### Requirement: Accept only the expected RFC files

The build SHALL fail unless each RFC file it's given has its SHA-256 in a list in the repository, or
in a list given with the build, and the files are exactly the RFCs the index holds. The repository
SHALL hold the files' hashes, not their text.

#### Scenario: RFC file changed

- **WHEN** a file's SHA-256 isn't in the list
- **THEN** the build fails, naming the file

#### Scenario: RFC missing

- **WHEN** the index holds an RFC that no given file is
- **THEN** the build fails, naming the RFC

#### Scenario: RFC not in the index

- **WHEN** a file is given for an RFC that the index doesn't hold
- **THEN** the build fails, naming the file

#### Scenario: No RFC files

- **WHEN** the image is built without the RFC files
- **THEN** the build fails, saying how to give them

## MODIFIED Requirements

### Requirement: Keep the image private

The image SHALL NOT be published where the public can pull it. The documentation SHALL say so, and
SHALL say that an image holding the real index may be built on the owner's machine but SHALL NOT be
pushed to any registry, private ones included, until the decision step 8 must make about the RFCs'
terms is made.

#### Scenario: Building from the guide

- **WHEN** someone reads how to build the image
- **THEN** they learn that it's private, that the real-index image is built only locally, and which decision a push waits on
