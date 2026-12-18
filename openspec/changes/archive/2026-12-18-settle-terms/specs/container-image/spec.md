# Spec Delta

## MODIFIED Requirements

### Requirement: Carry the licences and terms of its parts

The image SHALL hold the Gemma Terms of Use, its Prohibited Use Policy and its Notice; the licence
and notice files of the base image, Ollama, `sqlite-vec`, the Python packages and what's compiled
into them; and the notices that a recorded review found in the source headers of what's compiled in.
It SHALL NOT hold Ollama's copy of `libgomp`, which comes without its licence.

#### Scenario: Terms in the image

- **WHEN** the image's licence directory is read
- **THEN** it holds the three Gemma texts and both licences, each Gemma text saying where it came from

#### Scenario: Licences that came with the parts

- **WHEN** the image is compared with the parts it was built from
- **THEN** none of their licence or copyright files for a shipped part is missing

#### Scenario: Rust linked into a Python package

- **WHEN** a Python package's bill of materials lists a required crate from a registry, or its binary records the Rust toolchain that built it
- **THEN** the image's licence directory has the notices of that crate at that version and hash, and of that toolchain's standard library and the crates vendored in it

#### Scenario: Software incorporated in CPython

- **WHEN** the image's licence directory is compared with the image's version of CPython
- **THEN** it holds that version's licences and acknowledgements for incorporated software, and its copy of expat's licence

#### Scenario: A notice in a source header

- **WHEN** the recorded review found a notice in a compiled-in source file that no licence or notice file held
- **THEN** the image's licence directory has it word for word, with the file it came from and that file's hash

#### Scenario: How far the review went

- **WHEN** someone reads the licence directory's index
- **THEN** they learn which parts were reviewed, at which versions, how, and what the review couldn't see

#### Scenario: Third-party code in a Go module

- **WHEN** the image's licence directory is compared with the version of `mongo-driver` linked into Ollama
- **THEN** it holds that version's third-party notices

#### Scenario: A pin moves

- **WHEN** CPython, a Python package with native code, a crate, a Rust toolchain, Ollama or the Go modules linked into it change and the notices or their record don't
- **THEN** the image's checks fail, naming what changed, and the guide says to repeat the review

#### Scenario: Ollama's copy of libgomp

- **WHEN** the image's Ollama libraries are listed and a question is embedded
- **THEN** no `libgomp` file is among them, and the embedding succeeds

### Requirement: Keep the image private

The image, its index and its RFC files SHALL be pushed or uploaded only to registries and buckets in
the owner's accounts, readable only by the owner, the owner's deploy workflow, the runtimes running
the image for the owner and the providers' service agents for those registries and runtimes. The
image SHALL NOT be published where the public can pull it, or given to anyone else without the
source its GPL and LGPL parts require. The documentation SHALL say all of this.

#### Scenario: Building from the guide

- **WHEN** someone reads how to build the image
- **THEN** they learn that it's private, where it may be pushed and who may read it there, and that all 59 RFCs stay, with the owner accepting RFC 793's risk

#### Scenario: A place to push

- **WHEN** a registry or bucket is to receive the image, its index or its RFC files, a fixture image included
- **THEN** it's used only if it's in the owner's account and every grant that allows reading it, default and inherited ones included, is to one of those four readers

#### Scenario: Another identity can read

- **WHEN** a public group, another person or organization, a service account other than the deploy workflow's and the runtimes', or a provider's agent for any other service can read that registry or bucket
- **THEN** nothing is pushed or uploaded there until that access is removed

#### Scenario: Someone else asks for a copy

- **WHEN** someone outside that boundary is to be given the image
- **THEN** the guide says that they aren't given it until the corresponding source of its GPL and LGPL parts can be given with it, and that a public registry stays forbidden
