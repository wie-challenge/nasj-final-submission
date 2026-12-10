# ADR 0001: The docs repository owns the wellness contract

Status: accepted (W1)

## Context
The website, AI backend and IoT repositories each defined a wellness shape. Both the website
and AI backend labelled theirs `1.0.0` while disagreeing on naming, trust and summary fields.
Any consumer that owned the contract would bias it toward its language and runtime.

## Decision
`docs/contracts/wellness/` is the single source of truth. Schemas, fixtures, manifest and
semantics live there. Consumers vendor a release and may not extend the wire shape locally.
Changes land in docs first, then propagate as a new contract release.

## Consequences
- Cross-repo review is required for any wire change.
- Consumers carry a small vendored copy plus checksums; they gain independence from sibling
  checkout paths and mutable `main`.
- The documentation repository has no runtime or CI of its own; validation runs in every
  consumer CI and in the docs scripts run locally.
