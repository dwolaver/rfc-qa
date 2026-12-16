# Spec Delta

## ADDED Requirements

### Requirement: Lint the page's code

The page's TypeScript code and its tests SHALL pass the page's lint rules, defined in its
version-controlled configuration. The rules SHALL check for the linter's recommended errors, the
type-aware rules of its TypeScript plugin, and the rules of React hooks.

#### Scenario: Unused variable

- **WHEN** a module of the page declares a variable it never uses
- **THEN** the page's lint check reports the file and line, and fails

#### Scenario: Promise not handled

- **WHEN** a module of the page calls an async function and neither awaits nor handles its promise
- **THEN** the page's lint check reports the file and line, and fails

#### Scenario: Hook called conditionally

- **WHEN** a component calls a React hook inside an `if` block
- **THEN** the page's lint check reports the file and line, and fails

### Requirement: Format the page's code consistently

The page's source, tests and configuration files SHALL match the output of its formatter. The format
check SHALL report a file that would change without changing it.

#### Scenario: Unformatted file

- **WHEN** a file of the page differs from what the formatter would produce
- **THEN** the page's format check names the file and fails, and the file is left unchanged

### Requirement: Type-check the page's code

The page's TypeScript code and its tests SHALL pass the type checker in strict mode, with no implicit
`any` and with indexed access that may be undefined treated as possibly undefined.

#### Scenario: Wrong field type

- **WHEN** a module of the page reads a citation's `rfc_number` as a string
- **THEN** the page's type check reports the line and fails

### Requirement: Pin the page's tools and Node version

The page's Node version SHALL be pinned in one version-controlled file, and every npm package it uses
SHALL be pinned to an exact version, with the full tree recorded in a committed lockfile. Local
checks and the automated checks SHALL use those versions.

#### Scenario: Clean install

- **WHEN** the page's dependencies are installed from the lockfile on another machine with the pinned Node version
- **THEN** the same package versions are installed, and the page's checks give the same result
